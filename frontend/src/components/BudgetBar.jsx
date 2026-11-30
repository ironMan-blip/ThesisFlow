// A thesis group's budget: committed taka against the coordinator's cap. The API decides the status and the warning
// text; this only draws them.
export const taka = (n) => `${new Intl.NumberFormat("en-US").format(n)} BDT`;

const BAR = { ok: "progress-primary", near: "progress-warning", over: "progress-error" };
const WARN = { near: "alert alert-warning alert-soft", over: "alert alert-error alert-soft" };

export default function BudgetBar({ summary: s }) {
  const used = Math.min(100, s.percent_used ?? 0);
  return (
    <div className="space-y-3">
      {s.status === "no_cap" ? (
        <p className="text-sm text-zinc-600">{taka(s.committed)} committed. The coordinator has not set a budget cap.</p>
      ) : (
        <>
          <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <span className="font-medium tabular-nums text-zinc-800">{taka(s.committed)} of {taka(s.cap)}</span>
            <span className="tabular-nums text-zinc-500">{taka(s.remaining)} left</span>
          </div>
          <progress className={`progress h-2 ${BAR[s.status]}`} aria-label="Budget used" value={used} max={100} />
        </>
      )}
      {s.warning && <p role="status" className={WARN[s.status]}>{s.warning}</p>}
      <p className="text-xs tabular-nums text-zinc-500">Approved {taka(s.approved)} · Waiting for approval {taka(s.pending)}</p>
    </div>
  );
}
