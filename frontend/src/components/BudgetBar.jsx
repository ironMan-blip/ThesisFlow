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
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <p className="tabular-nums text-zinc-500">
              <span className="text-2xl font-semibold tracking-tight text-zinc-900">{taka(s.committed)}</span>
              <span className="text-sm"> of {taka(s.cap)}</span>
            </p>
            <span className="text-sm font-medium tabular-nums text-zinc-700">{taka(s.remaining)} left</span>
          </div>
          <progress className={`progress h-2.5 ${BAR[s.status]}`} aria-label="Budget used" value={used} max={100} />
        </>
      )}
      {s.warning && <p role="status" className={WARN[s.status]}>{s.warning}</p>}
      <p className="text-xs tabular-nums text-zinc-500">Approved {taka(s.approved)} · Waiting for approval {taka(s.pending)}</p>
    </div>
  );
}
