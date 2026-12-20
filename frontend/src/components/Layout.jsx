import { useEffect, useState } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, isOutage } from "../api/client";
import { sectionsFor, TOOLS } from "../tools";
import { Avatar, Icon, ICONS, Logo } from "./ui";
import NotificationBell, { useNotifications } from "./NotificationBell";

const navClass = ({ isActive }) =>
  `group relative flex min-h-9 items-center gap-3 rounded-lg px-2.5 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none ${
    isActive
      ? "bg-teal-50 font-medium text-teal-900 before:absolute before:inset-y-2 before:-left-3 before:w-[3px] before:rounded-r-full before:bg-teal-700 [&>svg]:text-teal-700"
      : "text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900 [&>svg]:text-zinc-400 hover:[&>svg]:text-zinc-600"
  }`;

// Loads the current user, guards child routes, and shows the sidebar and top bar.
// Child pages get the user via useOutletContext().
export default function Layout() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [user, setUser] = useState(null);
  const [error, setError] = useState(null);
  const tool = Object.values(TOOLS).find((t) => t.to === pathname);
  const pageTitle = tool ? tool.title : pathname === "/" ? "Dashboard" : "Not found";

  useEffect(() => {
    document.title = `${pageTitle} · ThesisFlow`;
  }, [pageTitle]);

  // The session is an HttpOnly cookie the page can't see, so /auth/me decides: a 401 means signed out.
  const [signedOut, setSignedOut] = useState(false);
  useEffect(() => {
    let timer;
    const load = () =>
      api("/auth/me")
        .then((me) => {
          setError(null);
          setUser(me);
        })
        .catch((err) => {
          if (err.status === 401) {
            setSignedOut(true);
            return;
          }
          setError(err.message);
          // Server or database down: keep checking, so the app comes back by itself when it recovers.
          if (isOutage(err)) timer = setTimeout(load, 5000);
        });
    load();
    return () => clearTimeout(timer);
  }, [navigate]);

  const inbox = useNotifications(pathname, Boolean(user));

  // Phone drawer; closes whenever the page changes.
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(false), [pathname]);
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e) => e.key === "Escape" && setMenuOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  if (signedOut) return <Navigate to="/login" replace />;
  if (error)
    return (
      <div className="grid min-h-dvh place-items-center p-4">
        <div className="card w-full max-w-sm bg-base-100 p-8 text-center shadow-xs ring-1 ring-base-300">
          <span className="mx-auto grid size-11 place-items-center rounded-xl bg-red-50 text-red-600"><Icon>{ICONS.alert}</Icon></span>
          <h1 className="mt-4 font-semibold">We couldn't load your account</h1>
          <p className="mt-1 text-sm text-zinc-600">{error}</p>
          <button onClick={() => window.location.reload()} className="btn btn-primary mt-6">Try again</button>
        </div>
      </div>
    );
  if (!user)
    return (
      <div className="grid min-h-dvh place-items-center" role="status">
        <div className="flex flex-col items-center gap-4">
          <Logo />
          <span className="size-5 animate-spin rounded-full border-2 border-zinc-200 border-t-teal-700" />
        </div>
        <span className="sr-only">Loading</span>
      </div>
    );

  const logout = async () => {
    // Ends every session on the server and clears the cookie. Go to login even if that fails.
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    navigate("/login");
  };

  const sections = sectionsFor(user.tools);
  const section = sections.find(([, keys]) => keys.some((k) => TOOLS[k].to === pathname))?.[0];
  const waiting = inbox.data?.waiting ?? {};
  const hasAccount = user.tools.includes("account");

  const who = (
    <>
      <Avatar user={user} className="size-9 text-sm" />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium leading-tight text-zinc-900">{user.full_name}</span>
        <span className="block text-xs capitalize text-zinc-500">{user.role}</span>
      </span>
    </>
  );

  // Same sidebar on desktop (fixed) and phones (drawer).
  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="flex h-14 shrink-0 items-center justify-between border-b border-base-300 px-5">
        <Link to="/" aria-label="ThesisFlow dashboard" className="rounded-lg focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none"><Logo /></Link>
        <button onClick={() => setMenuOpen(false)} aria-label="Close menu" className="btn btn-ghost btn-square btn-sm -mr-1 text-zinc-500 lg:hidden">
          <Icon>{ICONS.close}</Icon>
        </button>
      </div>
      <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 py-4">
        <NavLink to="/" end className={navClass}><Icon className="size-[18px]">{ICONS.home}</Icon>Dashboard</NavLink>
        {sections.map(([label, keys]) => (
          <div key={label} className="mt-5">
            <h2 className="mb-1 px-2.5 text-xs font-medium text-zinc-400">{label}</h2>
            <ul className="space-y-0.5">
              {keys.map((key) => (
                <li key={key}>
                  <NavLink to={TOOLS[key].to} className={navClass}>
                    <Icon className="size-[18px]">{TOOLS[key].icon}</Icon>
                    <span className="flex-1 truncate">{TOOLS[key].title}</span>
                    {waiting[key] > 0 && (
                      <span className="grid h-5 min-w-5 place-items-center rounded-full bg-amber-100 px-1.5 text-[11px] font-semibold tabular-nums text-amber-800">
                        {waiting[key] > 99 ? "99+" : waiting[key]}<span className="sr-only"> waiting</span>
                      </span>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="flex items-center gap-1 border-t border-base-300 p-3">
        {hasAccount ? (
          <NavLink to="/account" aria-label={`Account: ${user.full_name}`}
            className={({ isActive }) => `flex min-w-0 flex-1 items-center gap-3 rounded-lg p-1.5 transition-colors hover:bg-zinc-100 focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none ${isActive ? "bg-zinc-100" : ""}`}>
            {who}
          </NavLink>
        ) : (
          <div className="flex min-w-0 flex-1 items-center gap-3 p-1.5">{who}</div>
        )}
        <button onClick={logout} aria-label="Log out" title="Log out" className="btn btn-ghost btn-square btn-sm text-zinc-500 hover:text-zinc-900">
          <Icon className="size-[18px]">{ICONS.logout}</Icon>
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-dvh">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-white focus:px-3 focus:py-2 focus:text-sm focus:font-medium focus:shadow-md">
        Skip to content
      </a>

      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-base-300 bg-base-100 lg:block">{sidebar}</aside>

      {/* Phones and tablets: slide-in drawer. Rendered only when open, so it is out of the tab order otherwise. */}
      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-zinc-900/40 backdrop-blur-[2px] motion-safe:animate-in motion-safe:fade-in" onClick={() => setMenuOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85vw] bg-base-100 shadow-xl motion-safe:animate-in motion-safe:slide-in-from-left">{sidebar}</aside>
        </div>
      )}

      <div className="lg:pl-64">
        {/* One top bar for every size: menu and logo on phones, where you are on desktop; the bell on both. */}
        <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-base-300 bg-base-100/85 px-4 backdrop-blur-md sm:px-8">
          <button onClick={() => setMenuOpen(true)} aria-label="Open menu" aria-expanded={menuOpen} className="btn btn-ghost btn-square btn-sm -ml-1 text-zinc-600 lg:hidden">
            <Icon>{ICONS.menu}</Icon>
          </button>
          <Link to="/" aria-label="ThesisFlow dashboard" className="lg:hidden"><Logo /></Link>
          <p className="hidden min-w-0 items-center gap-2 text-sm lg:flex">
            <Link to="/" className="rounded text-zinc-400 transition-colors hover:text-zinc-700 focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none" aria-label="Dashboard"><Icon className="size-4">{ICONS.home}</Icon></Link>
            <Icon className="size-3.5 text-zinc-300">{ICONS.chevron}</Icon>
            {section && <><span className="text-zinc-500">{section}</span><Icon className="size-3.5 text-zinc-300">{ICONS.chevron}</Icon></>}
            <span className="truncate font-medium text-zinc-900">{pageTitle}</span>
          </p>
          <NotificationBell inbox={inbox} align="right" className="ml-auto -mr-1" />
        </header>

        <main id="main">
          <div key={pathname} className="mx-auto max-w-6xl px-4 pt-8 pb-20 motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-1 motion-safe:duration-300 sm:px-8 sm:pt-10">
            <Outlet context={{ user, inbox: inbox.data, refreshInbox: inbox.refresh }} />
          </div>
        </main>
      </div>
    </div>
  );
}
