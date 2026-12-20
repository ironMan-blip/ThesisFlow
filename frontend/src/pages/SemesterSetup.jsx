import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { QUIET_DANGER, ConfirmDialog, Icon, ICONS, Skeleton } from "../components/ui";
import { when } from "../format";

const DEFAULT_STEPS = [
  { key: "form_group", label: "Form group", defaultOpen: true },
  { key: "pick_supervisor", label: "Pick supervisor", defaultOpen: true },
  { key: "P1", label: "Pre-Thesis 1 (P1)", defaultOpen: true },
  { key: "P2", label: "Pre-Thesis 2 (P2)", defaultOpen: true },
  { key: "P3", label: "Final Thesis (P3)", defaultOpen: true },
  { key: "defense", label: "Final defense", defaultOpen: false },
];

// Coordinator part of the Deadlines page: `children` (the deadlines) render between the step controls and the
// irreversible "Create new semester" form. `action` is the page's useAction, so the page shows one set of alerts.
export default function SemesterSetup({ action, onCreated, children }) {
  const [current, setCurrent] = useState(null);
  const [history, setHistory] = useState([]);
  const [pendingCreate, setPendingCreate] = useState(null);
  const { busy, setError, run } = action;

  const load = useCallback(async () => {
    const [cur, list] = await Promise.all([
      api("/semesters/current"),
      api("/semesters"),
    ]);
    setCurrent(cur);
    setHistory(list);
  }, []);

  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, [load, setError]);

  const toggleStep = (step) => {
    const nextState = !step.is_open;
    run(`step-${step.key}`, async () => {
      const updated = await api(`/semesters/current/steps/${step.key}`, {
        method: "PATCH",
        body: { is_open: nextState },
      });
      setCurrent(updated);
      setHistory((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      return `${step.label} is now ${nextState ? "open" : "closed"}.`;
    });
  };

  const setAllSteps = (isOpen) => {
    run("bulk-steps", async () => {
      const updated = await api("/semesters/current/steps", {
        method: "PATCH",
        body: {
          form_group: isOpen,
          pick_supervisor: isOpen,
          P1: isOpen,
          P2: isOpen,
          P3: isOpen,
          defense: isOpen,
        },
      });
      setCurrent(updated);
      setHistory((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      return `All semester steps are now ${isOpen ? "open" : "closed"}.`;
    });
  };

  const handleCreateSubmit = (e) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const payload = {
      name: f.get("name"),
      registration_opens_local: f.get("registration_opens_local") || null,
      registration_closes_local: f.get("registration_closes_local") || null,
      form_group_open: f.has("step_form_group"),
      pick_supervisor_open: f.has("step_pick_supervisor"),
      p1_open: f.has("step_P1"),
      p2_open: f.has("step_P2"),
      p3_open: f.has("step_P3"),
      defense_open: f.has("step_defense"),
    };

    // A new semester always rolls groups over, so always confirm first.
    setPendingCreate({ payload, form: e.currentTarget });
  };

  const executeCreate = (payload, form) => {
    setPendingCreate(null);
    run("create", async () => {
      const created = await api("/semesters", {
        method: "POST",
        body: payload,
      });
      form?.reset();
      await Promise.all([load(), onCreated()]);
      if (created.rollover_summary) {
        const r = created.rollover_summary;
        return `Created "${created.name}" and rolled over students (${r.advanced} advanced, ${r.completed} completed, ${r.deferred} deferred, ${r.frozen} frozen, ${r.restarted} restarted).`;
      }
      return `Created new semester "${created.name}".`;
    });
  };

  return (
    <>
      {!current ? (
        <Skeleton rows={3} row="h-28 rounded-xl" className="space-y-4" />
      ) : (
        <>
          <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-semibold text-zinc-900">{current.name}</h2>
                  <span className="badge badge-sm badge-soft badge-primary">Active semester</span>
                </div>
                {/* P1 registration dates are shown and edited in the P1 registration card below. */}
                <p className="mt-0.5 text-sm text-zinc-500">Started {when(current.started_at)}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setAllSteps(true)}
                  disabled={busy === "bulk-steps"}
                  className="btn btn-sm"
                >
                  Open all steps
                </button>
                <button
                  type="button"
                  onClick={() => setAllSteps(false)}
                  disabled={busy === "bulk-steps"}
                  className={QUIET_DANGER}
                >
                  Close all steps
                </button>
              </div>
            </div>

            <div>
              <h3 className="border-b border-base-300 bg-zinc-50/60 px-5 py-2 text-xs font-medium text-zinc-500">Step controls</h3>
              <ul className="grid gap-px bg-base-300 md:grid-cols-2">
                {current.steps.map((step) => (
                  <li key={step.key} className="flex items-center justify-between gap-4 bg-base-100 px-5 py-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-medium text-zinc-900">{step.label}</span>
                        <span
                          className={`badge badge-sm ${
                            step.is_open
                              ? "badge-soft badge-primary"
                              : "badge-soft"
                          }`}
                        >
                          {step.is_open ? "Open" : "Closed"}
                        </span>
                      </div>
                      <p className="mt-0.5 text-xs text-zinc-500">{step.description}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => toggleStep(step)}
                      disabled={busy === `step-${step.key}`}
                      aria-label={`${step.is_open ? "Close" : "Open"} ${step.label}`}
                      className={`btn btn-sm w-24 shrink-0 ${step.is_open ? "" : "btn-primary"}`}
                    >
                      {busy === `step-${step.key}`
                        ? "Saving…"
                        : step.is_open
                          ? "Close step"
                          : "Open step"}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </section>

          {children}

          <form onSubmit={handleCreateSubmit} className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
            <div className="border-b border-base-300 px-5 py-4">
              <h2 className="font-semibold text-zinc-900">Create new semester</h2>
              <p className="mt-0.5 text-sm text-zinc-500">
                Start a new semester term and configure which steps open immediately.
              </p>
            </div>

            <div className="space-y-5 p-5">
            <div className="grid gap-4 md:grid-cols-3">
              <label className="fieldset">
                Semester name
                <input
                  name="name"
                  required
                  maxLength={80}
                  placeholder="e.g. Spring 2027"
                  className="input w-full"
                />
              </label>
              <label className="fieldset">
                P1 registration opens (Dhaka, optional)
                <input name="registration_opens_local" type="datetime-local" className="input w-full" />
              </label>
              <label className="fieldset">
                P1 registration closes (Dhaka, optional)
                <input name="registration_closes_local" type="datetime-local" className="input w-full" />
              </label>
            </div>

            <fieldset>
              <legend className="text-xs">Initial open steps</legend>
              <div className="mt-2 grid gap-2 sm:grid-cols-2 md:grid-cols-3">
                {DEFAULT_STEPS.map((s) => (
                  <label
                    key={s.key}
                    className="flex cursor-pointer items-center gap-2.5 rounded-lg bg-zinc-50 px-3 py-2 text-sm text-zinc-800 ring-1 ring-zinc-200/70 ring-inset transition hover:bg-zinc-100/70"
                  >
                    <input
                      type="checkbox"
                      name={`step_${s.key}`}
                      defaultChecked={s.defaultOpen}
                      className="size-4 accent-teal-700"
                    />
                    {s.label}
                  </label>
                ))}
              </div>
            </fieldset>

            <p className="flex gap-2.5 rounded-lg bg-amber-50/70 px-3.5 py-3 text-sm text-amber-950 ring-1 ring-amber-600/20 ring-inset">
              <Icon className="mt-px size-4 text-amber-700">{ICONS.alert}</Icon>
              <span>
                <span className="font-medium">Active groups from the previous semester move on</span>
                <span className="block text-xs text-amber-800">
                  Moves submitted groups to their next phase and freezes groups that missed a closed deadline. Deadlines are kept: groups still working to an open deadline carry on with it.
                </span>
              </span>
            </p>
            </div>

            <div className="flex justify-end gap-2 border-t border-base-300 bg-zinc-50/60 px-5 py-3">
              <button disabled={busy === "create"} className="btn btn-primary">
                {busy === "create" ? "Creating…" : "Create semester"}
              </button>
            </div>
          </form>

          {history.length > 1 && (
            <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
              <div className="border-b border-base-300 px-5 py-4">
                <h2 className="font-semibold text-zinc-900">Previous semesters</h2>
              </div>
              <ul className="divide-y divide-base-300">
                {history.slice(1).map((sem) => (
                  <li key={sem.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-sm">
                    <span className="font-medium text-zinc-800">{sem.name}</span>
                    <span className="text-zinc-500">Started {when(sem.started_at)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}

      <ConfirmDialog
        open={!!pendingCreate}
        title="Create semester and advance students?"
        confirm="Yes, create & advance"
        onCancel={() => setPendingCreate(null)}
        onConfirm={() => executeCreate(pendingCreate.payload, pendingCreate.form)}
      >
        This will advance submitted thesis groups to their next phase, freeze groups that missed a closed deadline, keep every deadline, and start "{pendingCreate?.payload.name}". This cannot be undone.
      </ConfirmDialog>
    </>
  );
}