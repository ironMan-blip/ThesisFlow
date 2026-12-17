import { useCallback, useEffect, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api, download } from "../api/client";
import BudgetBar, { taka } from "../components/BudgetBar";
import { QUIET_DANGER, Alerts, ConfirmDialog, DecideButtons, EmptyState, GroupName, Icon, ICONS, PageHeader, Skeleton } from "../components/ui";
import { personName, toDhakaInput, when } from "../format";
import { TOOLS } from "../tools";
import { useAction } from "../useAction";

const todayDhaka = () => toDhakaInput(new Date().toISOString()).slice(0, 10);
// "2026-11-28" is a Dhaka date; show it as one whatever the browser's zone.
const day = (d) => new Date(`${d}T00:00:00+06:00`).toLocaleDateString(undefined, { dateStyle: "medium", timeZone: "Asia/Dhaka" });
const STATUS = {
  pending: ["Waiting", "badge-soft badge-warning"],
  approved: ["Approved", "badge-soft badge-primary"],
  rejected: ["Rejected", "badge-soft badge-error"],
};

function ExpenseRow({ x, busy, onEdit, onRemove, onReceipt, onApprove, onReject }) {
  const [label, tone] = STATUS[x.status];
  return (
    <li className="px-5 py-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0 space-y-1.5">
          <p className="flex flex-wrap items-center gap-2">
            <span className="break-words font-medium text-zinc-900">{x.description}</span>
            <span className={`badge badge-sm ${tone}`}>{label}</span>
          </p>
          <p className="text-sm text-zinc-500">
            {x.category_label} · {day(x.spent_on)} · {x.submitted_by ? personName(x.submitted_by) : "Former member"}
            {x.decided_by && ` · ${label.toLowerCase()} by ${personName(x.decided_by)} ${when(x.decided_at)}`}
          </p>
          {x.decision_note && <p className="break-words text-sm text-zinc-700">Reason: {x.decision_note}</p>}
          {x.has_receipt && (
            <button onClick={() => onReceipt(x)} disabled={busy === `receipt-${x.id}`}
              className="inline-flex max-w-full items-center gap-1.5 rounded text-left text-sm font-medium text-teal-700 hover:underline focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none">
              <Icon className="size-4">{ICONS.file}</Icon><span className="wrap-anywhere">Receipt: {x.receipt_name}</span>
            </button>
          )}
        </div>
        <span className="shrink-0 font-semibold tabular-nums text-zinc-900">{taka(x.amount)}</span>
      </div>
      {(x.can_edit || x.can_delete || x.can_decide) && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {x.can_edit && <button onClick={() => onEdit(x)} className="btn btn-ghost btn-sm">Edit</button>}
          {x.can_delete && <button onClick={() => onRemove(x)} disabled={busy === `del-${x.id}`} className={QUIET_DANGER}>Delete</button>}
          {x.can_decide && <div className="ml-auto"><DecideButtons busy={busy === `d-${x.id}`} onReject={() => onReject(x)} onApprove={() => onApprove(x)} /></div>}
        </div>
      )}
    </li>
  );
}

// Add an expense, or edit one (`expense` set). The page remounts it with a new key after each save.
function ExpenseForm({ data, expense, saving, onSubmit, onCancel, onError }) {
  const submit = (e) => {
    e.preventDefault();
    const body = new FormData(e.currentTarget);
    const file = body.get("receipt");
    if (!file || !file.size) body.delete("receipt"); // no file chosen: on an edit the current receipt stays
    else if (file.size > data.max_receipt_mb * 1024 * 1024) return onError(`The receipt must be ${data.max_receipt_mb} MB or smaller`);
    onSubmit(body);
  };
  return (
    <form onSubmit={submit} className="card overflow-hidden bg-base-100 shadow-xs ring-1 ring-base-300 lg:col-span-2">
      <div className="border-b border-base-300 px-5 py-4">
        <h2 className="font-semibold text-zinc-900">{expense ? "Edit expense" : "Add an expense"}</h2>
      </div>
      <div className="space-y-4 p-5">
      <label className="fieldset">
        Category
        <select name="category" defaultValue={expense?.category ?? data.categories[0].value} className="select w-full">
          {data.categories.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </select>
      </label>
      <label className="fieldset">
        What was it for?
        <input name="description" required maxLength={200} defaultValue={expense?.description} placeholder="e.g. 20 hours of GPU time" className="input w-full" />
      </label>
      <div className="grid grid-cols-2 gap-3">
        <label className="fieldset">
          Amount (BDT)
          <input name="amount" type="number" required min={1} max={data.max_amount} step={1} defaultValue={expense?.amount} className="input w-full" />
        </label>
        <label className="fieldset">
          Date
          <input name="spent_on" type="date" required max={todayDhaka()} defaultValue={expense?.spent_on ?? todayDhaka()} className="input w-full" />
        </label>
      </div>
      <label className="fieldset">
        Receipt (optional)
        <input name="receipt" type="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" className="file-input w-full" />
        <span className="mt-1 block text-xs font-normal text-zinc-500">
          PDF, PNG or JPG, up to {data.max_receipt_mb} MB.{expense?.has_receipt && ` Leave it empty to keep ${expense.receipt_name}.`}
        </span>
      </label>
      </div>
      <div className="flex justify-end gap-2 border-t border-base-300 bg-zinc-50/60 px-5 py-3">
        {expense && <button type="button" onClick={onCancel} className="btn">Cancel</button>}
        <button disabled={saving} className="btn btn-primary">{saving ? "Saving…" : expense ? "Save changes" : "Add expense"}</button>
      </div>
    </form>
  );
}

// Asks why an expense is rejected. Not ConfirmDialog: that wraps its content in a paragraph, and a rejection needs a reason.
function RejectDialog({ expense, busy, onCancel, onSubmit }) {
  const ref = useRef(null);
  const [note, setNote] = useState("");
  useEffect(() => {
    if (expense) {
      setNote("");
      ref.current.showModal();
    } else ref.current.close();
  }, [expense]);
  return (
    <dialog ref={ref} onClose={onCancel} aria-labelledby="reject-title" className="modal"><div className="modal-box max-w-md">
      <form onSubmit={(e) => { e.preventDefault(); onSubmit(note.trim()); }} className="space-y-4">
        <h2 id="reject-title" className="font-semibold">Reject this expense?</h2>
        {expense && <p className="text-sm text-zinc-600">{expense.description} ({taka(expense.amount)}). The group sees your reason and cannot change a rejected expense.</p>}
        <label className="fieldset">
          Reason
          <textarea required maxLength={300} rows={4} value={note} onChange={(e) => setNote(e.target.value)} className="textarea w-full resize-y" />
        </label>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onCancel} className="btn">Cancel</button>
          <button disabled={busy || !note.trim()} className="btn btn-error">{busy ? "Saving…" : "Reject"}</button>
        </div>
      </form>
      </div>
    </dialog>
  );
}

export default function ExpensesPage() {
  const { user, refreshInbox } = useOutletContext();
  const isStudent = user.role === "student";
  const [theses, setTheses] = useState(null); // faculty pick a thesis; students only have their own
  const [thesisId, setThesisId] = useState(null);
  const [data, setData] = useState(null);
  const [editing, setEditing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const [rejecting, setRejecting] = useState(null);
  const [formKey, setFormKey] = useState(0);
  const { busy, error, notice, setError, run } = useAction();

  const fetchList = useCallback((id) => api(isStudent ? "/expenses/mine" : `/expenses/thesis/${id}`), [isStudent]);

  useEffect(() => {
    if (isStudent) return;
    api("/theses")
      .then((all) => {
        const rows = all.filter((t) => t.status !== "pending");
        setTheses(rows);
        setThesisId((rows.find((t) => t.status === "active") ?? rows[0])?.id ?? null);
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

  const save = (body) => {
    const wasEditing = !!editing;
    run("save", async () => {
      setData(await api(wasEditing ? `/expenses/mine/${editing.id}` : "/expenses/mine", { method: wasEditing ? "PUT" : "POST", body }));
      setEditing(null);
      setFormKey((k) => k + 1);
      return wasEditing ? "Expense updated." : "Expense added. Your supervisor will review it.";
    });
  };

  const confirmRemove = () => {
    const x = removing;
    setRemoving(null);
    run(`del-${x.id}`, async () => {
      setData(await api(`/expenses/mine/${x.id}`, { method: "DELETE" }));
      if (editing?.id === x.id) setEditing(null);
      return "Expense deleted.";
    });
  };

  const decide = (x, action, body, message) =>
    run(`d-${x.id}`, async () => {
      await api(`/expenses/${x.id}/${action}`, { method: "POST", body });
      await reload();
      refreshInbox();
      return message;
    });

  const reject = (note) => {
    const x = rejecting;
    setRejecting(null);
    decide(x, "reject", { note }, "Expense rejected.");
  };

  const openReceipt = (x) =>
    run(`receipt-${x.id}`, async () => {
      await download(`/expenses/${x.id}/receipt`, x.receipt_name);
      return null;
    });

  const exportCsv = () =>
    run("export", async () => {
      const name = `expenses-${data.thesis.code ?? data.thesis.id}.csv`;
      await download(isStudent ? "/expenses/mine/export" : `/expenses/thesis/${thesisId}/export`, name);
      return null;
    });

  const noTheses = !isStudent && theses && !theses.length;
  const canAdd = !!data?.can_add;
  const help = isStudent
    ? [
        "Log each thesis cost: GPU or cloud time, datasets, hardware or printing, with an optional receipt (PDF, PNG or JPG).",
        "Your supervisor approves or rejects each expense and gives a reason when rejecting. You can edit or delete an expense until it is decided.",
        "Waiting and approved expenses count toward the coordinator's budget cap. You are warned as you near it, and an expense that would pass it is refused.",
        "Expenses open once your group is registered for P1.",
      ]
    : [
        "Approve or reject each expense of the groups you supervise. A rejection needs a reason, and a decision is final.",
        "A co-supervisor who has joined the group can read its expenses but not decide them.",
        "The log is read-only once a thesis is completed or archived.",
      ];

  return (
    <div className="space-y-8">
      <PageHeader
        title="Expenses"
        intro={isStudent
          ? "Your group's thesis costs, the budget cap and what your supervisor has approved."
          : "Review the costs of your thesis groups and keep an eye on their budget."}
        help={help}
      />

      {!isStudent && theses?.length > 0 && (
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
          {theses.find((t) => t.id === thesisId) && (
            <p className="pb-2.5 text-sm text-zinc-500">Group <GroupName thesis={theses.find((t) => t.id === thesisId)} /></p>
          )}
        </div>
      )}

      <Alerts error={error} notice={notice} />
      {data?.thesis && data.block && (
        <p className="alert alert-soft"><Icon className="mt-px size-4">{ICONS.info}</Icon><span>{data.block}.</span></p>
      )}

      {noTheses ? (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300"><EmptyState icon={TOOLS.expenses.icon} title="No theses yet">Thesis groups appear here once they are registered for P1.</EmptyState></section>
      ) : data && !data.thesis ? (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300"><EmptyState icon={TOOLS.expenses.icon} title="No expenses yet">{data.block}.</EmptyState></section>
      ) : (
        <>
          {data?.budget && (
            <section className="card bg-base-100 shadow-xs ring-1 ring-base-300">
              <div className="border-b border-base-300 px-5 py-4">
                <h2 className="font-semibold text-zinc-900">Budget</h2>
              </div>
              <div className="space-y-4 p-5">
                <BudgetBar summary={data.budget} />
                {data.budget.by_category.length > 0 && (
                  <ul className="flex flex-wrap gap-2 border-t border-base-300 pt-4" aria-label="Spent by category">
                    {data.budget.by_category.map((c) => (
                      <li key={c.category} className="badge badge-sm badge-soft tabular-nums">{c.label}: {taka(c.approved + c.pending)}</li>
                    ))}
                  </ul>
                )}
              </div>
            </section>
          )}

          <div className="grid items-start gap-6 lg:grid-cols-5">
            {canAdd && (
              <ExpenseForm key={`${editing?.id ?? "new"}-${formKey}`} data={data} expense={editing} saving={busy === "save"}
                onSubmit={save} onCancel={() => setEditing(null)} onError={setError} />
            )}
            <section className={`card bg-base-100 shadow-xs ring-1 ring-base-300 ${canAdd ? "lg:col-span-3" : "lg:col-span-5"}`}>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-4">
                <div className="flex items-center gap-2">
                  <h2 className="font-semibold text-zinc-900">Expenses</h2>
                  {data?.expenses.length > 0 && <span className="badge badge-sm badge-soft tabular-nums">{data.expenses.length} total</span>}
                </div>
                <div className="flex items-center gap-3">
                  {data?.expenses.length > 0 && (
                    <button onClick={exportCsv} disabled={busy === "export"} className="btn btn-sm">Export cost summary</button>
                  )}
                </div>
              </div>
              {!data ? (
                <Skeleton row="h-20 rounded-lg" />
              ) : !data.expenses.length ? (
                <EmptyState icon={TOOLS.expenses.icon} title="No expenses logged yet">
                  {isStudent ? "Costs your group logs will appear here, newest first." : "Expenses the group logs will appear here, newest first."}
                </EmptyState>
              ) : (
                <ul className="divide-y divide-base-300">
                  {data.expenses.map((x) => (
                    <ExpenseRow key={x.id} x={x} busy={busy} onEdit={setEditing} onRemove={setRemoving} onReceipt={openReceipt}
                      onApprove={(e) => decide(e, "approve", undefined, "Expense approved.")} onReject={setRejecting} />
                  ))}
                </ul>
              )}
            </section>
          </div>
        </>
      )}

      <ConfirmDialog open={!!removing} title="Delete this expense?" confirm="Yes, delete" danger
        onCancel={() => setRemoving(null)} onConfirm={confirmRemove}>
        {removing && `${removing.description} (${taka(removing.amount)}) and its receipt will be deleted. This cannot be undone.`}
      </ConfirmDialog>
      <RejectDialog expense={rejecting} busy={busy?.startsWith?.("d-")} onCancel={() => setRejecting(null)} onSubmit={reject} />
    </div>
  );
}
