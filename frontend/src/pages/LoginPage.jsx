import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, login } from "../api/client";
import { Alerts, Icon, ICONS, Logo } from "../components/ui";
import { useAction } from "../useAction";

export default function LoginPage() {
  const navigate = useNavigate();
  const [mode, setMode] = useState("login"); // or "register", "verify" (the sign-up's emailed code), or "reset" (forgot password)
  const [email, setEmail] = useState("");
  const [idNumber, setIdNumber] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [options, setOptions] = useState(null); // form rules from the API: ID and code digits, roles, email domains, password
  const [role, setRole] = useState(null);
  const [initials, setInitials] = useState("");
  const [code, setCode] = useState("");
  const { busy, error, notice, setError, setNotice, run } = useAction();
  const [showPassword, setShowPassword] = useState(false);

  const registering = mode === "register";
  const verifying = mode === "verify";
  const resetting = mode === "reset";
  const newPassword = registering || resetting; // shows the password rules from signup-options
  const roleRule = options?.roles.find((r) => r.role === role);

  useEffect(() => {
    api("/auth/signup-options")
      .then((o) => {
        setOptions(o);
        setRole(o.roles[0].role);
      })
      .catch((err) => setError(err.message));
  }, [setError]);
  const idHint = options ? `${options.id_digits}-digit ` : "";

  useEffect(() => {
    document.title = `${registering ? "Register" : verifying ? "Verify your email" : resetting ? "Reset password" : "Log in"} · ThesisFlow`;
  }, [registering, verifying, resetting]);

  const switchMode = (next = mode === "login" ? "register" : "login") => {
    setMode(next);
    setError(null);
    setNotice(null);
  };

  const submit = (e) => {
    e.preventDefault();
    run("submit", async () => {
      // Every sign-up verifies its email first; the right code approves the account and logs in.
      if (registering) {
        await api("/auth/register", { method: "POST", body: { email, id_number: idNumber, password, full_name: fullName, role, initials } });
        setMode("verify");
        return `We emailed a ${options.code_digits}-digit code to ${email}. Enter it within ${options.verify_minutes} minutes to activate your account.`;
      }
      if (resetting) {
        await api("/auth/password-reset/confirm", { method: "POST", body: { id_number: idNumber, code, new_password: password } });
        setCode("");
        setPassword("");
        setMode("login");
        return "Password changed. Log in with your new password.";
      }
      if (verifying) {
        await api("/auth/verify-email", { method: "POST", body: { id_number: idNumber, password, code } });
        setCode("");
      }
      try {
        await login(idNumber, password);
      } catch (err) {
        if (err.reason !== "verify_email") throw err;
        setMode("verify"); // signed up, but the email isn't verified yet
        return err.message;
      }
      navigate("/");
    });
  };

  const resend = () => run("resend", async () => {
    await api("/auth/verify-email/resend", { method: "POST", body: { id_number: idNumber, password } });
    return "We emailed you a new code. Only the newest code works.";
  });

  const sendResetCode = () => run("resend", async () => {
    await api("/auth/password-reset", { method: "POST", body: { id_number: idNumber } });
    return `If this ID number has an account, we emailed a ${options.code_digits}-digit code to its address. Only the newest code works.`;
  });

  const loading = busy === "submit";

  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <aside className="relative hidden overflow-hidden bg-gradient-to-br from-teal-800 via-teal-900 to-teal-950 p-12 text-teal-50 lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_right,rgb(255_255_255/0.06)_1px,transparent_1px),linear-gradient(to_bottom,rgb(255_255_255/0.06)_1px,transparent_1px)] bg-[size:44px_44px] [mask-image:radial-gradient(ellipse_at_top_right,black,transparent_70%)]" aria-hidden="true" />
        <div className="pointer-events-none absolute -right-32 -top-32 size-[28rem] rounded-full bg-teal-700/40 blur-3xl" aria-hidden="true" />
        <div className="pointer-events-none absolute -bottom-40 -left-24 size-[24rem] rounded-full bg-teal-950/60 blur-3xl" aria-hidden="true" />
        <div className="relative"><Logo light /></div>
        <div className="relative max-w-md">
          <h2 className="text-3xl font-semibold leading-tight tracking-tight text-balance text-white xl:text-4xl">Your thesis, from proposal to final phase.</h2>
          <p className="mt-4 text-[15px] leading-relaxed text-teal-100/80">One place for groups, supervisors and the coordinator to move a thesis through P1, P2 and P3.</p>
          <ul className="mt-10 space-y-3 text-sm text-teal-50">
            {[
              "Upload proposal versions and keep every past draft.",
              "See P1, P2 and P3 deadlines with live countdowns.",
              "Coordinators manage accounts and deadlines in one place.",
            ].map((t) => (
              <li key={t} className="flex items-center gap-3 rounded-xl bg-white/5 px-4 py-3 ring-1 ring-white/10 backdrop-blur-sm">
                <Icon className="size-5 text-teal-300">{ICONS.check}</Icon>{t}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-teal-200/70">Thesis supervision and submission portal</p>
      </aside>

      <div className="flex flex-col items-center justify-center bg-[radial-gradient(ellipse_at_top,var(--color-teal-50),transparent_60%)] p-4 py-10 lg:bg-white lg:bg-none">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex justify-center lg:hidden"><Logo /></div>
        <form onSubmit={submit} className="card bg-base-100 shadow-xs ring-1 ring-base-300 space-y-5 p-7 lg:p-0 lg:shadow-none lg:ring-0">
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-zinc-900 lg:text-[1.75rem] lg:leading-9">{registering ? "Create an account" : verifying ? "Verify your email" : resetting ? "Reset your password" : "Welcome back"}</h1>
            <p className="mt-1.5 text-sm text-zinc-500">
              {registering ? `Register with your ${idHint}university ID.`
                : verifying ? "Enter the code from your email, with the ID number and password you registered with."
                : resetting ? "Enter your ID number and we email a code to your account's address. Then choose a new password."
                : `Log in with your ${idHint}university ID.`}
            </p>
          </div>
          {registering && roleRule && (
            <>
              <fieldset>
                <legend className="text-xs">I am a</legend>
                <div className="join mt-1.5 grid grid-cols-2">
                  {options.roles.map(({ role: r }) => (
                    <input key={r} type="radio" name="role" value={r} aria-label={r} checked={role === r} onChange={() => setRole(r)}
                      className="join-item btn capitalize checked:btn-primary" />
                  ))}
                </div>
                <p className="mt-2 text-xs text-zinc-500">
                  We email you a code to verify your address. Enter it and your account is ready.
                </p>
              </fieldset>
              <label className="fieldset">
                Full name
                <input required autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} className="input w-full" />
              </label>
              {roleRule.needs_initials && (
                <label className="fieldset">
                  Initials
                  <input required maxLength={options.max_initials} placeholder="ABC" value={initials}
                    onChange={(e) => setInitials(e.target.value)} className="input w-full uppercase" />
                </label>
              )}
              <label className="fieldset">
                Email
                <input type="email" required autoComplete="email" placeholder={`you@${roleRule.email_domain}`} value={email}
                  onChange={(e) => setEmail(e.target.value)} aria-describedby={roleRule.test_email_domain ? "email-hint" : undefined}
                  className="input w-full" />
                {roleRule.test_email_domain && (
                  <span id="email-hint" className="text-xs text-zinc-500">
                    Testing: fake @{roleRule.test_email_domain} addresses work too. Their mail goes to the fake inbox.
                  </span>
                )}
              </label>
            </>
          )}
          {(verifying || resetting) && (
            <label className="fieldset">
              Verification code
              <input required inputMode="numeric" maxLength={options?.code_digits} title="The digits from the email"
                autoComplete="one-time-code" placeholder="123456" value={code} onChange={(e) => setCode(e.target.value.trim())}
                className="input w-full tracking-widest" />
            </label>
          )}
          <label className="fieldset">
            ID number
            <input required inputMode="numeric" maxLength={options?.id_digits} autoComplete="username"
              placeholder="12345678" value={idNumber} onChange={(e) => setIdNumber(e.target.value)} className="input w-full" />
          </label>
          {resetting && (
            <button type="button" onClick={sendResetCode} disabled={busy === "resend" || !idNumber} className="btn w-full">
              {busy === "resend" ? "Sending…" : "Email me a code"}
            </button>
          )}
          <div>
            <div className="flex items-center justify-between">
              <label htmlFor="password" className="text-xs">{resetting ? "New password" : "Password"}</label>
              <button type="button" onClick={() => setShowPassword((s) => !s)} aria-controls="password"
                className="rounded text-xs font-medium text-teal-700 hover:underline focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none">
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            <input id="password" type={showPassword ? "text" : "password"} required
              minLength={newPassword ? options?.min_password : undefined} maxLength={newPassword ? options?.max_password : undefined}
              autoComplete={newPassword ? "new-password" : "current-password"} value={password}
              onChange={(e) => setPassword(e.target.value)} aria-describedby={newPassword ? "password-hint" : undefined} className="input mt-1.5 w-full" />
            {newPassword && <p id="password-hint" className="mt-1 text-xs text-zinc-500">{options?.password_hint}</p>}
          </div>
          <Alerts error={error} notice={notice} />
          <button disabled={loading || (registering && !roleRule)} className="btn btn-primary w-full py-2.5">
            {loading ? "Please wait…" : registering ? "Register" : verifying ? "Verify email" : resetting ? "Set new password" : "Log in"}
          </button>
          {mode === "login" && (
            <button type="button" onClick={() => switchMode("reset")} className="block w-full text-center text-sm font-medium text-teal-700 hover:underline">
              Forgot password?
            </button>
          )}
          {verifying && (
            <button type="button" onClick={resend} disabled={busy === "resend" || !idNumber || !password} className="btn btn-ghost w-full">
              {busy === "resend" ? "Sending…" : "Send a new code"}
            </button>
          )}
          <p className="border-t border-zinc-200 pt-5 text-center text-sm text-zinc-500">
            {mode === "login" ? "New here?" : "Already have an account?"}{" "}
            <button type="button" onClick={() => switchMode()} className="font-medium text-teal-700 hover:underline">
              {mode === "login" ? "Register" : "Log in"}
            </button>
          </p>
        </form>
      </div>
      </div>
    </div>
  );
}
