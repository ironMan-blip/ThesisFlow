import { useEffect, useState } from "react";
import { api } from "../api/client";
import { taka } from "../components/BudgetBar";
import { Alerts, PageHeader, Skeleton } from "../components/ui";
import { useAction } from "../useAction";

export default function ExpenseBudgetPage() {
  const [budget, setBudget] = useState(null);
  const { busy, error, notice, setError, run } = useAction();

  useEffect(() => {
    api("/expenses/budget").then(setBudget).catch((err) => setError(err.message));
  }, [setError]);

  const save = (e) => {
    e.preventDefault();
    const cap = Number(new FormData(e.currentTarget).get("cap"));
    run("save", async () => {
      setBudget(await api("/expenses/budget", { method: "PUT", body: { cap } }));
      return `Budget cap set to ${taka(cap)} for every thesis group.`;
    });
  };

  const clear = () =>
    run("clear", async () => {
      setBudget(await api("/expenses/budget", { method: "DELETE" }));
      return "Budget cap removed. Thesis groups are no longer limited.";
    });

  return (
    <div className="space-y-8">
      <PageHeader
        title="Expense budget"
        intro="The most each thesis group can spend on its thesis. Groups are warned as they near it."
        help={[
          "One cap applies to every thesis group. Each group's waiting and approved expenses count toward it.",
          "A group is warned at 80% of the cap, and an expense that would pass it is refused.",
          "Lowering the cap never deletes expenses: groups already over it just can't add more.",
          "You set the cap only. Each group's supervisor approves its individual expenses.",
        ]}
      />

      <Alerts error={error} notice={notice} />

      {!budget ? (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300"><Skeleton rows={1} row="h-24 rounded-lg" /></section>
      ) : (
        <form onSubmit={save} className="card max-w-xl overflow-hidden bg-base-100 shadow-xs ring-1 ring-base-300">
          <div className="border-b border-base-300 px-5 py-4">
            <h2 className="font-semibold text-zinc-900">Budget cap per group</h2>
            <p className="mt-0.5 text-sm tabular-nums text-zinc-500">
              {budget.cap === null ? "No cap is set, so groups are not limited." : `Current cap: ${taka(budget.cap)} per group.`}
            </p>
          </div>
          <div className="p-5">
            <label className="fieldset py-0">
              Cap (BDT, whole taka)
              <input key={budget.cap ?? "none"} name="cap" type="number" required min={1} max={budget.max_cap} step={1}
                defaultValue={budget.cap ?? ""} className="input w-full tabular-nums" />
            </label>
          </div>
          <div className="flex flex-wrap justify-end gap-2 border-t border-base-300 bg-zinc-50/60 px-5 py-3">
            {budget.cap !== null && (
              <button type="button" onClick={clear} disabled={busy === "clear"} className="btn btn-ghost">Remove the cap</button>
            )}
            <button disabled={busy === "save"} className="btn btn-primary">{busy === "save" ? "Saving…" : "Save cap"}</button>
          </div>
        </form>
      )}
    </div>
  );
}
