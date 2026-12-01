import { api } from "../api/client";
import { when } from "../format";

// Proposal review (F13): the supervisor's decision on a version, and section comment threads with replies.
const SECTIONS = {
  general: "General",
  abstract: "Abstract",
  problem_statement: "Problem statement",
  objectives: "Objectives",
  methodology: "Methodology",
  timeline: "Timeline",
  references: "References",
};

const STATUS = {
  pending: ["Awaiting review", "badge-soft"],
  approved: ["Approved", "badge-soft badge-success"],
  changes_requested: ["Changes requested", "badge-soft badge-warning"],
  rejected: ["Rejected", "badge-soft badge-error"],
};

export function ReviewBadge({ status }) {
  const [label, tone] = STATUS[status];
  return <span className={`badge badge-sm ${tone}`}>{label}</span>;
}

// open: the API's review_open. target: its review_version_id, the one version that takes a decision and new comments.
// reviewer: faculty on this thesis; supervisor: may decide. reload: refetch the page data.
export function Review({ v, open, target, reviewer = false, supervisor = false, maxChars, run, busy, reload }) {
  const latest = open && v.id === target;
  if (!v.threads.length && !v.review_note && !(reviewer && latest)) return null;

  // Sends the form, then clears it and reloads; a failed send keeps what was typed.
  const send = (key, url, method, notice) => (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    const body = Object.fromEntries(new FormData(form));
    run(key, async () => {
      await api(url, { method, body });
      form.reset();
      await reload();
      return notice;
    });
  };
  const resolve = (t) => run(`resolve-${t.id}`, async () => {
    await api(`/proposals/threads/${t.id}/resolve`, { method: "POST" });
    await reload();
    return "Comment resolved.";
  });

  return (
    <div className="mt-3 space-y-3 rounded-lg bg-zinc-50 p-4 text-sm ring-1 ring-zinc-200/70 ring-inset">
      {v.review_note && (
        <p className="whitespace-pre-line break-words">
          <span className="font-medium">Supervisor's note</span>
          {v.reviewed_at && <span className="text-zinc-500"> · {when(v.reviewed_at)}</span>}
          <br />{v.review_note}
        </p>
      )}

      {v.threads.map((t) => (
        <div key={t.id} className="space-y-2 rounded-lg bg-white p-3 ring-1 ring-zinc-200">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="badge badge-sm badge-soft badge-primary">{SECTIONS[t.section]}</span>
              {t.resolved && <span className="badge badge-sm badge-soft">Resolved</span>}
            </div>
            {reviewer && open && !t.resolved && (
              <button onClick={() => resolve(t)} disabled={busy === `resolve-${t.id}`} className="btn btn-ghost btn-xs">Resolve</button>
            )}
          </div>
          <ul className="space-y-2">
            {t.comments.map((c) => (
              <li key={c.id} className={c.author_is_student ? "border-l-2 border-teal-300 pl-3" : "border-l-2 border-zinc-300 pl-3"}>
                <p className="text-xs text-zinc-500">{c.author_name ?? "Account deleted"} · {when(c.created_at)}</p>
                <p className="whitespace-pre-line break-words">{c.body}</p>
              </li>
            ))}
          </ul>
          {open && !t.resolved && (
            <form onSubmit={send(`reply-${t.id}`, `/proposals/threads/${t.id}/comments`, "POST", "Reply sent.")} className="flex gap-2">
              <input name="body" required maxLength={maxChars} placeholder="Reply" aria-label="Reply" className="input input-sm w-full" />
              <button disabled={busy === `reply-${t.id}`} className="btn btn-sm">Reply</button>
            </form>
          )}
        </div>
      ))}

      {reviewer && latest && (
        <form onSubmit={send(`thread-${v.id}`, `/proposals/versions/${v.id}/threads`, "POST", "Comment added.")} className="space-y-2">
          {/* Wraps like the decision row below, so the comment box keeps its width on a phone. */}
          <div className="flex flex-wrap gap-2">
            <select name="section" aria-label="Section" className="select select-sm w-44 shrink-0" defaultValue="general">
              {Object.entries(SECTIONS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
            <input name="body" required maxLength={maxChars} placeholder="Comment on this section" aria-label="Comment"
              className="input input-sm min-w-48 flex-1" />
            <button disabled={busy === `thread-${v.id}`} className="btn btn-sm">Comment</button>
          </div>
        </form>
      )}

      {supervisor && latest && v.review_status === "pending" && (
        <form onSubmit={send(`review-${v.id}`, `/proposals/versions/${v.id}/review`, "PUT", "Decision saved.")} className="flex flex-wrap gap-2 border-t border-zinc-200 pt-3">
          <select name="status" aria-label="Decision" className="select select-sm w-44 shrink-0" defaultValue="approved">
            <option value="approved">Approve</option>
            <option value="changes_requested">Ask for changes</option>
            <option value="rejected">Reject</option>
          </select>
          <input name="note" maxLength={maxChars} placeholder="Note (needed to ask for changes or reject)" aria-label="Decision note"
            className="input input-sm min-w-48 flex-1" />
          <button disabled={busy === `review-${v.id}`} className="btn btn-primary btn-sm">Save decision</button>
        </form>
      )}
    </div>
  );
}
