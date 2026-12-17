import { useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { Alerts, EmptyState, GroupName, PageHeader, Skeleton } from "../components/ui";
import { when } from "../format";
import { TOOLS } from "../tools";
import { useAction } from "../useAction";

const day = (d) => (d ? new Date(`${d}T00:00:00+06:00`).toLocaleDateString(undefined, { dateStyle: "medium", timeZone: "Asia/Dhaka" }) : "date unknown");
const LEVEL = {
  "very close": { badge: "badge-soft badge-error", bar: "progress-error" },
  close: { badge: "badge-soft badge-warning", bar: "progress-warning" },
};
const RUN_STATUS = {
  queued: ["Queued", "badge-soft"],
  running: ["Running", "badge-soft badge-info"],
  ok: ["Done", "badge-soft badge-primary"],
  partial: ["Partly done", "badge-soft badge-warning"],
  failed: ["Failed", "badge-soft badge-error"],
};

function AlertCard({ a }) {
  const level = LEVEL[a.level];
  return (
    <li className={`flex flex-col gap-4 px-5 py-5 sm:flex-row sm:items-start sm:justify-between ${a.unread ? "bg-teal-50/30" : ""}`}>
      <div className="min-w-0 space-y-1.5">
        <p className="flex flex-wrap items-center gap-2">
          {a.unread && <span className="badge badge-sm badge-soft badge-primary">New</span>}
          {a.url ? (
            <a href={a.url} target="_blank" rel="noopener noreferrer"
              className="break-words font-medium text-zinc-900 underline decoration-zinc-300 underline-offset-4 hover:text-teal-700 hover:decoration-teal-600">{a.title}</a>
          ) : (
            <span className="break-words font-medium text-zinc-900">{a.title}</span>
          )}
        </p>
        <p className="break-words text-sm text-zinc-500">
          {a.authors || "Authors unknown"} · {day(a.published_on)} · {a.source_label}
        </p>
        {a.summary && <p className="line-clamp-3 break-words pt-1 text-sm text-zinc-600">{a.summary}</p>}
        <p className="pt-1 text-xs text-zinc-400">Found <span className="tabular-nums">{when(a.created_at)}</span></p>
      </div>
      <div className="w-full shrink-0 rounded-lg bg-zinc-50 p-3 ring-1 ring-zinc-200/70 ring-inset sm:w-40">
        <p className="flex items-center justify-between gap-2">
          <span className={`badge badge-sm capitalize ${level.badge}`}>{a.level}</span>
          <span className="text-lg font-semibold tabular-nums text-zinc-900">{a.similarity}%</span>
        </p>
        <progress className={`progress mt-2 h-1.5 ${level.bar}`} value={a.similarity} max={100} aria-label="Similarity to your topic" />
      </div>
    </li>
  );
}

// The coordinator sees the checks (when, how many groups, how many alerts), never a topic or a paper.
function Runs({ runs, busy, onRun }) {
  return (
    <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
        <div className="min-w-0">
          <h2 className="font-semibold text-zinc-900">Weekly checks</h2>
          <p className="mt-0.5 text-sm text-zinc-500">
            Every {runs.interval_days} days{runs.next_check_after && <> · next one after <span className="tabular-nums">{when(runs.next_check_after)}</span></>}. A paper at {runs.threshold}% similarity or more raises an alert.
          </p>
        </div>
        <button onClick={onRun} disabled={busy || runs.active} className="btn btn-primary btn-sm">
          {runs.active ? "A check is queued or running" : busy ? "Queuing…" : "Run a check now"}
        </button>
      </div>
      {runs.runs.length === 0 ? (
        <EmptyState icon={TOOLS.novelty.icon} title="No checks yet">The first one runs on its own within a minute of the server starting.</EmptyState>
      ) : (
        <ul className="divide-y divide-base-300">
          {runs.runs.map((r) => {
            const [label, tone] = RUN_STATUS[r.status];
            return (
              <li key={r.id} className="space-y-1 px-5 py-4 text-sm">
                <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span className="font-medium text-zinc-900">{r.trigger === "weekly" ? "Weekly check" : "Asked for by the coordinator"}</span>
                  <span className={`badge badge-sm ${tone}`}>{label}</span>
                  <span className="tabular-nums text-zinc-500 sm:ml-auto">{when(r.finished_at ?? r.started_at ?? r.created_at)}</span>
                </p>
                {r.finished_at && (
                  <p className="tabular-nums text-zinc-600">
                    {r.theses_checked} {r.theses_checked === 1 ? "group" : "groups"} checked · {r.papers_seen} papers read · {r.alerts_created} new {r.alerts_created === 1 ? "alert" : "alerts"}
                    {r.failures > 0 && ` · ${r.failures} could not be checked`}
                  </p>
                )}
                {r.detail && <p className="break-words text-amber-800">{r.detail}. They are tried again next time.</p>}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

export default function NoveltyAlertsPage() {
  const { user, refreshInbox } = useOutletContext();
  const isStudent = user.role === "student";
  const isCoordinator = user.role === "coordinator";
  const [theses, setTheses] = useState(null); // supervisors pick a thesis; students only have their own
  const [thesisId, setThesisId] = useState(null);
  const [data, setData] = useState(null);
  const [runs, setRuns] = useState(null);
  const { busy, error, notice, setError, run } = useAction();

  useEffect(() => {
    if (isCoordinator) api("/novelty/runs").then(setRuns).catch((err) => setError(err.message));
  }, [isCoordinator, setError]);

  // While a check is queued or running, look again every few seconds.
  useEffect(() => {
    if (!isCoordinator || !runs?.active) return;
    const timer = setInterval(() => api("/novelty/runs").then(setRuns).catch(() => {}), 5000);
    return () => clearInterval(timer);
  }, [isCoordinator, runs?.active]);

  useEffect(() => {
    if (isStudent || isCoordinator) return;
    api("/theses")
      .then((all) => {
        const rows = all.filter((t) => t.status !== "pending");
        setTheses(rows);
        setThesisId((rows.find((t) => t.status === "active") ?? rows[0])?.id ?? null);
      })
      .catch((err) => setError(err.message));
  }, [isStudent, isCoordinator, setError]);

  useEffect(() => {
    if (isCoordinator || (!isStudent && thesisId === null)) return;
    let stale = false;
    setData(null);
    api(isStudent ? "/novelty/mine" : `/novelty/thesis/${thesisId}`)
      .then((res) => !stale && setData(res))
      .catch((err) => !stale && setError(err.message));
    return () => {
      stale = true;
    };
  }, [isStudent, isCoordinator, thesisId, setError]);

  const markRead = () =>
    run("read", async () => {
      setData(await api(isStudent ? "/novelty/mine/read" : `/novelty/thesis/${thesisId}/read`, { method: "POST" }));
      refreshInbox();
      return null;
    });

  const queueRun = () =>
    run("run", async () => {
      setRuns(await api("/novelty/runs", { method: "POST" }));
      return "A check is queued. It starts within a minute.";
    });

  const noTheses = !isStudent && !isCoordinator && theses && !theses.length;
  const help = isCoordinator
    ? [
        "Every week the app looks for papers published since the last check (OpenAlex, with arXiv as the backup) and compares them with each thesis group's title and abstract.",
        "A paper that is close to a group's topic raises an alert for that group and its supervisor. You see the checks here, never a topic or a paper.",
        "If an outside service is down, the groups it could not answer for are skipped and tried again on the next check. Nothing else in the app is affected.",
        "Only a few words of each topic are sent to those services, never the abstract.",
      ]
    : [
        "Every week the app looks for newly published papers and compares them with your thesis title and abstract. Papers published before your proposal was first uploaded are not alerted: that is the originality check's job.",
        `A paper at ${data?.threshold ?? 30}% similarity or more raises an alert. The percentage is how many of the paper's distinctive words it shares with your topic, so it is a prompt to read it, not a verdict.`,
        "Both the group and its supervisor see the alerts. Reading them clears your own badge, not the other side's.",
      ];

  return (
    <div className="space-y-8">
      <PageHeader
        title="Novelty alerts"
        intro={isCoordinator ? "The weekly checks for new research that clashes with a group's topic." : "New papers close to your thesis topic, found by the weekly check."}
        help={help}
      />

      {!isStudent && !isCoordinator && theses?.length > 0 && (
        <div className="flex flex-wrap items-end gap-x-4 gap-y-1">
          <label className="fieldset w-full max-w-md py-0">
            Thesis
            <select value={thesisId ?? ""} onChange={(e) => setThesisId(Number(e.target.value))} className="select w-full">
              {theses.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.code ?? "No thesis ID yet"} · {t.group_name ?? "Unnamed group"}{t.status !== "active" ? ` (${t.status === "dropped" ? "archived" : t.status})` : ""}
                </option>
              ))}
            </select>
          </label>
          {theses.find((t) => t.id === thesisId) && <p className="pb-2.5 text-sm text-zinc-500">Group <GroupName thesis={theses.find((t) => t.id === thesisId)} /></p>}
        </div>
      )}

      <Alerts error={error} notice={notice} />

      {isCoordinator ? (
        runs ? <Runs runs={runs} busy={busy === "run"} onRun={queueRun} /> : <Skeleton rows={2} row="h-20 rounded-xl" className="space-y-4" />
      ) : noTheses ? (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300"><EmptyState icon={TOOLS.novelty.icon} title="No theses yet">Thesis groups appear here once a supervisor has accepted them.</EmptyState></section>
      ) : data && !data.thesis ? (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300"><EmptyState icon={TOOLS.novelty.icon} title="Nothing to watch yet">{data.block}.</EmptyState></section>
      ) : (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
            <div className="min-w-0">
              <h2 className="font-semibold text-zinc-900">Alerts {data && data.alerts.length > 0 && <span className="text-sm font-normal tabular-nums text-zinc-500">· {data.alerts.length}{data.unread > 0 && `, ${data.unread} new`}</span>}</h2>
              {data && (
                <p className="mt-0.5 text-sm text-zinc-500">
                  {data.last_checked_at ? <>Last checked <span className="tabular-nums">{when(data.last_checked_at)}</span></> : "Not checked yet"}
                  {data.next_check_after && <> · next after <span className="tabular-nums">{when(data.next_check_after)}</span></>}
                </p>
              )}
            </div>
            {data?.unread > 0 && <button onClick={markRead} disabled={busy === "read"} className="btn btn-sm">Mark all as read</button>}
          </div>
          {data?.block && <p className="border-b border-base-300 bg-zinc-50 px-5 py-3 text-sm text-zinc-700">{data.block}.</p>}
          {!data ? (
            <Skeleton row="h-24 rounded-lg" />
          ) : !data.alerts.length ? (
            <EmptyState icon={TOOLS.novelty.icon} title={data.monitored ? "No clashing papers found" : "Nothing is being watched"}>
              {data.monitored ? "When the weekly check finds a new paper close to your topic, it appears here." : "Alerts start once there is a topic to watch."}
            </EmptyState>
          ) : (
            <ul className="divide-y divide-base-300">{data.alerts.map((a) => <AlertCard key={a.id} a={a} />)}</ul>
          )}
        </section>
      )}
    </div>
  );
}
