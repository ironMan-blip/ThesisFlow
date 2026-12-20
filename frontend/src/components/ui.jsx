// Small pieces every page shares.
import { useEffect, useRef, useState } from "react";
import { personName, when } from "../format";

// Outline icon in a 24px grid; `children` are the SVG paths (see TOOLS and ICONS).
export function Icon({ children, className = "size-5" }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"
      className={`shrink-0 ${className}`} aria-hidden="true">
      {children}
    </svg>
  );
}

export const ICONS = {
  home: <><path d="M3 10.5 12 3l9 7.5" /><path d="M5 9v11h14V9" /><path d="M10 20v-6h4v6" /></>,
  logout: <><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3" /><path d="M10 16l-4-4 4-4M6 12h10" /></>,
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  check: <><circle cx="12" cy="12" r="9" /><path d="m8 12 3 3 5-6" /></>,
  alert: <><circle cx="12" cy="12" r="9" /><path d="M12 8v5M12 16h.01" /></>,
  inbox: <><path d="M3 13h5l1.5 3h5L16 13h5" /><path d="M5 5h14l2 8v6H3v-6z" /></>,
  upload: <><path d="M12 16V4M7 9l5-5 5 5" /><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></>,
  file: <><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5" /></>,
  chevron: <path d="m9 6 6 6-6 6" />,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5M12 8h.01" /></>,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
};

export function Logo({ light = false }) {
  return (
    <span className={`flex items-center gap-2.5 text-[15px] font-semibold tracking-tight ${light ? "text-white" : "text-zinc-900"}`}>
      <span className={`grid size-8 place-items-center rounded-[10px] ${light ? "bg-white/10 text-white ring-1 ring-white/20" : "bg-gradient-to-b from-teal-600 to-teal-800 text-white shadow-sm shadow-teal-900/25 ring-1 ring-teal-900/10"}`}>
        {/* Open book with a rising line: a thesis moving through its phases. */}
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="size-[18px]" aria-hidden="true">
          <path d="M3 6.5c3-1.5 6-1.5 9 .5 3-2 6-2 9-.5V19c-3-1.5-6-1.5-9 .5-3-2-6-2-9-.5z" /><path d="M12 7v12.5" />
        </svg>
      </span>
      ThesisFlow
    </span>
  );
}

// `intro` is one short line; `help` (a list of rules) folds away under "How this works" so pages open uncluttered.
export function PageHeader({ title, intro, help }) {
  return (
    <div className="border-b border-base-300 pb-6">
      <h1 className="text-2xl font-semibold tracking-tight text-zinc-900 sm:text-[1.75rem] sm:leading-9">{title}</h1>
      {intro && <p className="mt-1.5 max-w-2xl text-[15px] leading-relaxed text-zinc-500">{intro}</p>}
      {help && (
        <details className="group mt-4 max-w-2xl text-sm">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-full bg-white px-3 py-1 text-[13px] font-medium text-zinc-700 shadow-xs ring-1 ring-base-300 transition hover:text-zinc-900 hover:ring-zinc-300 focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none group-open:bg-zinc-900 group-open:text-white group-open:ring-zinc-900 [&::-webkit-details-marker]:hidden">
            <Icon className="size-4 text-teal-600 group-open:text-teal-300">{ICONS.info}</Icon>How this works
            <Icon className="size-3.5 transition-transform group-open:rotate-90">{ICONS.chevron}</Icon>
          </summary>
          <ul className="mt-3 space-y-2 rounded-box bg-white p-4 text-zinc-600 shadow-xs ring-1 ring-base-300 motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-top-1">
            {help.map((line) => (
              <li key={line} className="flex gap-2.5"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-teal-600/70" aria-hidden="true" />{line}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

// Row-level destructive action: grey at rest so lists stay calm, red on hover or focus.
export const QUIET_DANGER = "btn btn-ghost btn-sm text-zinc-600 hover:bg-red-50 hover:text-red-700 focus-visible:text-red-700";

// Grey placeholder rows while a list loads.
export function Skeleton({ rows = 2, row = "h-14 rounded-lg", className = "space-y-3 p-6" }) {
  return (
    <div className={className} aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => <div key={i} className={`animate-pulse bg-zinc-100 ${row}`} />)}
    </div>
  );
}

// `floating`: pinned to the bottom of the screen, for pages whose action buttons sit far below the page top.
export function Alerts({ error, notice, floating = false, onDismiss }) {
  const close = floating && onDismiss && (
    <button onClick={onDismiss} aria-label="Dismiss" className="-my-1 -mr-1 ml-auto grid size-7 shrink-0 place-items-center rounded-md opacity-70 transition hover:opacity-100 focus-visible:ring-2 focus-visible:ring-current focus-visible:outline-none">
      <Icon className="size-4">{ICONS.close}</Icon>
    </button>
  );
  const float = floating ? "shadow-lg motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-1.5" : "";
  const alerts = (
    <>
      {error && <div role="alert" className={`alert alert-error alert-soft ${float}`}><Icon className="mt-px size-4">{ICONS.alert}</Icon><span>{error}</span>{close}</div>}
      {notice && <div role="status" className={`alert alert-success alert-soft ${float}`}><Icon className="mt-px size-4">{ICONS.check}</Icon><span>{notice}</span>{close}</div>}
    </>
  );
  if (!floating) return alerts;
  return <div className="fixed inset-x-4 bottom-4 z-40 space-y-2 sm:left-auto sm:w-[26rem]">{alerts}</div>;
}

export function Avatar({ user, className = "size-10 text-sm" }) {
  return (
    <span className={`grid shrink-0 place-items-center rounded-full bg-gradient-to-b from-teal-50 to-teal-100 font-semibold text-teal-800 ring-1 ring-teal-700/10 ${className}`} aria-hidden="true">
      {user.monogram}
    </span>
  );
}

// A user's avatar, name, initials, ID and email; children add to the end of the second line.
// `showRole` adds a role badge, for lists that mix students and faculty.
export function Person({ user, showRole = false, children }) {
  return (
    <div className="flex min-w-0 items-center gap-3">
      <Avatar user={user} />
      <div className="min-w-0">
        <p className="font-medium">
          {personName(user)}
          {showRole && <>{" "}<span className="badge badge-sm badge-soft align-middle font-normal capitalize">{user.role}</span></>}
        </p>
        <p className="mt-0.5 break-words text-sm text-zinc-500">
          <span className="tabular-nums">ID {user.id_number}</span> · {user.email}{children}
        </p>
      </div>
    </div>
  );
}

// A thesis group's name; hovering or focusing it lists each member's name, ID and email.
export function GroupName({ thesis }) {
  const tip = `group-members-${thesis.id}`;
  return (
    <span className="group/members relative inline-block">
      <span tabIndex={0} aria-describedby={tip}
        className="cursor-help font-medium underline decoration-zinc-400 decoration-dotted underline-offset-4 outline-none focus-visible:rounded focus-visible:ring-2 focus-visible:ring-teal-600">
        {thesis.group_name ?? "Unnamed group"}
      </span>
      <span id={tip} role="tooltip"
        // hidden, not invisible: an invisible box still takes layout and made phone pages scroll sideways.
        className="absolute left-0 top-full z-20 mt-1 hidden w-72 max-w-[80vw] rounded-lg bg-white p-3 text-left text-sm font-normal text-zinc-700 shadow-lg ring-1 ring-zinc-200 group-hover/members:block group-focus-within/members:block motion-safe:animate-in motion-safe:fade-in">
        {thesis.members.length ? (
          <span className="block space-y-2">
            {thesis.members.map((m) => (
              <span key={m.id} className="block">
                <span className="block font-medium text-zinc-900">{m.full_name}</span>
                <span className="block wrap-anywhere text-xs text-zinc-500"><span className="tabular-nums">ID {m.id_number}</span> · {m.email}</span>
              </span>
            ))}
          </span>
        ) : "No current members"}
      </span>
    </span>
  );
}

export function EmptyState({ icon = ICONS.inbox, title, children }) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <span className="grid size-12 place-items-center rounded-2xl bg-gradient-to-b from-zinc-50 to-zinc-100 text-zinc-500 shadow-xs ring-1 ring-zinc-200/80"><Icon>{icon}</Icon></span>
      <p className="mt-4 font-medium text-zinc-900">{title}</p>
      {children && <p className="mt-1 max-w-sm text-sm text-zinc-500">{children}</p>}
    </div>
  );
}

const THESIS_STATUS = {
  pending: ["Waiting for supervisor", "badge-soft badge-warning"],
  formed: ["Not registered for P1", "badge-soft badge-warning"],
  active: ["Active", "badge-soft badge-primary"],
  completed: ["Completed", "badge-soft badge-primary"],
  dropped: ["Archived", "badge-soft"],
};

export function ThesisBadge({ status }) {
  const [label, tone] = THESIS_STATUS[status];
  return <span className={`badge badge-sm ${tone}`}>{label}</span>;
}

// One proposal version: number, phase, title, optional abstract, file details.
export function VersionInfo({ v, abstract = false }) {
  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="badge badge-sm badge-soft font-semibold tabular-nums">v{v.version_no}</span>
        <span className="badge badge-sm badge-soft">{v.phase}</span>
        {v.is_latest && <span className="badge badge-sm badge-soft badge-primary">Latest</span>}
        {(v.title_changed || v.abstract_changed) && (
          // First upload after an approved change; older versions keep the text they were uploaded with.
          <span className="badge badge-sm badge-soft badge-warning">
            {v.title_changed && v.abstract_changed ? "Title and abstract changed" : v.title_changed ? "Title changed" : "Abstract changed"}
          </span>
        )}
        <p className="truncate font-medium">{v.title}</p>
      </div>
      {abstract && <p className="mt-1.5 line-clamp-2 text-sm text-zinc-600">{v.abstract}</p>}
      <p className="mt-1.5 wrap-anywhere text-xs text-zinc-500">
        {v.original_filename} · {v.size_label} · {when(v.created_at)}
      </p>
    </div>
  );
}

// Reject / approve pair for a request row; `busy` disables both while the decision saves.
export function DecideButtons({ busy, onReject, onApprove, reject = "Reject", approve = "Approve" }) {
  return (
    <div className="flex gap-2">
      <button onClick={onReject} disabled={busy} className="btn btn-sm">{reject}</button>
      <button onClick={onApprove} disabled={busy} className="btn btn-primary btn-sm">{busy ? "Saving…" : approve}</button>
    </div>
  );
}

// Modal yes/cancel question. Esc closes the dialog natively; onClose keeps `open` in sync.
export function ConfirmDialog({ open, title, confirm, danger = false, onCancel, onConfirm, children }) {
  const ref = useRef(null);
  useEffect(() => {
    if (open) ref.current.showModal();
    else ref.current.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onCancel} aria-labelledby="confirm-title" className="modal"><div className="modal-box max-w-md">
      <h2 id="confirm-title" className="font-semibold">{title}</h2>
      <p className="mt-2 text-sm text-zinc-600">{children}</p>
      <div className="mt-6 flex justify-end gap-2">
        <button onClick={onCancel} autoFocus className="btn">Cancel</button>
        <button onClick={onConfirm} className={`btn ${danger ? "btn-error" : "btn-primary"}`}>{confirm}</button>
      </div>
      </div>
    </dialog>
  );
}

// Modal that asks why something is being deleted: every delete needs a reason. min/max come from the API
// (user.min_reason_chars / max_reason_chars), which checks them too. Stays open on error so the text isn't lost.
export function ReasonDialog({ open, title, confirm, busy, error, min, max, onCancel, onSubmit, children }) {
  const ref = useRef(null);
  const [reason, setReason] = useState("");
  useEffect(() => {
    if (open) {
      setReason("");
      ref.current.showModal();
    } else ref.current.close();
  }, [open]);
  const length = reason.trim().length;
  return (
    <dialog ref={ref} onClose={onCancel} aria-labelledby="reason-title" className="modal"><div className="modal-box max-w-lg">
      <form onSubmit={(e) => { e.preventDefault(); onSubmit(reason.trim()); }} className="space-y-4">
        <h2 id="reason-title" className="font-semibold">{title}</h2>
        <div className="text-sm text-zinc-600">{children}</div>
        <label className="fieldset">
          Reason
          <textarea required minLength={min} maxLength={max} rows={5} value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder="Explain why this should be deleted, in a sentence or two." aria-describedby="reason-hint" className="textarea w-full resize-y" />
        </label>
        <p id="reason-hint" className="text-xs tabular-nums text-zinc-500">
          {length < min ? `At least ${min} characters (${length} so far).` : `${length} / ${max} characters.`}
        </p>
        <Alerts error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onCancel} className="btn">Cancel</button>
          <button disabled={busy || length < min} className="btn btn-error">{busy ? "Saving…" : confirm}</button>
        </div>
      </form>
      </div>
    </dialog>
  );
}
