import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Alerts, EmptyState, ICONS, PageHeader, Person, Skeleton } from "../components/ui";
import { personName, when } from "../format";
import { useAction } from "../useAction";

const EVENT = {
  requested: "asked for supervisors",
  asked: "asked",
  declined: "declined",
  expired: "did not answer in time",
  skipped: "skipped",
  accepted: "accepted",
  queued: "joined the queue",
  placed: "placed",
  cancelled: "cancelled the request",
};
const STATE = { asked: "asked", waiting: "next in line", declined: "declined", expired: "no answer", accepted: "accepted", skipped: "skipped" };

function LimitForm({ id, current, placeholder, onSave, onClear, busy }) {
  return (
    <form onSubmit={(e) => { e.preventDefault(); onSave(Number(new FormData(e.currentTarget).get("limit"))); }} className="flex flex-wrap items-center gap-2">
      <input key={current ?? "none"} name="limit" type="number" required min={1} max={50} step={1} defaultValue={current ?? ""}
        placeholder={placeholder} aria-label={`Limit for ${id}`} className="input input-sm w-24" />
      <button disabled={busy} aria-label={`Set limit for ${id}`} className="btn btn-sm">Set</button>
      {/* null keeps an empty slot (visibility hidden, so not focusable) so every row's input lines up. */}
      {onClear !== undefined && <button type="button" onClick={onClear ?? undefined} disabled={busy} aria-label={`Use default limit for ${id}`} className={`btn btn-ghost btn-sm ${onClear ? "" : "invisible"}`}>Use default</button>}
    </form>
  );
}

export default function AllocationPage() {
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState({}); // queued thesis id -> chosen supervisor id
  const { busy, error, notice, setError, run, clear } = useAction();

  useEffect(() => {
    api("/supervision/allocation").then(setData).catch((err) => setError(err.message));
  }, [setError]);

  // Every change returns the fresh allocation, so the page just shows it.
  const act = (key, path, options, message) =>
    run(key, async () => {
      setData(await api(path, options));
      return message;
    });

  const saveDefault = (limit) => act("default", "/supervision/limit", { method: "PUT", body: { limit } }, `Default limit set to ${limit} groups per supervisor.`);
  const place = (q) =>
    act(`place-${q.thesis_id}`, `/supervision/queue/${q.thesis_id}/place`, { method: "POST", body: { supervisor_id: Number(picked[q.thesis_id]) } },
      `${q.group_name ?? "The group"} was placed.`);

  const roomy = data?.supervisors.filter((s) => !s.full) ?? [];

  return (
    <div className="space-y-8">
      <PageHeader
        title="Supervisor allocation"
        intro="Set how many groups a supervisor can take, and place the groups that no supervisor could take."
        help={[
          "A group names up to three supervisors. The first is asked; if they decline, don't answer within the reply window, or are full, the next is asked.",
          "A supervisor is full when the groups they supervise reach their limit. Full supervisors are skipped, and one acceptance that fills them moves their other waiting groups on.",
          "A group with no one left waits in the queue below. You place it with a supervisor who has room, and it is formed straight away.",
          "You see a group's name, members and choices here only to place it. Its thesis stays private to its group and supervisor.",
        ]}
      />

      <Alerts error={error} notice={notice} floating onDismiss={clear} />

      {!data ? (
        <Skeleton rows={3} row="h-28 rounded-xl" className="space-y-4" />
      ) : (
        <>
          <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
              <div className="min-w-0">
                <h2 className="font-semibold text-zinc-900">Supervisors and limits</h2>
                <p className="mt-0.5 text-sm text-zinc-500">
                  {data.default_limit === null ? "No default limit: supervisors are not limited unless you set one for them." : `Default: ${data.default_limit} groups per supervisor.`}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <LimitForm id="everyone" current={data.default_limit} placeholder="Default" busy={busy === "default"} onSave={saveDefault} />
                {data.default_limit !== null && (
                  <button onClick={() => act("clear-default", "/supervision/limit", { method: "DELETE" }, "Default limit removed.")} className="btn btn-ghost btn-sm">Remove default</button>
                )}
              </div>
            </div>
            {data.supervisors.length === 0 ? (
              <EmptyState icon={ICONS.file} title="No supervisors yet">Approved faculty members appear here.</EmptyState>
            ) : (
              <ul className="divide-y divide-base-300">
                {data.supervisors.map((s) => (
                  <li key={s.id} className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
                    <div className="min-w-0 space-y-1.5">
                      <Person user={s} />
                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 sm:pl-13">
                        {s.limit !== null && (
                          <progress className={`progress h-1.5 w-20 ${s.full ? "progress-warning" : "progress-primary"}`} value={s.load} max={s.limit} aria-hidden="true" />
                        )}
                        <p className={`text-sm tabular-nums ${s.full ? "font-medium text-amber-800" : "text-zinc-500"}`}>
                          {s.load} {s.limit === null ? (s.load === 1 ? "group" : "groups") : `of ${s.limit} groups`}{s.full && " · full"}
                          {s.asked > 0 && ` · ${s.asked} waiting for their answer`}
                          {s.has_override && " · own limit"}
                        </p>
                      </div>
                    </div>
                    <LimitForm id={personName(s)} current={s.has_override ? s.limit : null} placeholder={s.limit ?? "No limit"} busy={busy === `limit-${s.id}`}
                      onSave={(limit) => act(`limit-${s.id}`, `/supervision/faculty/${s.id}/limit`, { method: "PUT", body: { limit } }, `${personName(s)}'s limit set to ${limit}.`)}
                      onClear={s.has_override ? () => act(`limit-${s.id}`, `/supervision/faculty/${s.id}/limit`, { method: "DELETE" }, `${personName(s)} uses the default limit again.`) : null} />
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
              <div className="min-w-0">
                <h2 className="font-semibold text-zinc-900">Queue</h2>
                <p className="mt-0.5 text-sm text-zinc-500">Groups no supervisor could take, oldest first.</p>
              </div>            </div>
            {data.queue.length === 0 ? (
              <EmptyState icon={ICONS.check} title="The queue is empty">Groups appear here when none of their choices can take them.</EmptyState>
            ) : (
              <ul className="divide-y divide-base-300">
                {data.queue.map((q) => (
                  <li key={q.thesis_id} className="space-y-4 px-5 py-5">
                    <div className="min-w-0">
                      <p className="font-medium text-zinc-900">{q.group_name ?? "Unnamed group"} <span className="text-sm font-normal text-zinc-500">· since {when(q.requested_at)}</span></p>
                      <p className="mt-1 text-sm text-zinc-600">{q.members.map(personName).join(", ")}</p>
                    </div>
                    <ol className="divide-y divide-zinc-200/70 rounded-lg bg-zinc-50 text-sm text-zinc-600 ring-1 ring-zinc-200/70">
                      {q.choices.map((c) => (
                        <li key={c.rank} className="flex flex-wrap items-center gap-x-2 gap-y-1 px-4 py-2.5">
                          <span className="w-4 tabular-nums text-zinc-400">{c.rank}.</span>
                          <span className="font-medium text-zinc-800">{c.supervisor ? personName(c.supervisor) : "Account deleted"}</span>
                          <span className="text-zinc-500">({STATE[c.state]}{c.state === "skipped" && c.note ? `: ${c.note}` : ""})</span>
                        </li>
                      ))}
                    </ol>
                    <form onSubmit={(e) => { e.preventDefault(); place(q); }} className="grid items-end gap-3 sm:grid-cols-[minmax(0,24rem)_auto] sm:justify-start">
                      <label className="fieldset min-w-0">
                        Place with
                        <select required value={picked[q.thesis_id] ?? ""} onChange={(e) => setPicked((p) => ({ ...p, [q.thesis_id]: e.target.value }))} className="select w-full">
                          <option value="" disabled>{roomy.length ? "Choose a supervisor with room" : "No supervisor has room"}</option>
                          {roomy.map((s) => <option key={s.id} value={s.id}>{personName(s)}{s.limit !== null && ` · ${s.load} of ${s.limit}`}</option>)}
                        </select>
                      </label>
                      <button disabled={busy === `place-${q.thesis_id}` || !picked[q.thesis_id]} className="btn btn-primary">
                        {busy === `place-${q.thesis_id}` ? "Placing…" : "Place group"}
                      </button>
                    </form>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
            <div className="border-b border-base-300 px-5 py-4">
              <h2 className="font-semibold text-zinc-900">Allocation log</h2>
              <p className="mt-0.5 text-sm text-zinc-500">The last {data.log.length} steps, newest first.</p>
            </div>
            {data.log.length === 0 ? (
              <EmptyState icon={ICONS.file} title="Nothing yet">Every supervisor request step is recorded here.</EmptyState>
            ) : (
              <ul className="divide-y divide-base-300 text-sm">
                {data.log.map((e) => (
                  <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-5 py-3">
                    <span className="min-w-0 break-words text-zinc-700">
                      <span className="font-medium">{e.group_name || "A group"}</span>
                      {" "}{EVENT[e.event] ?? e.event}
                      {e.supervisor && e.event !== "requested" && <>: {personName(e.supervisor)}</>}
                      {e.detail && <span className="text-zinc-500"> ({e.detail})</span>}
                      {e.actor && e.event === "placed" && <span className="text-zinc-500"> by {personName(e.actor)}</span>}
                    </span>
                    <span className="shrink-0 text-xs tabular-nums text-zinc-500">{when(e.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
