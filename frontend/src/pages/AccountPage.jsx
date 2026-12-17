import { useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { Alerts, Avatar, PageHeader, ReasonDialog } from "../components/ui";
import { when } from "../format";
import { useAction } from "../useAction";

export default function AccountPage() {
  const { user } = useOutletContext();
  const [me, setMe] = useState(user); // refreshed after asking, so the scheduled date shows at once
  const [asking, setAsking] = useState(false);
  const { busy, error, setError, run } = useAction();
  const pw = useAction(); // own messages, so they show beside the password form, not in the delete dialog
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [rules, setRules] = useState(null); // password rules from the API, as sign-up shows them
  const [deletePassword, setDeletePassword] = useState("");

  useEffect(() => {
    api("/auth/signup-options").then(setRules).catch(() => {});
  }, []);

  const changePassword = (e) => {
    e.preventDefault();
    pw.run("password", async () => {
      await api("/auth/password", { method: "PUT", body: { current_password: current, new_password: next } });
      setCurrent("");
      setNext("");
      return "Password changed. You're logged out everywhere else.";
    });
  };

  const requestDeletion = (reason) =>
    run("delete", async () => {
      setMe(await api("/auth/me/deletion-request", { method: "POST", body: { reason, current_password: deletePassword } }));
      setAsking(false);
      setDeletePassword("");
    });

  return (
    <div className="space-y-8">
      <PageHeader title="Account" intro="Your details as the university has them. Contact the coordinator if something is wrong." />

      <div className="max-w-3xl space-y-6">
      <section className="card bg-base-100 shadow-xs ring-1 ring-base-300" aria-labelledby="profile-heading">
        <div className="flex items-center gap-4 border-b border-base-300 px-5 py-5">
          <Avatar user={user} className="size-12 text-base" />
          <div className="min-w-0">
            <h2 id="profile-heading" className="truncate text-lg font-semibold text-zinc-900">{user.full_name}</h2>
            <span className="badge badge-sm badge-soft mt-0.5 capitalize">{user.role}</span>
          </div>
        </div>
        <dl className="grid gap-x-6 gap-y-4 p-5 sm:grid-cols-3">
          {[
            ["ID number", user.id_number],
            ["Email", user.email],
            user.initials && ["Initials", user.initials],
          ].filter(Boolean).map(([k, v]) => (
            <div key={k} className="min-w-0">
              <dt className="text-xs font-medium text-zinc-500">{k}</dt>
              <dd className="mt-1 wrap-anywhere text-sm text-zinc-900 tabular-nums">{v}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="card bg-base-100 shadow-xs ring-1 ring-base-300" aria-labelledby="password-heading">
        <div className="border-b border-base-300 px-5 py-4">
          <h2 id="password-heading" className="font-semibold text-zinc-900">Change password</h2>
        </div>
        <form onSubmit={changePassword}>
          <div className="grid gap-4 p-5 sm:grid-cols-2">
            <label className="fieldset">
              Current password
              <input type="password" required autoComplete="current-password" value={current}
                onChange={(e) => setCurrent(e.target.value)} className="input w-full" />
            </label>
            <label className="fieldset">
              New password
              <input type="password" required autoComplete="new-password" minLength={rules?.min_password} maxLength={rules?.max_password}
                value={next} onChange={(e) => setNext(e.target.value)} aria-describedby="new-password-hint" className="input w-full" />
              <span id="new-password-hint" className="text-xs text-zinc-500">{rules?.password_hint}</span>
            </label>
            {(pw.error || pw.notice) && <div className="sm:col-span-2"><Alerts error={pw.error} notice={pw.notice} /></div>}
          </div>
          <div className="flex justify-end gap-2 rounded-b-box border-t border-base-300 bg-zinc-50/60 px-5 py-3">
            <button disabled={pw.busy === "password"} className="btn btn-primary">
              {pw.busy === "password" ? "Saving…" : "Change password"}
            </button>
          </div>
        </form>
      </section>

      <section className="card bg-base-100 shadow-xs ring-1 ring-red-200" aria-labelledby="delete-heading">
        <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0 max-w-xl">
            <h2 id="delete-heading" className="font-semibold text-red-800">Delete account</h2>
            <p className="mt-1 text-sm text-zinc-600">
              Tell us why. The coordinator decides; if they approve, your account is deleted for good {user.deletion_days} days
              later. You can't take the request back: only the coordinator can reject or cancel it. Your thesis and proposal versions stay archived.
            </p>
          </div>
          {!me.deletion_state && (
            <button onClick={() => { setError(null); setDeletePassword(""); setAsking(true); }} className="btn shrink-0 self-start text-red-700 hover:bg-red-50 hover:text-red-800">
              Request account deletion
            </button>
          )}
        </div>

        {me.deletion_state && (
          <div role="status" className="mx-5 mb-5 space-y-1 rounded-lg bg-amber-50 px-3.5 py-3 text-sm text-amber-900 ring-1 ring-amber-600/20 ring-inset">
            <p className="font-medium">
              {me.deletion_state === "requested"
                ? "Deletion requested. Waiting for the coordinator to decide."
                : `Approved: your account will be deleted on ${when(me.deletion_executes_at)}.`}
            </p>
            <p>Only the coordinator can {me.deletion_state === "requested" ? "reject it" : "cancel it before then"}.</p>
            <p className="whitespace-pre-line wrap-anywhere text-amber-800">Reason: {me.deletion_reason}</p>
          </div>
        )}
      </section>
      </div>

      <ReasonDialog open={asking} title="Delete your account?" confirm="Request deletion" busy={busy === "delete"} error={error}
        min={user.min_reason_chars} max={user.max_reason_chars} onCancel={() => setAsking(false)} onSubmit={requestDeletion}>
        <strong className="text-red-800">This can't be undone once it runs.</strong> If the coordinator approves, your account is
        deleted {user.deletion_days} days after that, unless they cancel it. You can keep using it until then.
        <label className="fieldset mt-4 text-base-content">
          Your password
          <input type="password" required autoComplete="current-password" value={deletePassword}
            onChange={(e) => setDeletePassword(e.target.value)} className="input w-full" />
        </label>
      </ReasonDialog>
    </div>
  );
}
