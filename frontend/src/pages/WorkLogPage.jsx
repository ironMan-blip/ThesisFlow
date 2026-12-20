import { useCallback, useEffect, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { Alerts, ConfirmDialog, EmptyState, Icon, ICONS, PageHeader, Skeleton } from "../components/ui";
import { personName, when } from "../format";
import { TOOLS } from "../tools";
import { useAction } from "../useAction";

// The API sends weeks as plain dates ("2026-11-14"). Read them as UTC and print them as UTC, so no zone shifts the day.
const day = (iso, withYear = false) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, {
    day: "numeric", month: "short", ...(withYear ? { year: "numeric" } : {}), timeZone: "UTC",
  });
const weekLabel = (start, end) => `${day(start)} – ${day(end, true)}`;
const addDays = (iso, n) => new Date(new Date(`${iso}T00:00:00Z`).getTime() + n * 86400000).toISOString().slice(0, 10);
const hoursLabel = (h) => `${h} ${h === 1 ? "hour" : "hours"}`;

function QuietBadge({ note }) {
  return (
    <span className="badge bg-amber-50 text-amber-800 ring-amber-600/20">
      <Icon className="size-3.5">{ICONS.alert}</Icon>
      {note}
    </span>
  );
}

// Faculty: every flagged member of the theses they supervise, with a jump to that thesis.
function QuietAlert({ rows, onOpen }) {
  if (!rows?.length) return null;
  return (
    <section className="card overflow-hidden bg-base-100 shadow-xs ring-1 ring-amber-300/80">
      <div className="border-b border-amber-200 bg-amber-50/70 px-5 py-4">
        <h2 className="font-semibold text-amber-950">Gone quiet</h2>
        <p className="mt-1 text-sm text-zinc-600">These members have logged no work for a while.</p>
      </div>
      <ul className="divide-y divide-base-300">
        {rows.map((q) => (
          <li key={`${q.thesis_id}-${q.student.id}`} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
            <div className="min-w-0">
              <p className="font-medium">{personName(q.student)} <span className="text-sm font-normal text-zinc-500">· {q.thesis_code}</span></p>
              <p className="mt-0.5 text-sm text-zinc-600">
                {q.quiet_note}
                {q.last_logged_week ? ` · last log: week of ${day(q.last_logged_week, true)}` : " · nothing logged yet"}
              </p>
            </div>
            <button onClick={() => onOpen(q.thesis_id)} className="btn btn-sm">View log</button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Members({ data }) {
  return (
    <section className="card overflow-hidden bg-base-100 shadow-xs ring-1 ring-base-300">
      <div className="border-b border-base-300 px-5 py-4">
        <h2 className="font-semibold">Members</h2>
        <p className="mt-1 text-sm text-zinc-600">A member is flagged after {data.quiet_weeks} whole weeks with nothing logged.</p>
      </div>
      <ul className="divide-y divide-base-300">
        {data.members.map((m) => (
          <li key={m.student.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
            <div className="min-w-0">
              <p className="font-medium">{personName(m.student)}</p>
              <p className="mt-0.5 text-sm text-zinc-500">
                {hoursLabel(m.total_hours)} over {m.weeks_logged} {m.weeks_logged === 1 ? "week" : "weeks"}
                {m.last_logged_week && ` · last log: week of ${day(m.last_logged_week, true)}`}
              </p>
            </div>
            {m.quiet && <QuietBadge note={m.quiet_note} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

// Add an entry, or edit one (`entry` set; its week can't change). The page remounts it with a new key after each save.
function LogForm({ data, entry, saving, onSubmit, onCancel }) {
  const submit = (e) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    onSubmit({
      ...(entry ? {} : { week_of: f.get("week_of") }),
      hours: Number(f.get("hours")),
      description: f.get("description"),
    });
  };

  return (
    <form onSubmit={submit} className="card space-y-5 bg-base-100 shadow-xs ring-1 ring-base-300 p-6 lg:col-span-2">
      <h2 className="font-semibold">{entry ? "Edit entry" : "Log your week"}</h2>
      {entry ? (
        <p className="text-sm text-zinc-600">Week of <strong className="font-medium">{weekLabel(entry.week_start, entry.week_end)}</strong></p>
      ) : (
        <label className="fieldset">
          Week
          <select name="week_of" required className="select w-full" defaultValue={data.missing_weeks[0]}>
            {data.missing_weeks.map((w) => (
              <option key={w} value={w}>
                {weekLabel(w, addDays(w, 6))}{w === data.current_week_start ? " (this week)" : ""}
              </option>
            ))}
          </select>
        </label>
      )}
      <label className="fieldset">
        Hours worked
        <input name="hours" type="number" required min={data.hours_step} max={data.max_hours} step={data.hours_step}
          defaultValue={entry?.hours} placeholder="e.g. 12.5" className="input w-full" />
      </label>
      <label className="fieldset">
        What you did
        <textarea name="description" required rows={5} maxLength={data.max_description_chars} defaultValue={entry?.description}
          placeholder="Reading, writing, experiments, meetings…" className="textarea w-full resize-y" />
      </label>
      <div className="flex gap-2">
        {entry && <button type="button" onClick={onCancel} className="btn flex-1">Cancel</button>}
        <button disabled={saving} className="btn btn-primary flex-1">{saving ? "Saving…" : entry ? "Save changes" : "Add entry"}</button>
      </div>
    </form>
  );
}

function LogRow({ log, showWho, onEdit, onRemove }) {
  return (
    <li className="px-5 py-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-medium">{weekLabel(log.week_start, log.week_end)}</h3>
          <p className="mt-0.5 text-xs text-zinc-500">
            {showWho && log.student && <>{personName(log.student)} · </>}
            {log.updated_at !== log.created_at ? `Updated ${when(log.updated_at)}` : `Logged ${when(log.created_at)}`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="badge badge-soft badge-primary tabular-nums">{hoursLabel(log.hours)}</span>
          {log.can_edit && (
            <>
              <button onClick={() => onEdit(log)} className="btn btn-sm">Edit</button>
              <button onClick={() => onRemove(log)} className="btn btn-ghost btn-sm text-zinc-600 hover:bg-red-50 hover:text-red-700 focus-visible:text-red-700">Remove</button>
            </>
          )}
        </div>
      </div>
      <p className="mt-3 whitespace-pre-wrap break-words text-sm text-zinc-700">{log.description}</p>
    </li>
  );
}

export default function WorkLogPage() {
  const { user } = useOutletContext();
  const isStudent = user.role === "student";
  const [theses, setTheses] = useState(null); // faculty pick a thesis; students only have their own
  const [thesisId, setThesisId] = useState(null);
  const [quiet, setQuiet] = useState(null);
  const [data, setData] = useState(null);
  const [editing, setEditing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const [formKey, setFormKey] = useState(0);
  const { busy, error, notice, setError, run } = useAction();
  const formRef = useRef(null);

  const fetchList = useCallback((id) => api(isStudent ? "/work-logs/mine" : `/work-logs/thesis/${id}`), [isStudent]);

  useEffect(() => {
    if (isStudent) return;
    Promise.all([api("/theses"), api("/work-logs/quiet")])
      .then(([rows, flagged]) => {
        setTheses(rows);
        setQuiet(flagged);
        // Open the first flagged thesis, else the first active one.
        const first = rows.find((t) => t.id === flagged[0]?.thesis_id) ?? rows.find((t) => t.status === "active") ?? rows[0];
        setThesisId(first?.id ?? null);
      })
      .catch((err) => setError(err.message));
  }, [isStudent, setError]);

  useEffect(() => {
    if (!isStudent && thesisId === null) return;
    let stale = false;
    setData(null);
    setEditing(null);
    fetchList(thesisId)
      .then((res) => !stale && setData(res))
      .catch((err) => !stale && setError(err.message));
    return () => {
      stale = true;
    };
  }, [isStudent, thesisId, fetchList, setError]);

  const reload = async () => setData(await fetchList(thesisId));

  const save = (payload) =>
    run("save", async () => {
      if (editing) await api(`/work-logs/${editing.id}`, { method: "PUT", body: payload });
      else await api("/work-logs/mine", { method: "POST", body: payload });
      const wasEditing = !!editing;
      setEditing(null);
      setFormKey((k) => k + 1);
      await reload();
      return wasEditing ? "Entry updated." : "Entry added.";
    });

  const confirmRemove = () => {
    const entry = removing;
    setRemoving(null);
    run("remove", async () => {
      await api(`/work-logs/${entry.id}`, { method: "DELETE" });
      if (editing?.id === entry.id) setEditing(null);
      await reload();
      return "Entry removed.";
    });
  };

  const edit = (entry) => {
    setEditing(entry);
    formRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const noTheses = !isStudent && theses && !theses.length;
  const canAdd = !!data?.can_log || !!editing;

  return (
    <div className="space-y-8">
      <PageHeader
        title="Work log"
        intro={isStudent
          ? "Log the hours you worked and what you did each week. Weeks run Saturday to Friday. If you log nothing for two weeks, your supervisor is shown a warning."
          : "Weekly hours and work for each thesis group member. Members who log nothing for two weeks are flagged. Only the student can write entries; you can read them."}
      />

      {!isStudent && <QuietAlert rows={quiet} onOpen={setThesisId} />}

      {!isStudent && theses?.length > 0 && (
        <label className="fieldset max-w-md">
          Thesis
          <select value={thesisId ?? ""} onChange={(e) => setThesisId(Number(e.target.value))} className="select w-full">
            {theses.map((t) => {
              const flagged = quiet?.some((q) => q.thesis_id === t.id);
              return (
                <option key={t.id} value={t.id}>
                  {flagged ? "⚠ " : ""}{t.code} · {t.student ? t.student.full_name : "Account deleted"}
                  {t.status !== "active" ? ` (${t.status === "dropped" ? "archived" : t.status})` : ""}
                </option>
              );
            })}
          </select>
        </label>
      )}

      <Alerts error={error} notice={notice} />
      {data?.log_block && (
        <p className="rounded-lg bg-zinc-50 px-3 py-2 text-sm text-zinc-700 ring-1 ring-zinc-200/70 ring-inset">{data.log_block}.</p>
      )}

      {noTheses ? (
        <section className="card overflow-hidden bg-base-100 shadow-xs ring-1 ring-base-300"><EmptyState icon={TOOLS.work_log.icon} title="No theses yet">Thesis groups appear here once a supervisor accepts them.</EmptyState></section>
      ) : isStudent && data && !data.thesis ? (
        <section className="card overflow-hidden bg-base-100 shadow-xs ring-1 ring-base-300"><EmptyState icon={TOOLS.work_log.icon} title="No thesis group yet">Once your supervisor accepts your group, you can log your weekly work here.</EmptyState></section>
      ) : (
        <>
          {data?.members.length > 0 && <Members data={data} />}
          <div ref={formRef} className="grid items-start gap-6 scroll-mt-6 lg:grid-cols-5">
            {canAdd && (
              <LogForm key={`${editing?.id ?? "new"}-${formKey}`} data={data} entry={editing} saving={busy === "save"}
                onSubmit={save} onCancel={() => setEditing(null)} />
            )}
            <section className={`card overflow-hidden bg-base-100 shadow-xs ring-1 ring-base-300 ${canAdd ? "lg:col-span-3" : "lg:col-span-5"}`}>
              <div className="flex items-center justify-between border-b border-base-300 px-5 py-4">
                <h2 className="font-semibold">Weekly entries</h2>
                {data?.logs.length > 0 && <span className="text-sm tabular-nums text-zinc-500">{data.logs.length} total</span>}
              </div>
              {!data ? (
                <Skeleton row="h-20 rounded-lg" />
              ) : !data.logs.length ? (
                <EmptyState icon={TOOLS.work_log.icon} title="Nothing logged yet">
                  {isStudent ? "Your weekly entries will appear here." : "Weekly entries will appear here, newest first."}
                </EmptyState>
              ) : (
                <ul className="divide-y divide-base-300">
                  {data.logs.map((l) => (
                    <LogRow key={l.id} log={l} showWho={!isStudent} onEdit={edit} onRemove={setRemoving} />
                  ))}
                </ul>
              )}
            </section>
          </div>
        </>
      )}

      <ConfirmDialog open={!!removing} title="Remove this entry?" confirm="Yes, remove" danger
        onCancel={() => setRemoving(null)} onConfirm={confirmRemove}>
        This permanently deletes the entry for that week. You can log the week again afterwards.
      </ConfirmDialog>
    </div>
  );
}
