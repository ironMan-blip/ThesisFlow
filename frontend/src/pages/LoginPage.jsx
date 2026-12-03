import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, login } from "../api/client";
import { Alerts, Icon, ICONS, Logo } from "../components/ui";
import { useAction } from "../useAction";

export default function LoginPage() {
  const navigate = useNavigate();
  const [mode, setMode] = useState("login"); // or "register", or "verify" (the sign-up's emailed code)
  const [email, setEmail] = useState("");
  const [idNumber, setIdNumber] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [options, setOptions] = useState(null); // sign-up rules from the API: roles, email domains, password hint
  const [role, setRole] = useState(null);
  const [initials, setInitials] = useState("");
  const [code, setCode] = useState("");
  const { busy, error, notice, setError, setNotice, run } = useAction();
  const [showPassword, setShowPassword] = useState(false);

  const registering = mode === "register";
  const verifying = mode === "verify";
  const roleRule = options?.roles.find((r) => r.role === role);

  useEffect(() => {
    if (!registering || options) return;
    api("/auth/signup-options")
      .then((o) => {
        setOptions(o);
        setRole(o.roles[0].role);
      })
      .catch((err) => setError(err.message));
  }, [registering, options, setError]);

  useEffect(() => {
    document.title = `${registering ? "Register" : verifying ? "Verify your email" : "Log in"} · ThesisFlow`;
  }, [registering, verifying]);

  const switchMode = () => {
    setMode(mode === "login" ? "register" : "login");
    setError(null);
    setNotice(null);
  };

  const submit = (e) => {
    e.preventDefault();
    run("submit", async () => {
      // Every sign-up verifies its email, then waits for coordinator approval, so registering never logs in.
      if (registering) {
        await api("/auth/register", { method: "POST", body: { email, id_number: idNumber, password, full_name: fullName, role, initials } });
        setMode("verify");
        return `We emailed a 6-digit code to ${email}. Enter it within ${options.verify_minutes} minutes to send your request to the coordinator.`;
      }
      if (verifying) {
        const me = await api("/auth/verify-email", { method: "POST", body: { id_number: idNumber, password, code } });
        setMode("login");
        setCode("");
        return `Email verified. The coordinator will review your account within ${me.review_hours} hours. You can log in once it is approved.`;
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

  const loading = busy === "submit";

  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <aside className="relative hidden overflow-hidden bg-teal-900 p-12 text-teal-50 lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute -right-32 -top-32 size-[28rem] rounded-full bg-teal-700/40 blur-3xl" aria-hidden="true" />
        <div className="pointer-events-none absolute -bottom-40 -left-24 size-[24rem] rounded-full bg-teal-950/60 blur-3xl" aria-hidden="true" />
        <div className="relative"><Logo light /></div>
        <div className="relative max-w-md">
          <h2 className="text-3xl font-semibold leading-tight text-white xl:text-4xl">Your thesis, from proposal to final phase.</h2>
          <ul className="mt-8 space-y-4 text-sm text-teal-100/90">
            {[
              "Upload proposal versions and keep every past draft.",
              "See P1, P2 and P3 deadlines with live countdowns.",
              "Coordinators approve accounts and manage deadlines in one place.",
            ].map((t) => (
              <li key={t} className="flex gap-3">
                <Icon className="size-5 text-teal-300">{ICONS.check}</Icon>{t}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-teal-200/70">Thesis supervision and submission portal</p>
      </aside>

      <div className="flex flex-col items-center justify-center bg-[radial-gradient(ellipse_at_top,var(--color-teal-50),transparent_60%)] p-4 py-10 lg:bg-none lg:bg-white">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex justify-center lg:hidden"><Logo /></div>
        <form onSubmit={submit} className="card bg-base-100 shadow-xs ring-1 ring-base-300 space-y-5 p-7 lg:p-0 lg:shadow-none lg:ring-0">
          <div>
            <h1 className="text-xl font-semibold lg:text-2xl">{registering ? "Create an account" : verifying ? "Verify your email" : "Welcome back"}</h1>
            <p className="mt-1 text-sm text-zinc-600">
              {registering ? "Register with your 8-digit university ID."
                : verifying ? "Enter the code from your email, with the ID number and password you registered with."
                : "Log in with your 8-digit university ID."}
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
                  We email you a code to verify your address. Then the coordinator approves your account within {options.review_hours} hours, and you can log in.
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
          {verifying && (
            <label className="fieldset">
              Verification code
              <input required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} title="The 6 digits from the email"
                autoComplete="one-time-code" placeholder="123456" value={code} onChange={(e) => setCode(e.target.value.trim())}
                className="input w-full tracking-widest" />
            </label>
          )}
          <label className="fieldset">
            ID number
            <input required inputMode="numeric" pattern="[0-9]{8}" maxLength={8} title="Exactly 8 digits" autoComplete="username"
              placeholder="12345678" value={idNumber} onChange={(e) => setIdNumber(e.target.value)} className="input w-full" />
          </label>
          <div>
            <div className="flex items-center justify-between">
              <label htmlFor="password" className="text-xs">Password</label>
              <button type="button" onClick={() => setShowPassword((s) => !s)} aria-controls="password"
                className="text-xs font-medium text-teal-700 hover:underline">
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            <input id="password" type={showPassword ? "text" : "password"} required
              minLength={registering ? options?.min_password : undefined} maxLength={registering ? options?.max_password : undefined}
              autoComplete={registering ? "new-password" : "current-password"} value={password}
              onChange={(e) => setPassword(e.target.value)} aria-describedby={registering ? "password-hint" : undefined} className="input mt-1.5 w-full" />
            {registering && <p id="password-hint" className="mt-1 text-xs text-zinc-500">{options?.password_hint}</p>}
          </div>
          <Alerts error={error} notice={notice} />
          <button disabled={loading || (registering && !roleRule)} className="btn btn-primary w-full py-2.5">
            {loading ? "Please wait…" : registering ? "Register" : verifying ? "Verify email" : "Log in"}
          </button>
          {verifying && (
            <button type="button" onClick={resend} disabled={busy === "resend" || !idNumber || !password} className="btn btn-ghost w-full">
              {busy === "resend" ? "Sending…" : "Send a new code"}
            </button>
          )}
          <p className="text-center text-sm text-zinc-600">
            {mode === "login" ? "New here?" : "Already have an account?"}{" "}
            <button type="button" onClick={switchMode} className="font-medium text-teal-700 hover:underline">
              {mode === "login" ? "Register" : "Log in"}
            </button>
          </p>
        </form>
      </div>
      </div>
    </div>
  );
}
