// A thesis group's budget: committed taka against the coordinator's cap. The API decides the status and the warning
// text; this only draws them.
export const taka = (n) => `${new Intl.NumberFormat("en-US").format(n)} BDT`;

const BAR = { ok: "bg-teal-600", near: "bg-amber-500", over: "bg-red-600" };
const WARN = { near: "alert border-amber-200 bg-amber-50 text-amber-900", over: "alert-error" };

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
          <div className="h-2 overflow-hidden rounded-full bg-zinc-100" role="progressbar" aria-label="Budget used" aria-valuemin={0} aria-valuemax={100} aria-valuenow={used}>
            <div className={`h-full transition-all ${BAR[s.status]}`} style={{ width: `${used}%` }} />
          </div>
        </>
      )}
      {s.warning && <p role="status" className={WARN[s.status]}>{s.warning}</p>}
      <p className="text-xs tabular-nums text-zinc-500">Approved {taka(s.approved)} · Waiting for approval {taka(s.pending)}</p>
    </div>
  );
}
