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

      <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 max-w-2xl" aria-labelledby="profile-heading">
        <div className="flex items-center gap-4 border-b border-zinc-200 p-6">
          <Avatar user={user} className="size-14 text-lg" />
          <div>
            <h2 id="profile-heading" className="text-lg font-semibold">{user.full_name}</h2>
            <p className="text-sm capitalize text-zinc-500">{user.role}</p>
          </div>
        </div>
        <dl className="grid gap-x-6 gap-y-4 p-6 text-sm sm:grid-cols-2">
          {[
            ["ID number", user.id_number],
            ["Email", user.email],
            user.initials && ["Initials", user.initials],
          ].filter(Boolean).map(([k, v]) => (
            <div key={k}><dt className="text-zinc-500">{k}</dt><dd className="mt-0.5 break-words font-medium tabular-nums">{v}</dd></div>
          ))}
        </dl>
      </section>

      <section className="card bg-base-100 shadow-xs ring-1 ring-base-300 max-w-2xl p-6" aria-labelledby="password-heading">
        <h2 id="password-heading" className="font-semibold">Change password</h2>
        <form onSubmit={changePassword} className="mt-3 grid gap-4 sm:grid-cols-2">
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
          <div className="space-y-3 sm:col-span-2">
            <Alerts error={pw.error} notice={pw.notice} />
            <button disabled={pw.busy === "password"} className="btn btn-primary">
              {pw.busy === "password" ? "Saving…" : "Change password"}
            </button>
          </div>
        </form>
      </section>

      <section className="card bg-base-100 shadow-xs ring-1 ring-red-200 max-w-2xl space-y-3 p-6" aria-labelledby="delete-heading">
        <h2 id="delete-heading" className="font-semibold text-red-800">Delete account</h2>
        <p className="text-sm text-zinc-600">
          Tell us why. The coordinator decides; if they approve, your account is deleted for good {user.deletion_days} days
          later. You can't take the request back: only the coordinator can reject or cancel it. Your thesis and proposal versions stay archived.
        </p>

        {me.deletion_state ? (
          <div role="status" className="space-y-1 rounded-lg bg-amber-50 px-3 py-2.5 text-sm text-amber-900 ring-1 ring-amber-600/20 ring-inset">
            <p className="font-medium">
              {me.deletion_state === "requested"
                ? "Deletion requested. Waiting for the coordinator to decide."
                : `Approved: your account will be deleted on ${when(me.deletion_executes_at)}.`}
            </p>
            <p>Only the coordinator can {me.deletion_state === "requested" ? "reject it" : "cancel it before then"}.</p>
            <p className="whitespace-pre-line text-amber-800">Reason: {me.deletion_reason}</p>
          </div>
        ) : (
          <button onClick={() => { setError(null); setDeletePassword(""); setAsking(true); }} className="btn self-start text-red-700 hover:bg-red-50 hover:text-red-800">
            Request account deletion
          </button>
        )}
      </section>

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
