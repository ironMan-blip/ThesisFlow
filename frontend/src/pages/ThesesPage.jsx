import { useCallback, useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { api, download } from "../api/client";
import { QUIET_DANGER, Alerts, DecideButtons, EmptyState, GroupName, ICONS, PageHeader, Person, Skeleton, ThesisBadge, VersionInfo } from "../components/ui";
import { ReviewBadge } from "../components/Review";
import { memberNames, personName, when } from "../format";
import { useAction } from "../useAction";

const fullName = (p) => (p ? personName(p) : "Account deleted");
const ORDINAL = { 1: "first", 2: "second", 3: "third" };

function Requests({ requests, decide, busy }) {
  if (!requests.length) return null;
  return (
    <section className="card bg-base-100 shadow-xs ring-1 ring-teal-600/30">
      <h2 className="border-b border-base-300 px-5 py-4 font-semibold tabular-nums text-zinc-900">
        {requests.length} supervision {requests.length === 1 ? "request" : "requests"}
      </h2>
      <ul className="divide-y divide-base-300">
        {requests.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
            {/* The member who asked may have deleted their account since; any member stands for the group then. */}
            <div className="min-w-0 space-y-1.5">
              <Person user={r.student ?? r.members[0]}>
                {" "}· {r.slot === "supervisor"
                  ? <>asks, for their group <GroupName thesis={r} /> of {r.members.length}, for you to be their supervisor (accepting forms the group)</>
                  : r.slot === "co_supervisor"
                    ? `asks you to be co-supervisor of ${r.code ?? "their thesis"} (you join once ${fullName(r.supervisor)} also accepts)`
                    : `wants ${fullName(r.co_supervisor)} as co-supervisor of ${r.code ?? "their thesis"} (they join once you both accept)`}
              </Person>
              {r.slot === "supervisor" && r.rank && (
                <p className="text-sm text-zinc-500">
                  You are their {ORDINAL[r.rank] ?? `#${r.rank}`} choice. Answer by <span className="tabular-nums">{when(r.reply_by)}</span>, or they ask their next choice.
                </p>
              )}
            </div>
            <DecideButtons busy={busy === r.id} onReject={() => decide(r, false)} onApprove={() => decide(r, true)}
              reject="Decline" approve="Accept" />
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function ThesesPage() {
  const { refreshInbox } = useOutletContext();
  const [theses, setTheses] = useState(null);
  const [requests, setRequests] = useState([]);
  const [capacity, setCapacity] = useState(null);
  const { busy, error, notice, setError, run, clear } = useAction();

  const load = useCallback(async () => {
    setTheses(await api("/theses"));
    setRequests(await api("/theses/requests"));
    setCapacity(await api("/supervision/capacity"));
  }, []);

  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, [load, setError]);

  const decide = (r, accept) => run(r.id, async () => {
    // Names the co-supervisor shown here, so a swap made meanwhile is refused instead of approved unseen.
    const co = r.co_supervisor ? `?co_supervisor_id=${r.co_supervisor.id}` : "";
    try {
      await api(`/theses/requests/${r.id}/${accept ? "accept" : "decline"}${co}`, { method: "POST" });
    } finally {
      await load(); // a refused, stale request shows its current state
    }
    refreshInbox();
    return `${r.group_name ?? memberNames(r)}: request ${accept ? "accepted" : "declined"}.`;
  });

  const defer = (t, on) => run(`defer-${t.id}`, async () => {
    await api(`/theses/${t.id}/defer`, { method: "PUT", body: { defer: on } });
    await load();
    return on
      ? `${t.code ?? "The thesis"} will be deferred at the end of the semester.`
      : `${t.code ?? "The thesis"} will be completed at the end of the semester.`;
  });

  const decideTitle = (t, approve) => run(`title-${t.id}`, async () => {
    const url = `/proposals/title-changes/${t.title_change_request.id}`;
    try {
      await api(approve ? `${url}/approve` : url, { method: approve ? "POST" : "DELETE" });
    } finally {
      await load(); // an expired request shows its current state
      refreshInbox();
    }
    return `${t.code ?? "The thesis"}: title change ${approve ? "approved" : "rejected"}.`;
  });

  const get = (v) => download(v.download_path, v.original_filename).catch((err) => setError(err.message));

  return (
    <div className="space-y-8">
      <PageHeader
        title="Theses"
        intro="Supervision requests, and every thesis you supervise or co-supervise."
        help={[
          "Every proposal version is kept: nobody can delete one.",
          "Review the latest version on Proposal review: comment on its sections, and as supervisor approve it, ask for changes or reject it.",
          "A group can change its title and abstract once, and only if you, the supervisor, accept within 3 days.",
          "After the P3 submission you can defer a thesis: once means P3 again next semester, twice freezes the student.",
        ]}
      />

      <Alerts error={error} notice={notice} floating onDismiss={clear} />

      {capacity && (
        <div className="card bg-base-100 shadow-xs ring-1 ring-base-300 flex flex-row flex-wrap items-center gap-x-6 gap-y-3 px-5 py-4">
          <p className={`min-w-0 flex-1 text-sm tabular-nums ${capacity.full ? "font-medium text-amber-800" : "text-zinc-600"}`}>
            {capacity.limit === null
              ? `You supervise ${capacity.load} ${capacity.load === 1 ? "group" : "groups"}. The coordinator has set no limit.`
              : `You supervise ${capacity.load} of ${capacity.limit} groups${capacity.full ? ". You are full, so new groups skip you." : `, ${capacity.free} more can ask you.`}`}
          </p>
          {capacity.limit !== null && (
            <progress className={`progress h-1.5 w-full sm:w-48 ${capacity.full ? "progress-warning" : "progress-primary"}`}
              value={capacity.load} max={capacity.limit} aria-label="Groups you supervise, out of your limit" />
          )}
        </div>
      )}

      <Requests requests={requests} decide={decide} busy={busy} />

      {!theses ? (
        <Skeleton rows={3} row="h-28 rounded-xl" className="space-y-4" />
      ) : !theses.length ? (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300"><EmptyState icon={ICONS.file} title="No theses yet">Thesis groups appear here once a supervisor accepts them.</EmptyState></section>
      ) : (
        <ul className="space-y-4">
          {theses.map((t) => (
            <li key={t.id} className="card bg-base-100 shadow-xs ring-1 ring-base-300">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
                <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2">
                  <h2 className="font-semibold tabular-nums text-zinc-900">{t.code ?? "No thesis ID yet"}</h2>
                  <span className="text-sm text-zinc-700"><GroupName thesis={t} /></span>
                  <ThesisBadge status={t.status} />
                  {t.deferrals > 0 && <span className="badge badge-sm badge-soft badge-warning">Deferred {t.deferrals}x</span>}
                  {t.defer_pending && <span className="badge badge-sm badge-soft badge-error">Deferral at semester end</span>}
                </div>
                {t.can_defer && (
                  <button onClick={() => defer(t, !t.defer_pending)} disabled={busy === `defer-${t.id}`}
                    className={t.defer_pending ? "btn btn-sm" : QUIET_DANGER}>
                    {t.defer_pending ? "Undo defer" : "Defer thesis"}
                  </button>
                )}
              </div>
              <div className="space-y-5 p-5">
                <dl className="grid gap-4 sm:grid-cols-3">
                  {t.title && (
                    <div className="min-w-0 sm:col-span-3">
                      <dt className="text-xs font-medium text-zinc-500">Title</dt>
                      <dd className="mt-1 text-sm font-medium text-zinc-900 wrap-anywhere">{t.title}</dd>
                    </div>
                  )}
                  <div className="min-w-0"><dt className="text-xs font-medium text-zinc-500">Supervisor</dt><dd className="mt-1 text-sm text-zinc-900">{fullName(t.supervisor)}</dd></div>
                  <div className="min-w-0"><dt className="text-xs font-medium text-zinc-500">Co-supervisor</dt><dd className="mt-1 text-sm text-zinc-900">
                    {!t.co_supervisor ? "None" : t.co_supervisor_joined ? fullName(t.co_supervisor) : `${fullName(t.co_supervisor)} (not joined yet)`}
                  </dd></div>
                </dl>
                {t.title_change_request && (
                  <div className="space-y-2 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900 ring-1 ring-amber-600/20 ring-inset">
                    <p className="font-medium">The group asks to change the title to "{t.title_change_request.title}"</p>
                    <p className="whitespace-pre-line break-words">New abstract: {t.title_change_request.abstract}</p>
                    <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                      <p>{t.is_supervisor ? "Decide" : "The supervisor must decide"} by {when(t.title_change_request.expires_at)}. They can change it only once.</p>
                      {t.is_supervisor && (
                        <DecideButtons busy={busy === `title-${t.id}`} onReject={() => decideTitle(t, false)} onApprove={() => decideTitle(t, true)}
                          approve="Approve change" />
                      )}
                    </div>
                  </div>
                )}
                {t.versions.length > 0 ? (
                  <div>
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-xs font-medium text-zinc-500">Proposal versions</h3>
                      <Link to="/review" className="text-sm font-medium text-teal-700 hover:underline">Review the latest version →</Link>
                    </div>
                    <ul className="divide-y divide-zinc-200/70 rounded-lg ring-1 ring-zinc-200/70">
                      {t.versions.map((v) => (
                        <li key={v.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                          <VersionInfo v={v} />
                          <div className="flex flex-wrap items-center gap-2">
                            <ReviewBadge v={v} />
                            <button onClick={() => get(v)} aria-label={`Download ${t.code ?? "proposal"} v${v.version_no}`} className="btn btn-sm">Download</button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : (
                  <p className="rounded-lg bg-zinc-50 px-4 py-3 text-sm text-zinc-500 ring-1 ring-zinc-200/70">No proposal versions yet.</p>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
