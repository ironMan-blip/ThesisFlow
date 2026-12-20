import { useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { Alerts, DecideButtons, EmptyState, ICONS, PageHeader, Skeleton } from "../components/ui";
import { when } from "../format";
import { useAction } from "../useAction";

// Deadline extensions (F15): a student's group asks, its supervisor gives an opinion, the coordinator decides.
// The API says who may do what on each row (can_ask, can_give_opinion, can_decide).
const BADGE = { supervisor: "badge-warning", coordinator: "badge-warning", approved: "badge-success", rejected: "badge-error", lapsed: "" };

const INTRO = {
  student: "Ask for more time on your group's phase deadline. Your supervisor gives an opinion, then the coordinator decides.",
  faculty: "Extension requests from groups you supervise. Give your opinion so the coordinator can decide.",
  coordinator: "Extension requests your supervisors have answered, waiting for your decision.",
};

export default function ExtensionsPage() {
  const [data, setData] = useState(null);
  const { user, refreshInbox } = useOutletContext();
  const { busy, error, notice, setError, run, clear } = useAction();

  useEffect(() => {
    api("/extensions").then(setData).catch((err) => setError(err.message));
  }, [setError]);

  // Every action returns the fresh list.
  const act = (key, path, body, message) =>
    run(key, async () => {
      setData(await api(path, { method: "POST", body }));
      refreshInbox();
      return message;
    });

  return (
    <div className="space-y-8">
      <PageHeader title="Deadline extensions" intro={INTRO[user.role]} help={data && [
        `A group can ask for up to ${data.max_days} more days, one request at a time. A deadline can be extended only once.`,
        "If the coordinator approves, the days count from the group's due date, or from the approval if that has passed.",
        "Only that group's deadline moves. Requests still open at the semester rollover lapse.",
      ]} />

      <Alerts error={error} notice={notice} floating onDismiss={clear} />

      {data && user.role === "student" && (
        <AskForm data={data} busy={busy === "ask"}
          onSubmit={(body) => act("ask", "/extensions", body, "Request sent to your supervisor.")} />
      )}

      <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden" aria-busy={!data}>
        {!data ? (
          <Skeleton />
        ) : data.requests.length === 0 ? (
          <EmptyState icon={ICONS.check} title="No extension requests">
            {user.role === "student" ? "Your group hasn't asked for more time." : "Nothing waiting for you right now."}
          </EmptyState>
        ) : (
          <ul className="divide-y divide-base-300">
            {data.requests.map((r) => (
              <li key={r.id} className="flex flex-col gap-4 px-5 py-4 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 flex-1 space-y-2 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-zinc-900 wrap-anywhere">{r.group_name ?? "Group"}</span>
                    {r.thesis_code && <span className="text-zinc-500 tabular-nums">{r.thesis_code}</span>}
                    <span className={`badge badge-sm badge-soft ${BADGE[r.state]}`}>{r.state_label}</span>
                  </div>
                  <p className="text-zinc-600">
                    {r.days} more {r.days === 1 ? "day" : "days"} on {r.phase} · asked by {r.requested_by ?? "a former member"} {when(r.created_at)}
                  </p>
                  <p className="whitespace-pre-line wrap-anywhere text-zinc-700">{r.reason}</p>
                  {r.supervisor_supports !== null && (
                    <p className="text-zinc-600 wrap-anywhere">
                      {r.supervisor_name ?? "The supervisor"} {r.supervisor_supports ? "supports" : "does not support"} this
                      {r.supervisor_note ? `: “${r.supervisor_note}”` : "."}
                    </p>
                  )}
                  {r.new_due_at && <p className="font-medium text-zinc-900">New due date: {when(r.new_due_at)}</p>}
                </div>
                {r.can_give_opinion && (
                  <OpinionForm busy={busy === r.id}
                    onSubmit={(supports, note) => act(r.id, `/extensions/${r.id}/opinion`, { supports, note }, "Opinion sent to the coordinator.")} />
                )}
                {r.can_decide && (
                  <div className="shrink-0 self-start">
                    <DecideButtons busy={busy === r.id}
                      onReject={() => act(r.id, `/extensions/${r.id}/decision`, { approve: false }, "Request rejected.")}
                      onApprove={() => act(r.id, `/extensions/${r.id}/decision`, { approve: true }, "Extension approved.")} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function AskForm({ data, busy, onSubmit }) {
  const [days, setDays] = useState(3);
  const [reason, setReason] = useState("");
  const length = reason.trim().length;

  if (!data.can_ask) {
    return <p role="status" className="rounded-lg bg-zinc-50 px-4 py-3 text-sm text-zinc-700 ring-1 ring-zinc-200/70">{data.ask_block}</p>;
  }
  return (
    <form className="card bg-base-100 shadow-xs ring-1 ring-base-300 space-y-4 p-5"
      onSubmit={(e) => { e.preventDefault(); onSubmit({ days: Number(days), reason: reason.trim() }); }}>
      <h2 className="font-semibold text-zinc-900">Ask for more time</h2>
      <label className="fieldset max-w-40">
        More days
        <input type="number" name="days" required min={1} max={data.max_days} value={days}
          onChange={(e) => setDays(e.target.value)} className="input w-full tabular-nums" />
      </label>
      <label className="fieldset">
        Reason
        <textarea name="reason" required minLength={data.min_reason} maxLength={data.max_reason} rows={4} value={reason}
          onChange={(e) => setReason(e.target.value)} aria-describedby="extension-reason-hint"
          placeholder="Why your group needs more time, in a sentence or two." className="textarea w-full resize-y" />
      </label>
      <p id="extension-reason-hint" className="text-xs tabular-nums text-zinc-500">
        {length < data.min_reason ? `At least ${data.min_reason} characters (${length} so far).` : `${length} / ${data.max_reason} characters.`}
      </p>
      <button disabled={busy || length < data.min_reason} className="btn btn-primary self-start">{busy ? "Sending…" : "Send request"}</button>
    </form>
  );
}

function OpinionForm({ busy, onSubmit }) {
  const [note, setNote] = useState("");
  return (
    <div className="w-full shrink-0 space-y-2 sm:w-72">
      <label className="fieldset text-sm">
        Note for the coordinator (optional)
        <textarea rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} className="textarea w-full resize-y" />
      </label>
      <DecideButtons busy={busy} reject="Don't support" approve="Support"
        onReject={() => onSubmit(false, note.trim())} onApprove={() => onSubmit(true, note.trim())} />
    </div>
  );
}
