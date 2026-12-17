import { useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { Alerts, DecideButtons, EmptyState, ICONS, PageHeader, Person, Skeleton } from "../components/ui";
import { when } from "../format";
import { useAction } from "../useAction";

// Coordinator inbox of account requests (deletions, restarts); the pages exported below configure it.
// person(r): who asked (the row itself for account requests); details(r): extra content under the person.
// approved(r): for deletions only, from the API's deletion_state. An approved deletion runs by itself on its date, so
// the coordinator can only cancel it; otherwise they approve or reject.
function RequestsPage({ path, title, intro, help, approved, rejected, dateField, person = (r) => r, details, isApproved }) {
  const [requests, setRequests] = useState(null);
  const { user, refreshInbox } = useOutletContext();
  const { busy, error, notice, setError, run, clear } = useAction(); // busy key is the request id being decided

  useEffect(() => {
    api(path).then(setRequests).catch((err) => setError(err.message));
  }, [path, setError]);

  const decide = (r, approve) =>
    run(r.id, async () => {
      await api(`${path}/${r.id}${approve ? "/approve" : ""}`, { method: approve ? "POST" : "DELETE" });
      // An approved deletion stays listed (it can still be cancelled), so reload instead of dropping the row.
      if (approve && isApproved) setRequests(await api(path));
      else setRequests((rs) => rs.filter((x) => x.id !== r.id));
      refreshInbox();
      return `${person(r).full_name} ${approve ? approved : rejected}.`;
    });

  return (
    <div className="space-y-8">
      <PageHeader title={title} intro={intro(user)} help={help?.(user)} />

      <Alerts error={error} notice={notice} floating onDismiss={clear} />

      <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
        {!requests ? (
          <Skeleton />
        ) : requests.length === 0 ? (
          <EmptyState icon={ICONS.check} title="You're all caught up">No pending requests right now. New ones appear here automatically.</EmptyState>
        ) : (
          <>
            <div className="flex items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
              <h2 className="font-semibold tabular-nums text-zinc-900">
                {requests.length} pending {requests.length === 1 ? "request" : "requests"}
              </h2>
            </div>
            <ul className="divide-y divide-base-300">
              {requests.map((r) => (
                <li key={r.id} className="flex flex-col gap-4 px-5 py-4 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 flex-1 space-y-3">
                    <Person user={person(r)} showRole> · requested {when(r[dateField])}</Person>
                    {details?.(r, setError)}
                  </div>
                  {isApproved?.(r) ? (
                    <button onClick={() => decide(r, false)} disabled={busy === r.id} className="btn btn-sm shrink-0 self-start">
                      {busy === r.id ? "Saving…" : "Cancel deletion"}
                    </button>
                  ) : (
                    <div className="shrink-0 self-start">
                      <DecideButtons busy={busy === r.id} onReject={() => decide(r, false)} onApprove={() => decide(r, true)} />
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}

// When an approved delete runs, and why the owner asked.
function ScheduledDelete({ approved, executesAt, reason }) {
  return (
    <div className="max-w-2xl rounded-lg bg-zinc-50 px-3.5 py-3 text-sm ring-1 ring-zinc-200/70 sm:ml-13">
      <span className={`badge badge-sm badge-soft ${approved ? "badge-error" : "badge-warning"}`}>
        {approved ? `Approved: deletes on ${when(executesAt)}` : "Waiting for your decision"}
      </span>
      <p className="mt-2 whitespace-pre-line wrap-anywhere text-zinc-700">{reason}</p>
    </div>
  );
}

export const DeletionRequestsPage = () => (
  <RequestsPage
    path="/auth/deletion-requests"
    title="Deletion requests"
    intro={() => "Account deletions waiting for your decision, each with its reason."}
    help={(u) => [
      `An approved account is deleted ${u.deletion_days} days after you approve it.`,
      "Until then you can cancel it here. Nobody else can.",
      "The thesis and every proposal version are kept as an archive.",
      "If a faculty member takes on a thesis meanwhile, their deletion is dropped.",
    ]}
    approved="will be deleted after the waiting period"
    rejected="keeps their account"
    dateField="deletion_requested_at"
    isApproved={(r) => r.deletion_state === "approved"}
    details={(r) => (
      <ScheduledDelete approved={r.deletion_state === "approved"} executesAt={r.deletion_executes_at} reason={r.deletion_reason} />
    )}
  />
);

export const RestartRequestsPage = () => (
  <RequestsPage
    path="/auth/restart-requests"
    title="Restart requests"
    intro={() => "Students whose account froze after a missed deadline or a second deferral."}
    help={() => [
      "Approving moves the student back to P1 at the next semester rollover.",
      "Their old thesis is archived with all its versions.",
      "Their next group gets a new thesis ID.",
    ]}
    approved="restarts at P1 next semester"
    rejected="stays frozen"
    dateField="restart_requested_at"
  />
);
