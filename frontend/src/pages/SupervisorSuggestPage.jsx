import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { Alerts, EmptyState, PageHeader, Person, Skeleton } from "../components/ui";
import { when } from "../format";
import { TOOLS } from "../tools";
import { useAction } from "../useAction";

const LEVEL = {
  "strong match": { badge: "badge-soft badge-primary", bar: "progress-primary" },
  "good match": { badge: "badge-soft badge-primary", bar: "progress-accent" },
  "possible match": { badge: "badge-soft", bar: "progress-neutral" },
};
const SYNC = {
  none: ["No OpenAlex ID", "badge-soft"],
  waiting: ["Waiting to fetch", "badge-soft badge-warning"],
  ok: ["Up to date", "badge-soft badge-primary"],
  failed: ["Could not fetch", "badge-soft badge-error"],
};

function Suggestion({ s }) {
  const level = LEVEL[s.level];
  return (
    <li className="space-y-3 px-5 py-5">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 space-y-1">
          <Person user={s.supervisor} />
          <p className="text-sm tabular-nums text-zinc-500 sm:pl-13">
            {s.free_slots === null ? "No limit on groups" : `${s.free_slots} ${s.free_slots === 1 ? "place" : "places"} left`}
            {" · "}supervises {s.load} {s.load === 1 ? "group" : "groups"}
          </p>
        </div>
        <div className="w-full shrink-0 space-y-1.5 sm:w-44">
          <p className="flex items-center justify-between gap-2">
            <span className={`badge badge-sm ${level.badge}`}>{s.level}</span>
            <span className="text-lg font-semibold tabular-nums text-zinc-900">{s.score}%</span>
          </p>
          <progress className={`progress h-1.5 ${level.bar}`} value={s.score} max={100} aria-label="How close their research is to your topic" />
        </div>
      </div>
      <div className="space-y-3 sm:pl-13">
        {s.basis === "interests" && <p className="text-sm text-zinc-600">Matched on the interests they listed only: they have no papers on file yet.</p>}
        {s.papers.length > 0 && (
          <div className="rounded-lg bg-zinc-50 px-4 py-3 ring-1 ring-zinc-200/70">
            <p className="mb-1.5 text-xs font-medium text-zinc-500">Closest papers</p>
            <ul className="space-y-1.5 text-sm">
              {s.papers.map((p) => (
                <li key={p.title} className="flex items-baseline justify-between gap-3">
                  <span className="min-w-0 wrap-anywhere text-zinc-700">
                    {p.url ? <a href={p.url} target="_blank" rel="noopener noreferrer" className="text-teal-700 hover:underline">{p.title}</a> : p.title}
                    {p.year && <span className="text-zinc-500"> ({p.year})</span>}
                  </span>
                  <span className="shrink-0 tabular-nums text-zinc-500">{p.similarity}%</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {s.interests.length > 0 && (
          <p className="flex flex-wrap items-center gap-1.5 text-sm text-zinc-500">
            Their interests that match:
            {s.interests.map((t) => <span key={t} className="badge badge-sm badge-soft">{t}</span>)}
          </p>
        )}
      </div>
    </li>
  );
}

// The coordinator sees whose research is on file, since a supervisor without any cannot be matched.
function Research({ research, busy, onSync }) {
  return (
    <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
        <div className="min-w-0 max-w-2xl">
          <h2 className="font-semibold text-zinc-900">Supervisors' research on file</h2>
          <p className="mt-0.5 text-sm text-zinc-500">Fetched from OpenAlex when a supervisor adds their ID, then every week. A supervisor with nothing on file cannot be matched.</p>
        </div>
        <button onClick={onSync} disabled={busy || research.waiting > 0} className="btn btn-sm">
          {research.waiting > 0 ? `Fetching ${research.waiting}…` : busy ? "Queuing…" : "Fetch it all again"}
        </button>
      </div>
      {research.faculty.length === 0 ? (
        <EmptyState icon={TOOLS.suggestions.icon} title="No supervisors yet">Approved faculty members appear here.</EmptyState>
      ) : (
        <ul className="divide-y divide-base-300 text-sm">
          {research.faculty.map((r) => {
            const [label, tone] = SYNC[r.sync.status];
            return (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
                <Person user={r} />
                <span className="flex flex-wrap items-center gap-2 tabular-nums text-zinc-500">
                  {r.interests} {r.interests === 1 ? "interest" : "interests"} · {r.sync.papers} {r.sync.papers === 1 ? "paper" : "papers"}
                  {r.sync.synced_at && <> · fetched {when(r.sync.synced_at)}</>}
                  <span className={`badge badge-sm ${tone}`}>{label}</span>
                </span>
                {r.sync.note && <p className="basis-full break-words text-amber-800">{r.sync.note}. It is tried again later; what was fetched before is still used.</p>}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

export default function SupervisorSuggestPage() {
  const { user } = useOutletContext();
  const isCoordinator = user.role === "coordinator";
  const [result, setResult] = useState(null);
  const [research, setResearch] = useState(null);
  const { busy, error, notice, setError, run } = useAction();

  useEffect(() => {
    if (isCoordinator) api("/recommendations/research").then(setResearch).catch((err) => setError(err.message));
  }, [isCoordinator, setError]);

  // While profiles are waiting to be fetched, look again every few seconds.
  useEffect(() => {
    if (!isCoordinator || !research?.waiting) return;
    const timer = setInterval(() => api("/recommendations/research").then(setResearch).catch(() => {}), 5000);
    return () => clearInterval(timer);
  }, [isCoordinator, research?.waiting]);

  const find = (e) => {
    e.preventDefault();
    const topic = new FormData(e.currentTarget).get("topic");
    run("find", async () => {
      setResult(await api("/recommendations/supervisors", { method: "POST", body: { topic } }));
      return null;
    });
  };

  const sync = () =>
    run("sync", async () => {
      setResearch(await api("/recommendations/research/sync", { method: "POST" }));
      return "Supervisors' papers will be fetched again within a few minutes.";
    });

  return (
    <div className="space-y-8">
      <PageHeader
        title="Find a supervisor"
        intro={isCoordinator ? "Describe a group's topic to see which supervisors with room work closest to it." : "Describe your topic to see which supervisors with room work closest to it."}
        help={[
          "Type what the group wants to work on, in your own words. It is matched against each supervisor's papers (from OpenAlex) and the interests they listed. Your topic is not sent anywhere.",
          "Only supervisors who still have room for a group are shown. The percentage is how many of the distinctive words their closest paper shares with your topic: a prompt to look at their work, not a verdict.",
          isCoordinator
            ? "Use it to choose where to place a group in Supervisor allocation."
            : "Then name up to three of them, in order, on the Thesis page. A supervisor can still decline.",
        ]}
      />

      <Alerts error={error} notice={notice} />

      <form onSubmit={find} className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
        <div className="p-5">
          <label className="fieldset">
            Topic
            <textarea name="topic" required minLength={10} maxLength={1000} rows={4} className="textarea w-full resize-y"
              placeholder="e.g. Detecting rice leaf diseases from phone photos with convolutional neural networks" />
          </label>
        </div>
        <div className="flex flex-wrap-reverse items-center justify-between gap-3 border-t border-base-300 bg-zinc-50/60 px-5 py-3">
          {!isCoordinator && <Link to="/thesis" className="text-sm font-medium text-teal-700 hover:underline">Go to the Thesis page</Link>}
          {isCoordinator && <Link to="/allocation" className="text-sm font-medium text-teal-700 hover:underline">Go to Supervisor allocation</Link>}
          <button disabled={busy === "find"} className="btn btn-primary">{busy === "find" ? "Searching…" : "Find supervisors"}</button>
        </div>
      </form>

      {busy === "find" && !result ? (
        <Skeleton rows={2} row="h-28 rounded-xl" className="space-y-4" />
      ) : result ? (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
          <div className="border-b border-base-300 px-5 py-4">
            <h2 className="font-semibold tabular-nums text-zinc-900">{result.suggestions.length} {result.suggestions.length === 1 ? "supervisor" : "supervisors"} with room</h2>
            <p className="mt-0.5 text-sm text-zinc-500">
              {result.considered} with research on file compared.
              {result.full > 0 && ` ${result.full} full and not shown.`}
              {result.without_research > 0 && ` ${result.without_research} with room have not shared their research, so they can't be matched.`}
            </p>
          </div>
          {result.suggestions.length === 0 ? (
            <EmptyState icon={TOOLS.suggestions.icon} title="No close match yet">
              {result.considered === 0
                ? "No supervisor with room has shared their research yet."
                : `No supervisor with room is at ${result.min_score}% or closer. Try describing the topic with other words.`}
            </EmptyState>
          ) : (
            <ul className="divide-y divide-base-300">{result.suggestions.map((s) => <Suggestion key={s.supervisor.id} s={s} />)}</ul>
          )}
        </section>
      ) : null}

      {isCoordinator && (research ? <Research research={research} busy={busy === "sync"} onSync={sync} /> : <Skeleton rows={2} row="h-16 rounded-xl" className="space-y-3" />)}
    </div>
  );
}
