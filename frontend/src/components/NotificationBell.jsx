// Notifications (F14): the bell, its list and the email setting. The backend makes every alert and its text.
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { when } from "../format";
import { Icon } from "./ui";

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
  const write = (path, body) => api(path, { method: body ? "PUT" : "POST", body }).catch(() => {});

  const openItem = async (n) => {
    setOpen(false);
    if (!n.read) await write(`/notifications/${n.id}/read`);
    refresh();
    if (n.link) navigate(n.link);
  };
  const readAll = async () => {
    await write("/notifications/read");
    refresh();
  };
  const setEmail = async (e) => {
    const next = await write("/notifications/settings", { email_notifications: e.target.checked });
    if (next) setData(next);
  };

  return (
    <div ref={box} className={`relative ${className}`}>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-label={data.unread ? `Notifications, ${data.unread} unread` : "Notifications"}
        aria-expanded={open}
        aria-haspopup="true"
        className="btn btn-ghost btn-square relative text-zinc-600"
      >
        <Icon>{BELL}</Icon>
        {data.unread > 0 && (
          <span className="badge badge-xs badge-error absolute -right-0.5 -top-0.5 tabular-nums" aria-hidden="true">
            {data.unread > 99 ? "99+" : data.unread}
          </span>
        )}
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Notifications"
          className={`absolute top-full z-50 mt-2 w-[min(22rem,calc(100vw-2rem))] overflow-hidden rounded-box bg-base-100 shadow-lg ring-1 ring-base-300 motion-safe:animate-in motion-safe:fade-in motion-safe:zoom-in-95 ${align === "right" ? "max-sm:fixed max-sm:inset-x-4 max-sm:top-14 max-sm:w-auto right-0" : "left-0"}`}
        >
          <div className="flex items-center justify-between border-b border-base-300 px-4 py-3">
            <h2 className="text-sm font-semibold">Notifications</h2>
            {data.unread > 0 && <button onClick={readAll} className="btn btn-ghost btn-xs">Mark all read</button>}
          </div>
          {data.items.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-zinc-500">You're all caught up.</p>
          ) : (
            <ul className="max-h-96 divide-y divide-base-200 overflow-y-auto">
              {data.items.map((n) => (
                <li key={n.id}>
                  <button onClick={() => openItem(n)} className="flex w-full gap-3 px-4 py-3 text-left hover:bg-base-200 focus-visible:bg-base-200 focus-visible:outline-none">
                    <span className={`mt-1.5 size-2 shrink-0 rounded-full ${n.read ? "bg-transparent" : "bg-primary"}`} aria-hidden="true" />
                    <span className="min-w-0 flex-1">
                      <span className={`block text-sm ${n.read ? "text-zinc-600" : "font-medium"}`}>
                        {n.title}{!n.read && <span className="sr-only"> (unread)</span>}
                      </span>
                      <span className="mt-0.5 line-clamp-2 block break-words text-xs text-zinc-500">{n.body}</span>
                      <span className="mt-1 block text-xs text-zinc-400">{when(n.created_at)}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <label className="flex cursor-pointer items-center justify-between gap-3 border-t border-base-300 px-4 py-3 text-sm">
            Email me these too
            <input type="checkbox" className="toggle toggle-sm toggle-primary" checked={data.email_notifications} onChange={setEmail} />
          </label>
        </div>
      )}
    </div>
  );
}
