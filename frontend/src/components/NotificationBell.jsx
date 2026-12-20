// Notifications (F14): the bell, its list and the email setting. The backend makes every alert and its text.
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { when } from "../format";
import { Icon } from "./ui";
import { TOOLS } from "../tools";

const BELL = <><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" /></>;

// One copy of the inbox for every bell on the page; refetched on page change, every 30s and on tab focus.
// `signedIn`: wait for Layout's /auth/me, so a signed-out visit doesn't fire it too.
export function useNotifications(pathname, signedIn) {
  const [data, setData] = useState(null);
  const refresh = useCallback(() => {
    if (signedIn) api("/notifications").then(setData).catch(() => {});
  }, [signedIn]);
  useEffect(refresh, [refresh, pathname]);
  useEffect(() => {
    if (!signedIn) return;
    // shortcut: polling, not push; switch to SSE/WebSocket if many users are online at once.
    const id = setInterval(() => document.visibilityState === "visible" && refresh(), 30000);
    window.addEventListener("focus", refresh);
    return () => {
      clearInterval(id);
      window.removeEventListener("focus", refresh);
    };
  }, [signedIn, refresh]);
  return { data, setData, refresh };
}

export default function NotificationBell({ inbox, align = "left", className = "" }) {
  const { data, setData, refresh } = inbox;
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const box = useRef(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === "Escape" && setOpen(false);
    const onClick = (e) => box.current && !box.current.contains(e.target) && setOpen(false);
    window.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [open]);

  if (!data) return null;
  const waiting = Object.entries(data.waiting);
  const { badge, waiting_total: pending } = data;
  // Every write answers with the fresh inbox; a failed one falls back to a refetch.
  const write = (path, body) =>
    api(path, { method: body ? "PUT" : "POST", body }).then((next) => (next ? setData(next) : refresh()), refresh);

  const openItem = (n) => {
    setOpen(false);
    if (n.read) refresh();
    else write(`/notifications/${n.id}/read`);
    if (n.link) navigate(n.link);
  };
  const readAll = () => write("/notifications/read");
  const setEmail = (e) => write("/notifications/settings", { email_notifications: e.target.checked });

  return (
    <div ref={box} className={`relative ${className}`}>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-label={badge ? `Notifications, ${[data.unread && `${data.unread} unread`, pending && `${pending} waiting for you`].filter(Boolean).join(", ")}` : "Notifications"}
        aria-expanded={open}
        aria-haspopup="true"
        className="btn btn-ghost btn-square relative text-zinc-600"
      >
        <Icon>{BELL}</Icon>
        {badge > 0 && (
          <span className="badge badge-xs badge-error absolute -right-0.5 -top-0.5 tabular-nums" aria-hidden="true">
            {badge > 99 ? "99+" : badge}
          </span>
        )}
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Notifications"
          className={`absolute top-full z-50 mt-2 w-[min(24rem,calc(100vw-2rem))] origin-top-right overflow-hidden rounded-box bg-base-100 shadow-xl shadow-zinc-900/10 ring-1 ring-base-300 motion-safe:animate-in motion-safe:fade-in motion-safe:zoom-in-95 ${align === "right" ? "max-sm:fixed max-sm:inset-x-4 max-sm:top-14 max-sm:w-auto right-0" : "left-0"}`}
        >
          <div className="flex items-center justify-between gap-3 border-b border-base-300 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-zinc-900">
              Notifications
              {data.unread > 0 && <span className="badge badge-xs badge-soft badge-primary tabular-nums" aria-hidden="true">{data.unread}</span>}
            </h2>
            {data.unread > 0 && <button onClick={readAll} className="btn btn-ghost btn-xs text-teal-700">Mark all read</button>}
          </div>
          {waiting.length > 0 && (
            <div className="border-b border-base-300 bg-amber-50/60 px-2 py-2">
              <h3 className="px-2 pt-0.5 pb-1 text-xs font-medium text-amber-900">Waiting for you</h3>
              <ul>
                {waiting.map(([tool, n]) => (
                  <li key={tool}>
                    <button
                      onClick={() => {
                        setOpen(false);
                        navigate(TOOLS[tool].to);
                      }}
                      className="flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-amber-100/70 focus-visible:bg-amber-100/70 focus-visible:outline-none"
                    >
                      <Icon className="size-4 text-amber-700">{TOOLS[tool].icon}</Icon>
                      <span className="flex-1 truncate">{TOOLS[tool].title}</span>
                      <span className="badge badge-sm badge-soft badge-warning tabular-nums">{n > 99 ? "99+" : n}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {data.items.length === 0 ? (
            !pending && (
              <div className="flex flex-col items-center px-4 py-10 text-center">
                <span className="grid size-10 place-items-center rounded-full bg-zinc-100 text-zinc-400"><Icon>{BELL}</Icon></span>
                <p className="mt-3 text-sm text-zinc-500">You're all caught up.</p>
              </div>
            )
          ) : (
            <ul className="max-h-96 divide-y divide-base-200 overflow-y-auto overscroll-contain">
              {data.items.map((n) => (
                <li key={n.id}>
                  <button onClick={() => openItem(n)}
                    className={`flex w-full gap-3 px-4 py-3 text-left transition-colors hover:bg-zinc-50 focus-visible:bg-zinc-50 focus-visible:outline-none ${n.read ? "" : "bg-teal-50/40"}`}>
                    <span className={`mt-1.5 size-2 shrink-0 rounded-full ${n.read ? "bg-transparent" : "bg-primary"}`} aria-hidden="true" />
                    <span className="min-w-0 flex-1">
                      <span className={`block text-sm ${n.read ? "text-zinc-600" : "font-medium text-zinc-900"}`}>
                        {n.title}{!n.read && <span className="sr-only"> (unread)</span>}
                      </span>
                      <span className="mt-0.5 line-clamp-2 block break-words text-xs text-zinc-500">{n.body}</span>
                      <span className="mt-1 block text-xs tabular-nums text-zinc-400">{when(n.created_at)}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <label className="flex cursor-pointer items-center justify-between gap-3 border-t border-base-300 bg-zinc-50/60 px-4 py-3 text-sm text-zinc-700">
            Email me these too
            <input type="checkbox" className="toggle toggle-sm toggle-primary" checked={data.email_notifications} onChange={setEmail} />
          </label>
        </div>
      )}
    </div>
  );
}
