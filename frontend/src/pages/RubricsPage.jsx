import { useEffect, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { Alerts, ConfirmDialog, EmptyState, PageHeader, Skeleton } from "../components/ui";
import { personName, when } from "../format";
import { TOOLS } from "../tools";
import { useAction } from "../useAction";

function RubricTable({ rubric }) {
  return (
    <ul className="divide-y divide-base-300">
      {rubric.criteria.map((c) => (
        <li key={c.id} className="flex items-start justify-between gap-4 px-5 py-4">
          <div className="min-w-0">
            <p className="font-medium">{c.name}</p>
            {c.description && <p className="mt-1 whitespace-pre-wrap break-words text-sm text-zinc-600">{c.description}</p>}
          </div>
          <span className="badge badge-soft badge-primary shrink-0 tabular-nums">{c.weight}%</span>
        </li>
      ))}
      <li className="flex items-center justify-between bg-zinc-50/60 px-5 py-3 text-sm">
        <span className="font-medium text-zinc-700">Total</span>
        <span className="tabular-nums font-medium">{rubric.total_weight}%</span>
      </li>
    </ul>
  );
}

// Make or change one phase's rubric. The page remounts it with a new key after each save or cancel.
function RubricEditor({ rubric, data, saving, onSave, onCancel }) {
  const nextKey = useRef(0);
  const [rows, setRows] = useState(() =>
    rubric.criteria.length
      ? rubric.criteria.map((c) => ({ key: `c${c.id}`, name: c.name, description: c.description, weight: String(c.weight) }))
      : [{ key: "n-first", name: "", description: "", weight: "" }],
  );
  const patch = (key, change) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...change } : r)));
  // Shown only as a guide while typing; the API does the real check when you save.
  const total = rows.reduce((sum, r) => sum + (Number(r.weight) || 0), 0);

  const submit = (e) => {
    e.preventDefault();
    onSave({
      criteria: rows
        .filter((r) => r.name.trim() || r.weight !== "" || r.description.trim())
        .map((r) => ({ name: r.name, description: r.description, weight: r.weight === "" ? 0 : Number(r.weight) })),
    });
  };

  return (
    <form onSubmit={submit} className="space-y-5 p-5">
      <ul className="space-y-3">
        {rows.map((r, i) => (
          <li key={r.key} className="space-y-2 rounded-xl bg-zinc-50 p-3 ring-1 ring-base-300 ring-inset">
            <div className="flex gap-2">
              <input value={r.name} onChange={(e) => patch(r.key, { name: e.target.value })} maxLength={data.max_name_chars}
                required aria-label={`Criterion ${i + 1} name`} placeholder="Criterion, e.g. Method" className="input w-full" />
              <div className="relative w-28 shrink-0">
                <input value={r.weight} onChange={(e) => patch(r.key, { weight: e.target.value })} type="number" min="1"
                  max={data.required_total} step="1" required aria-label={`Criterion ${i + 1} weight in percent`}
                  placeholder="Weight" className="input w-full pr-7" />
                <span className="pointer-events-none absolute inset-y-0 right-3 grid place-items-center text-sm text-zinc-500">%</span>
              </div>
            </div>
            <textarea value={r.description} onChange={(e) => patch(r.key, { description: e.target.value })} rows={2}
              maxLength={data.max_description_chars} aria-label={`Criterion ${i + 1} description (optional)`}
              placeholder="What the panel looks for (optional)" className="textarea w-full resize-y" />
            <button type="button" onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}
              disabled={rows.length === 1} className="btn btn-ghost btn-sm text-zinc-600 hover:bg-red-50 hover:text-red-700 focus-visible:text-red-700">Remove criterion</button>
          </li>
        ))}
      </ul>
      {rows.length < data.max_criteria && (
        <button type="button" className="btn btn-sm"
          onClick={() => setRows((rs) => [...rs, { key: `n${nextKey.current++}`, name: "", description: "", weight: "" }])}>
          Add a criterion
        </button>
      )}
      <p className={`text-sm tabular-nums ${total === data.required_total ? "text-teal-800" : "text-amber-800"}`} aria-live="polite">
        Total: {total}% of {data.required_total}%
      </p>
      <div className="flex gap-2">
        <button type="button" onClick={onCancel} className="btn flex-1">Cancel</button>
        <button disabled={saving} className="btn btn-primary flex-1">{saving ? "Saving…" : "Save rubric"}</button>
      </div>
    </form>
  );
}

export default function RubricsPage() {
  const { user } = useOutletContext();
  const [data, setData] = useState(null);
  const [phase, setPhase] = useState(user.phase ?? "P1");
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [formKey, setFormKey] = useState(0);
  const { busy, error, notice, setError, run } = useAction();

  const load = () => api("/rubrics").then(setData);

  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, [setError]);

  const rubric = data?.rubrics.find((r) => r.phase === phase);
  const pick = (p) => {
    setPhase(p);
    setEditing(false);
  };
  const closeEditor = () => {
    setEditing(false);
    setFormKey((k) => k + 1);
  };

  const save = (payload) =>
    run("save", async () => {
      const wasSet = rubric.is_set;
      await api(`/rubrics/${phase}`, { method: "PUT", body: payload });
      closeEditor();
      await load();
      return wasSet ? `${phase} rubric saved.` : `${phase} rubric created.`;
    });

  const confirmRemove = () => {
    setRemoving(false);
    run("remove", async () => {
      await api(`/rubrics/${phase}`, { method: "DELETE" });
      closeEditor();
      await load();
      return `${phase} rubric removed.`;
    });
  };

  return (
    <div className="space-y-8">
      <PageHeader
        title="Marking rubrics"
        intro={data?.can_edit
          ? "Make one rubric for each phase: the things the panel marks, and how much each is worth. The weights must add up to 100%."
          : "What each phase is marked on, and how much each criterion is worth. The coordinator sets the rubrics."}
      />
      <Alerts error={error} notice={notice} />

      <div role="tablist" aria-label="Phase" className="tabs tabs-box w-fit bg-zinc-200/60">
        {["P1", "P2", "P3"].map((p) => {
          const r = data?.rubrics.find((x) => x.phase === p);
          return (
            <button key={p} role="tab" aria-selected={p === phase} onClick={() => pick(p)}
              className={`tab gap-1.5 ${p === phase ? "tab-active font-medium" : ""}`}>
              {p}
              {r && !r.is_set && <span className="text-xs font-normal opacity-70">not set</span>}
              {user.phase === p && <span className="text-xs font-normal opacity-80">· your phase</span>}
            </button>
          );
        })}
      </div>

      <section className="card overflow-hidden bg-base-100 shadow-xs ring-1 ring-base-300">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
          <div>
            <h2 className="font-semibold">{phase} rubric</h2>
            {rubric?.is_set && (
              <p className="mt-0.5 text-xs text-zinc-500">
                Version {rubric.version} · updated {when(rubric.updated_at)}
                {rubric.updated_by && <> by {personName(rubric.updated_by)}</>}
              </p>
            )}
          </div>
          {data?.can_edit && rubric && !editing && (
            <div className="flex gap-2">
              <button onClick={() => setEditing(true)} className="btn btn-sm">{rubric.is_set ? "Edit" : "Make rubric"}</button>
              {rubric.is_set && <button onClick={() => setRemoving(true)} className="btn btn-ghost btn-sm text-zinc-600 hover:bg-red-50 hover:text-red-700 focus-visible:text-red-700">Remove</button>}
            </div>
          )}
        </div>
        {!data ? (
          <Skeleton row="h-14 rounded-lg" />
        ) : editing ? (
          <RubricEditor key={`${phase}-${formKey}`} rubric={rubric} data={data} saving={busy === "save"}
            onSave={save} onCancel={closeEditor} />
        ) : !rubric.is_set ? (
          <EmptyState icon={TOOLS.rubrics.icon} title={`No ${phase} rubric yet`}>
            {data.can_edit ? "Use “Make rubric” to add the criteria and their weights." : "The coordinator hasn't made this rubric yet."}
          </EmptyState>
        ) : (
          <RubricTable rubric={rubric} />
        )}
      </section>

      <ConfirmDialog open={removing} title={`Remove the ${phase} rubric?`} confirm="Yes, remove" danger
        onCancel={() => setRemoving(false)} onConfirm={confirmRemove}>
        The criteria for this phase are deleted. You can make a new rubric afterwards.
      </ConfirmDialog>
    </div>
  );
}
