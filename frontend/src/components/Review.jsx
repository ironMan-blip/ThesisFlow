import { api } from "../api/client";
import { when } from "../format";

// Proposal review (F13): the supervisor's decision on a version, and section comment threads with replies.
const TONE = { pending: "badge-soft", approved: "badge-soft badge-success", changes_requested: "badge-soft badge-warning", rejected: "badge-soft badge-error" };

// v: a proposal version; the API gives its status and label.
export function ReviewBadge({ v }) {
  return <span className={`badge badge-sm ${TONE[v.review_status]}`}>{v.review_status_label}</span>;
}

// v: a version from GET /proposals/review, whose can_* flags say what the viewer may do. board: that response, for
// the form choices and limits. reload: refetch the page data.
export function Review({ v, board, run, busy, reload }) {
  const { sections, decisions, max_feedback_chars: maxChars } = board;
  if (!v.threads.length && !v.review_note && !v.can_comment) return null;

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
    <div className="mt-4 space-y-4 text-sm">
      {v.review_note && (
        <div className="rounded-lg bg-zinc-50 px-4 py-3 ring-1 ring-zinc-200/70 ring-inset">
          <p className="text-xs font-medium text-zinc-500">
            Supervisor's note{v.reviewed_at && <span className="font-normal"> · {when(v.reviewed_at)}</span>}
          </p>
          <p className="mt-1 whitespace-pre-line break-words text-zinc-800">{v.review_note}</p>
        </div>
      )}

      {v.threads.map((t) => (
        <div key={t.id} className={`overflow-hidden rounded-lg ring-1 ring-zinc-200 ${t.resolved ? "bg-zinc-50/60" : "bg-white"}`}>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-200 bg-zinc-50 px-4 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="badge badge-sm badge-soft badge-primary">{t.section_label}</span>
              {t.resolved && <span className="badge badge-sm badge-soft">Resolved</span>}
            </div>
            {t.can_resolve && (
              <button onClick={() => resolve(t)} disabled={busy === `resolve-${t.id}`} className="btn btn-ghost btn-xs">Resolve</button>
            )}
          </div>
          <ul className="space-y-4 px-4 py-3.5">
            {t.comments.map((c) => (
              <li key={c.id} className="flex gap-3">
                {/* Students in teal, reviewers in grey, so the back-and-forth reads at a glance. */}
                <span aria-hidden="true" className={`grid size-7 shrink-0 place-items-center rounded-full text-xs font-semibold uppercase ring-1 ${
                  c.author_is_student ? "bg-teal-50 text-teal-800 ring-teal-700/10" : "bg-zinc-100 text-zinc-600 ring-zinc-900/5"
                }`}>
                  {(c.author_name ?? "?").charAt(0)}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-xs text-zinc-500">
                    <span className="font-medium text-zinc-900">{c.author_name ?? "Account deleted"}</span> · {when(c.created_at)}
                  </p>
                  <p className="mt-0.5 whitespace-pre-line break-words text-zinc-700">{c.body}</p>
                </div>
              </li>
            ))}
          </ul>
          {t.can_reply && (
            <form onSubmit={send(`reply-${t.id}`, `/proposals/threads/${t.id}/comments`, "POST", "Reply sent.")}
              className="flex gap-2 border-t border-zinc-200 px-4 py-3">
              <input name="body" required maxLength={maxChars} placeholder="Reply" aria-label="Reply" className="input input-sm min-w-0 flex-1" />
              <button disabled={busy === `reply-${t.id}`} className="btn btn-sm">Reply</button>
            </form>
          )}
        </div>
      ))}

      {(v.can_comment || v.can_decide) && (
        <div className={`grid gap-4 ${v.can_comment && v.can_decide ? "lg:grid-cols-2" : ""}`}>
          {v.can_comment && (
            <form onSubmit={send(`thread-${v.id}`, `/proposals/versions/${v.id}/threads`, "POST", "Comment added.")}
              className="flex flex-col gap-3 rounded-lg bg-zinc-50 p-4 ring-1 ring-zinc-200/70 ring-inset">
              <div>
                <h3 className="font-semibold text-zinc-900">Add a comment</h3>
                <p className="mt-0.5 text-xs text-zinc-500">Pick the section it is about; the group can reply.</p>
              </div>
              <label className="fieldset py-0">
                Section
                <select name="section" aria-label="Section" className="select select-sm w-full">
                  {sections.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </label>
              <textarea name="body" required maxLength={maxChars} rows={3} placeholder="Comment on this section" aria-label="Comment"
                className="textarea textarea-sm w-full resize-y" />
              <div className="mt-auto flex justify-end">
                <button disabled={busy === `thread-${v.id}`} className="btn btn-sm">Comment</button>
              </div>
            </form>
          )}

          {v.can_decide && (
            <form onSubmit={send(`review-${v.id}`, `/proposals/versions/${v.id}/review`, "PUT", "Decision saved.")}
              className="flex flex-col gap-3 rounded-lg bg-teal-50/50 p-4 ring-1 ring-teal-700/15 ring-inset">
              <div>
                <h3 className="font-semibold text-zinc-900">Your decision</h3>
                <p className="mt-0.5 text-xs text-zinc-500">Final for this version; a new upload starts a new review.</p>
              </div>
              <label className="fieldset py-0">
                Decision
                <select name="status" aria-label="Decision" className="select select-sm w-full">
                  {decisions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </label>
              <textarea name="note" maxLength={maxChars} rows={3} placeholder="Note (needed to ask for changes or reject)" aria-label="Decision note"
                className="textarea textarea-sm w-full resize-y" />
              <div className="mt-auto flex justify-end">
                <button disabled={busy === `review-${v.id}`} className="btn btn-primary btn-sm">Save decision</button>
              </div>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
