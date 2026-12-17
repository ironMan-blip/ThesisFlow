import { useEffect, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { QUIET_DANGER, Alerts, Avatar, EmptyState, Icon, ICONS, PageHeader, ReasonDialog, Skeleton } from "../components/ui";
import { personName, when } from "../format";
import { useAction } from "../useAction";

const TABS = { student: "students", faculty: "faculty" }; // role -> tab label

// Coordinator's list of every approved student and faculty account; any of them can be deleted at once.
export default function AccountsPage() {
  const { user } = useOutletContext();
  const [accounts, setAccounts] = useState(null);
  const [query, setQuery] = useState("");
  const [deleting, setDeleting] = useState(null); // account whose deletion reason is being written
  const shown = useRef(null); // the dialog keeps its name while it fades out after closing
  if (deleting) shown.current = deleting;
  const { busy, error, notice, setError, run, clear } = useAction(); // busy key is the account id being deleted

  const [role, setRole] = useState("student");
  const tab = TABS[role];

  // The API filters by role and ID prefix. Typing waits a moment so each keystroke isn't a request;
  // stale replies are ignored when the filter changes mid-request.
  useEffect(() => {
    let current = true;
    const wait = setTimeout(() => {
      api(`/auth/accounts?${new URLSearchParams({ role, id_prefix: query })}`)
        .then((as) => current && setAccounts(as))
        .catch((err) => current && setError(err.message));
    }, query ? 250 : 0);
    return () => {
      current = false;
      clearTimeout(wait);
    };
  }, [role, query, setError]);

  const remove = (reason) => {
    const a = deleting;
    run(a.id, async () => {
      await api(`/auth/accounts/${a.id}/deletion`, { method: "POST", body: { reason } });
      setAccounts((as) => as.filter((x) => x.id !== a.id));
      setDeleting(null);
      return `${a.full_name}'s account was deleted. They were emailed your reason.`;
    });
  };

  return (
    <div className="space-y-8">
      <PageHeader title="Accounts" intro="Every approved account. Filter by role or search by ID." help={[
        "Deleting an account needs a written reason, which is emailed to the account owner.",
        "The deletion runs at once and can't be undone.",
        "The account's thesis and proposal versions are kept as an archive.",
      ]} />

      <Alerts error={deleting ? null : error} notice={notice} floating onDismiss={clear} />

      <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 px-5 py-3">
          <div role="tablist" aria-label="Account type" className="inline-flex rounded-lg bg-zinc-100 p-1">
            {Object.entries(TABS).map(([r, t]) => (
              <button key={r} role="tab" aria-selected={role === r} onClick={() => setRole(r)}
                className={`rounded-md px-3.5 py-1.5 text-sm font-medium capitalize transition focus-visible:ring-3 focus-visible:ring-teal-600/30 focus-visible:outline-none ${
                  role === r ? "bg-white text-zinc-900 shadow-sm" : "text-zinc-600 hover:text-zinc-900"
                }`}>{t}</button>
            ))}
          </div>
          <div className="flex w-full items-center gap-3 sm:w-auto">
            {accounts?.length > 0 && (
              <span className="hidden text-xs tabular-nums text-zinc-500 sm:inline">
                {accounts.length} {accounts.length === 1 ? "account" : "accounts"}
              </span>
            )}
            <label className="input input-sm w-full sm:w-60">
              <Icon className="size-4 text-zinc-400">{ICONS.search}</Icon>
              <input type="search" inputMode="numeric" aria-label="Search by ID" placeholder="Search by ID"
                value={query} onChange={(e) => setQuery(e.target.value.trim())} className="grow" />
            </label>
          </div>
        </div>

        {!accounts ? (
          <Skeleton rows={6} row="h-9 rounded-md" className="space-y-2 p-5" />
        ) : accounts.length === 0 ? (
          <EmptyState icon={query ? ICONS.search : undefined} title={query ? "No matches" : `No ${tab} yet`}>
            {query ? `No account in ${tab} matches ID "${query}".` : `Approved ${tab} will show up here.`}
          </EmptyState>
        ) : (
          <>
            <div className="hidden grid-cols-[minmax(0,1.2fr)_6.5rem_minmax(0,1.4fr)_4.5rem] gap-4 border-b border-base-300 bg-zinc-50/60 px-5 py-2 text-xs font-medium text-zinc-500 sm:grid" aria-hidden="true">
              <span>Name</span><span>ID</span><span>Email</span><span />
            </div>
            <ul className="divide-y divide-base-300">
              {accounts.map((a) => (
                <li key={a.id} className="flex items-center gap-3 px-5 py-2.5 transition hover:bg-zinc-50/60 sm:grid sm:grid-cols-[minmax(0,1.2fr)_6.5rem_minmax(0,1.4fr)_4.5rem] sm:gap-4">
                  <div className="flex min-w-0 flex-1 items-center gap-3">
                    <Avatar user={a} className="size-8 text-xs" />
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-zinc-900">{personName(a)}</p>
                      <p className="truncate text-xs text-zinc-500 sm:hidden"><span className="tabular-nums">ID {a.id_number}</span> · {a.email}</p>
                      {a.deletion_pending && (
                        <span className="badge badge-xs badge-soft badge-warning mt-0.5 h-auto">
                          {a.deletion_state === "approved" ? `deletes on ${when(a.deletion_executes_at)}` : "asked to be deleted"}
                        </span>
                      )}
                    </div>
                  </div>
                  <span className="hidden text-sm tabular-nums text-zinc-600 sm:block">{a.id_number}</span>
                  <span className="hidden truncate text-sm text-zinc-600 sm:block" title={a.email}>{a.email}</span>
                  <button onClick={() => { setError(null); setDeleting(a); }} aria-label={`Delete ${a.full_name}`} className={`${QUIET_DANGER} justify-self-end`}>Delete</button>
                </li>
              ))}
            </ul>
            <p className="border-t border-base-300 px-5 py-3 text-xs tabular-nums text-zinc-500 sm:hidden">
              {accounts.length} {accounts.length === 1 ? "account" : "accounts"}
            </p>
          </>
        )}
      </section>

      <ReasonDialog open={!!deleting} title={`Delete ${shown.current?.full_name}'s account?`} confirm="Delete account"
        busy={busy === deleting?.id} error={error} min={user.min_reason_chars} max={user.max_reason_chars}
        onCancel={() => setDeleting(null)} onSubmit={remove}>
        <strong className="text-red-800">The account is deleted right away and can't be recovered.</strong> The owner is
        emailed your reason.
      </ReasonDialog>
    </div>
  );
}
