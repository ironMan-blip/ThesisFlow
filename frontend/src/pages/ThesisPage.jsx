import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { Alerts, Icon, ICONS, PageHeader, Person, Skeleton, ThesisBadge } from "../components/ui";
import { memberNames, personName, when } from "../format";
import { useAction } from "../useAction";
import GroupSection from "./GroupSection";

const CHOICE_STATE = {
  asked: ["Asked now", "bg-teal-50 text-teal-800 ring-teal-600/20"],
  waiting: ["Next in line", "bg-zinc-50 text-zinc-600 ring-zinc-200"],
  declined: ["Declined", "bg-red-50 text-red-800 ring-red-600/20"],
  expired: ["No answer", "bg-amber-50 text-amber-800 ring-amber-600/20"],
  accepted: ["Accepted", "bg-teal-50 text-teal-800 ring-teal-600/20"],
  skipped: ["Skipped", "bg-zinc-50 text-zinc-600 ring-zinc-200"],
};
const SKIP_WHY = { full: "full", unavailable: "unavailable", placed: "placed by the coordinator", "not needed": "not needed" };

// Where each of the group's supervisor choices stands, in the order they are asked.
function Choices({ choices }) {
  return (
    <ol className="divide-y divide-zinc-200/70 rounded-lg bg-zinc-50 ring-1 ring-zinc-200/70" aria-label="Your supervisor choices">
      {choices.map((c) => {
        const [label, tone] = CHOICE_STATE[c.state];
        return (
          <li key={c.rank} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-3 text-sm">
            <span className="grid size-6 shrink-0 place-items-center rounded-full bg-white text-xs font-semibold tabular-nums text-zinc-600 ring-1 ring-zinc-200">{c.rank}</span>
            <span className="min-w-0 font-medium text-zinc-900">{c.supervisor ? personName(c.supervisor) : "Account deleted"}</span>
            <span className={`badge badge-sm ring-1 ring-inset ${tone}`}>{label}{c.state === "skipped" && c.note && `: ${SKIP_WHY[c.note] ?? c.note}`}</span>
            {c.reply_by && <span className="text-xs text-zinc-500 sm:ml-auto">answer expected by <span className="tabular-nums">{when(c.reply_by)}</span></span>}
          </li>
        );
      })}
    </ol>
  );
}

export default function ThesisPage() {
  const [state, setState] = useState(null);
  const [picks, setPicks] = useState(["", "", ""]); // first, second and third choice
  const { busy, error, notice, setError, run, clear } = useAction();

  const load = useCallback(() => api("/theses/mine").then(setState).catch((err) => setError(err.message)), [setError]);
  useEffect(() => { load(); }, [load]);
  // Bumped after registering for P1, which locks the group: remounting GroupSection fetches its new state.
  const [groupKey, setGroupKey] = useState(0);

  const submit = (e) => {
    e.preventDefault();
    run("ask", async () => {
      const body = { supervisor_id: Number(picks[0]), backup_ids: picks.slice(1).filter(Boolean).map(Number) };
      const res = await api("/theses/mine", { method: "POST", body });
      setState(res);
      setPicks(["", "", ""]);
      return res.in_queue
        ? "None of your choices could take your group right now, so it waits for the coordinator to place it."
        : `Request sent. Your group is formed, with its thesis ID, when a supervisor accepts. If they decline or don't answer within ${res.reply_days} days, your next choice is asked.`;
    });
  };

  const addCo = (e) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    run("co", async () => {
      setState(await api("/theses/mine/co-supervisor", { method: "POST", body: { co_supervisor_id: Number(f.get("co_supervisor_id")) } }));
      return "Co-supervisor asked. They join your group once both they and your supervisor accept.";
    });
  };

  const cancelCo = () => run("cancel-co", async () => {
    setState(await api("/theses/mine/co-supervisor", { method: "DELETE" }));
    return "Co-supervisor request withdrawn.";
  });

  const cancel = () => run("cancel", async () => {
    setState(await api("/theses/mine", { method: "DELETE" }));
    return "Request cancelled. You can choose a supervisor again.";
  });

  const register = () => run("register", async () => {
    setState(await api("/theses/mine/register", { method: "POST" }));
    setGroupKey((k) => k + 1);
    return "Your group is registered for P1 this semester.";
  });

  const restart = () => run("restart", async () => {
    await api("/auth/me/restart-request", { method: "POST" });
    setState(await api("/theses/mine"));
    return "Restart requested. The coordinator will review it.";
  });

  const t = state?.thesis;

  return (
    <div className="space-y-8">
      <PageHeader
        title="Thesis group"
        intro="Form your group with other students, then choose a supervisor. You need both before you can upload proposals."
        help={[
          "Create a group or accept an invitation. Invite teammates from Find teammates.",
          "Once your group has at least 3 members, any member can choose up to three supervisors in order and send the request. The thesis belongs to the whole group, and it forms when a supervisor accepts.",
          "Your first choice is asked first. If they decline, don't answer in time, or are full, your next choice is asked. If none can take you, the coordinator places your group.",
          "After that any member can add a co-supervisor. They join when both they and your supervisor accept.",
          "Students can join or leave until your group registers for P1. After that, the group is fixed.",
          "Every proposal version is kept under your thesis ID.",
        ]}
      />

      <Alerts error={error} notice={notice} floating onDismiss={clear} />

      {/* Where the student stands comes first; the steps to get further follow below. */}
      {state && (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 flex flex-row flex-wrap items-center gap-x-10 gap-y-4 px-5 py-4">
          <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-teal-50 text-teal-700 ring-1 ring-teal-700/10">
            <Icon className="size-5">{ICONS.file}</Icon>
          </span>
          <div className="min-w-0">
            <p className="text-xs font-medium text-zinc-500">Current phase</p>
            <p className="mt-0.5 text-lg font-semibold text-zinc-900">{state.phase ?? (t?.status === "completed" ? "Thesis complete" : t ? "Group formation" : "No thesis yet")}</p>
          </div>
          {t?.code && (
            <div className="min-w-0">
              <p className="text-xs font-medium text-zinc-500">Thesis ID</p>
              <p className="mt-0.5 text-lg font-semibold tabular-nums text-zinc-900">{t.code}</p>
            </div>
          )}
          {t && <div className="sm:ml-auto"><ThesisBadge status={t.status} /></div>}
        </section>
      )}

      {/* An account freeze blocks everything else, so it sits right under the summary. */}
      {state?.frozen_reason && (
        <section role="alert" className="card space-y-3 bg-red-50/60 p-5 shadow-xs ring-1 ring-red-200">
          <p className="flex items-start gap-2 font-medium text-red-800">
            <Icon className="mt-0.5 size-5">{ICONS.alert}</Icon>
            {state.frozen_reason}, so your account is frozen.
          </p>
          <p className="max-w-prose pl-7 text-sm text-red-900/80">
            You can still log in and see your work, but you can't upload. Ask the coordinator to let you start again at P1.
            If approved, you start fresh at P1 next semester: your current thesis will be archived and your new group gets a new thesis ID.
          </p>
          <div className="pl-7">
            {state.restart_approved ? (
              <p className="text-sm font-medium text-red-900">Restart approved. You start fresh at P1 next semester.</p>
            ) : state.restart_pending ? (
              <p className="text-sm font-medium text-red-900">Restart requested. Waiting for the coordinator.</p>
            ) : (
              <button onClick={restart} disabled={busy === "restart"} className="btn btn-error btn-sm">
                {busy === "restart" ? "Sending…" : "Request restart at P1"}
              </button>
            )}
          </div>
        </section>
      )}

      <GroupSection key={groupKey} onChange={load} />

      {!state ? (
        <Skeleton rows={2} row="h-28 rounded-xl" className="space-y-4" />
      ) : (
        <>

          {t && (
            <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
                <h2 className="font-semibold text-zinc-900">Your group</h2>
                {(state.can_cancel || state.can_cancel_co_supervisor) && (
                  <div className="flex flex-wrap gap-2">
                    {state.can_cancel && (
                      <button onClick={cancel} disabled={busy === "cancel"} className="btn btn-sm">
                        {busy === "cancel" ? "Cancelling…" : "Cancel request"}
                      </button>
                    )}
                    {state.can_cancel_co_supervisor && (
                      <button onClick={cancelCo} disabled={busy === "cancel-co"} className="btn btn-sm">
                        {busy === "cancel-co" ? "Withdrawing…" : "Withdraw co-supervisor request"}
                      </button>
                    )}
                  </div>
                )}
              </div>
              <div className="space-y-5 p-5">
                {state.show_deferral_warning && (
                  <p className="alert alert-error alert-soft">
                    <Icon className="mt-px size-4">{ICONS.alert}</Icon>
                    <span>Your thesis was deferred. Submit P3 again this semester. Another deferral freezes your account.</span>
                  </p>
                )}
                <div>
                  <p className="text-xs font-medium text-zinc-500">Students</p>
                  <p className="mt-1 text-sm font-medium text-zinc-900">{memberNames(t)}</p>
                </div>
                {state.in_queue ? (
                  <p role="status" className="alert alert-warning alert-soft">
                    <Icon className="mt-px size-4">{ICONS.alert}</Icon>
                    <span>No supervisor could take your group, so it is waiting for the coordinator to place it. You can also cancel the request and choose again.</span>
                  </p>
                ) : (
                  <div>
                    <p className="mb-2 text-xs font-medium text-zinc-500">
                      Supervisor{t.status === "pending" && " (asked now, waiting to accept)"}
                    </p>
                    {t.supervisor && <Person user={t.supervisor} />}
                  </div>
                )}
                {state.choices.length > 0 && (
                  <div>
                    <p className="mb-2 text-xs font-medium text-zinc-500">Your choices, in order</p>
                    <Choices choices={state.choices} />
                  </div>
                )}
                {t.co_supervisor && (
                  <div>
                    <p className="mb-2 text-xs font-medium text-zinc-500">
                      Co-supervisor
                      {!t.co_supervisor_joined &&
                        ` (waiting for ${[!t.co_supervisor_accepted && "them", !t.co_supervisor_approved && "your supervisor"].filter(Boolean).join(" and ")} to accept)`}
                    </p>
                    <Person user={t.co_supervisor} />
                  </div>
                )}
              </div>
              {state.can_add_co_supervisor && (
                <form onSubmit={addCo} className="grid items-end gap-3 border-t border-base-300 bg-zinc-50/60 px-5 py-4 sm:grid-cols-[1fr_auto]">
                  <label className="fieldset">
                    Add a co-supervisor (optional)
                    <select name="co_supervisor_id" required defaultValue="" className="select w-full">
                      <option value="" disabled>Choose a faculty member</option>
                      {state.faculty_choices.map((f) => <option key={f.id} value={f.id}>{personName(f)}</option>)}
                    </select>
                  </label>
                  <button disabled={busy === "co"} className="btn">{busy === "co" ? "Sending…" : "Ask"}</button>
                </form>
              )}
            </section>
          )}

          {state.show_p1_registration && (
            <section className={`card bg-base-100 shadow-xs ring-1 flex flex-row flex-wrap items-center justify-between gap-4 p-5 ${state.can_register ? "ring-teal-600/40" : "ring-base-300"}`}>
              <div className="min-w-0 max-w-prose">
                <h2 className="font-semibold text-zinc-900">P1 registration</h2>
                <p className="mt-1 text-sm text-zinc-600">
                  {t.p1_registered
                    ? "Your group is registered for P1 this semester."
                    : state.registration_open
                      ? <>Register your group to work on P1 this semester. Open until <span className="font-medium tabular-nums">{when(state.registration_closes_at)}</span>. After that, nobody can join or leave the group.</>
                      : state.registration_upcoming
                        ? <>P1 registration opens on <span className="font-medium tabular-nums">{when(state.registration_opens_at)}</span> and closes on <span className="font-medium tabular-nums">{when(state.registration_closes_at)}</span>.</>
                        : "P1 registration is closed. Your group can register in the first week of next semester; nothing is due for you until then."}
                </p>
                {state.registration_open && state.register_block && !t.p1_registered && (
                  <p className="mt-2 text-sm font-medium text-amber-800">{state.register_block}.</p>
                )}
              </div>
              {state.can_register && (
                <button onClick={register} disabled={busy === "register"} className="btn btn-primary">
                  {busy === "register" ? "Registering…" : "Register for P1"}
                </button>
              )}
            </section>
          )}

          {(state.can_form_group || state.form_group_block) && (
            // Blocked: the card stays visible so the step is known, but quieter than the step the student can take now.
            <form onSubmit={submit} className={`card shadow-xs ring-1 ring-base-300 overflow-hidden ${state.can_form_group ? "bg-base-100" : "bg-zinc-50/70"}`}>
              <div className="border-b border-base-300 px-5 py-4">
                <h2 className={`font-semibold ${state.can_form_group ? "text-zinc-900" : "text-zinc-500"}`}>Choose a supervisor</h2>
                <p className="mt-0.5 text-sm text-zinc-500">
                  Any member can send the request for the whole group. Your group is formed once the supervisor accepts.
                </p>
              </div>
              {state.form_group_block && (
                <p role="status" className="mx-5 mt-5 flex items-start gap-2 rounded-lg bg-white px-4 py-3 text-sm font-medium text-zinc-700 ring-1 ring-zinc-200">
                  <Icon className="mt-px size-4 text-zinc-500">{ICONS.info}</Icon><span>{state.form_group_block}.</span>
                </p>
              )}
              <fieldset disabled={!state.can_form_group} className="min-w-0">
                <div className="space-y-4 p-5">
                  <div className="grid gap-4 sm:grid-cols-3">
                    {["First choice", "Second choice (optional)", "Third choice (optional)"].slice(0, state.max_choices).map((label, i) => (
                      <label key={label} className="fieldset min-w-0">
                        <span className="flex items-center gap-2">
                          <span className="grid size-5 shrink-0 place-items-center rounded-full bg-zinc-100 text-[11px] font-semibold tabular-nums text-zinc-600" aria-hidden="true">{i + 1}</span>
                          {label}
                        </span>
                        <select required={i === 0} value={picks[i]} onChange={(e) => setPicks((p) => p.map((v, j) => (j === i ? e.target.value : v)))} className="select w-full">
                          <option value="" disabled={i === 0}>{i === 0 ? "Choose a faculty member" : "No choice"}</option>
                          {state.supervisor_options
                            .filter((o) => String(o.id) === picks[i] || !picks.includes(String(o.id)))
                            .map((o) => (
                              <option key={o.id} value={o.id}>
                                {personName(o)}{o.limit !== null && ` · ${o.load} of ${o.limit} groups`}{o.full && " · full"}
                              </option>
                            ))}
                        </select>
                      </label>
                    ))}
                  </div>
                  <p className="text-xs text-zinc-500">
                    They are asked one at a time, in this order. A supervisor who is full is skipped, and one who doesn't answer within {state.reply_days} days is skipped too.
                  </p>
                  {state.can_form_group && !state.supervisor_options.length && <p className="text-sm text-zinc-500">No faculty members are available yet.</p>}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-base-300 bg-zinc-50/60 px-5 py-3">
                  <p className="text-sm text-zinc-500">
                    Not sure who to pick? <Link to="/suggestions" className="font-medium text-teal-700 hover:underline">Find supervisors by your topic</Link>.
                  </p>
                  <button disabled={busy === "ask" || !state.supervisor_options.length || !picks[0]} className="btn btn-primary">
                    {busy === "ask" ? "Sending…" : "Send request"}
                  </button>
                </div>
              </fieldset>
            </form>
          )}
        </>
      )}
    </div>
  );
}
