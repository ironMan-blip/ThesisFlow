import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { Icon, ICONS } from "../components/ui";
import { when } from "../format";
import { sectionsFor, TOOLS } from "../tools";

const PANEL = "card bg-base-100 ring-1 ring-base-300";

// What matters now: the nearest deadline.
function UpNext({ user }) {
  const [timeline, setTimeline] = useState(undefined); // undefined = loading, null = failed
  const hasDeadlines = user.tools.includes("deadlines");
  useEffect(() => {
    if (!hasDeadlines) return;
    api("/milestones")
      .then(setTimeline)
      .catch(() => setTimeline(null)); // the panel is a shortcut; the Deadlines page shows any error
  }, [hasDeadlines]);

  if (!hasDeadlines || timeline === null || timeline?.next_deadline === null) return null;
  if (timeline === undefined) return <div className="h-40 flex-[2] animate-pulse rounded-box bg-zinc-200/60" aria-hidden="true" />;
  const { next_deadline: next, next_deadline_left: left } = timeline;
  return (
    <Link to="/deadlines" className="card group relative flex-[2] overflow-hidden bg-gradient-to-br from-teal-700 to-teal-900 p-6 text-white shadow-sm shadow-teal-900/10 ring-1 ring-teal-900/20 transition hover:shadow-md hover:shadow-teal-900/15 focus-visible:ring-2 focus-visible:ring-teal-600 focus-visible:ring-offset-2 focus-visible:outline-none sm:p-7">
      {/* Soft light in the corner so the panel isn't a flat slab. */}
      <span className="pointer-events-none absolute -right-16 -top-24 size-64 rounded-full bg-teal-400/20 blur-3xl" aria-hidden="true" />
      <div className="relative flex items-center gap-2 text-sm text-teal-100/85">
        <Icon className="size-4">{TOOLS.deadlines.icon}</Icon>
        {next.mine ? "Your next deadline" : "Next deadline"}
      </div>
      <div className="relative mt-5 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
        <div className="min-w-0">
          <p className="text-xl font-semibold sm:text-2xl">{next.phase} {next.countdown_event}</p>
          <p className="mt-1 text-sm text-teal-100/85">{when(next.countdown_to)} · Dhaka time</p>
        </div>
        <p className="flex items-baseline gap-2">
          <span className="text-5xl font-semibold tabular-nums tracking-tight">{left.count}</span>
          <span className="text-sm text-teal-100/85">{left.unit} left</span>
        </p>
      </div>
      <span className="relative mt-6 inline-flex items-center gap-1 text-sm font-medium text-white/90">
        See all deadlines
        <Icon className="size-4 transition-transform group-hover:translate-x-0.5">{ICONS.arrow}</Icon>
      </span>
    </Link>
  );
}

// Requests and reviews other people are waiting on; counts come from the notifications inbox.
function WaitingForYou({ inbox }) {
  const waiting = Object.entries(inbox?.waiting ?? {}).filter(([tool, n]) => n > 0 && TOOLS[tool]);
  return (
    <section aria-labelledby="waiting-title" className={`${PANEL} flex-1 overflow-hidden`}>
      <h2 id="waiting-title" className="flex items-center gap-2 px-5 pt-5 pb-3 text-sm font-semibold text-zinc-900">
        {waiting.length > 0 && <span className="size-2 rounded-full bg-amber-500 motion-safe:animate-pulse" aria-hidden="true" />}
        Waiting for you
      </h2>
      {waiting.length ? (
        <ul className="px-2 pb-2">
          {waiting.map(([tool, n]) => (
            <li key={tool}>
              <Link to={TOOLS[tool].to} className="group flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors hover:bg-zinc-50 focus-visible:bg-zinc-50 focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none">
                <Icon className="size-[18px] text-zinc-400">{TOOLS[tool].icon}</Icon>
                <span className="flex-1 truncate font-medium text-zinc-800">{TOOLS[tool].title}</span>
                <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold tabular-nums text-amber-800">{n > 99 ? "99+" : n}<span className="sr-only"> waiting</span></span>
                <Icon className="size-4 text-zinc-300 transition group-hover:translate-x-0.5 group-hover:text-zinc-500">{ICONS.chevron}</Icon>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <div className="flex items-start gap-3 px-5 pb-5">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-emerald-50 text-emerald-600 ring-1 ring-emerald-600/10"><Icon className="size-[18px]">{ICONS.check}</Icon></span>
          <p className="text-sm text-zinc-500">You're all caught up. Requests and reviews that need you will show here.</p>
        </div>
      )}
    </section>
  );
}

const greeting = () => {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
};

export default function HomePage() {
  const { user, inbox } = useOutletContext();
  return (
    <div className="space-y-10">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-base-300 pb-6">
        <div>
          <p className="text-sm text-zinc-500">
            {new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-900 sm:text-[1.75rem] sm:leading-9">{greeting()}, {user.first_name}</h1>
        </div>
        <span className="inline-block rounded-full bg-base-100 px-3 py-1 text-xs font-medium text-zinc-600 ring-1 ring-base-300 first-letter:uppercase">{user.role} workspace</span>
      </div>

      <div className="flex flex-col gap-4 lg:flex-row">
        <UpNext user={user} />
        <WaitingForYou inbox={inbox} />
      </div>

      {/* Every tool, grouped the same way as the sidebar, as a grid of shortcuts. */}
      {sectionsFor(user.tools).map(([label, keys]) => (
        <section key={label} aria-labelledby={`section-${label}`}>
          <h2 id={`section-${label}`} className="text-sm font-semibold text-zinc-900">{label}</h2>
          <ul className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {keys.map((key) => {
              const t = TOOLS[key];
              return (
                <li key={key} className="flex">
                  <Link to={t.to} className="group flex w-full items-start gap-3.5 rounded-box bg-base-100 p-4 ring-1 ring-base-300 transition hover:shadow-sm hover:ring-teal-700/30 focus-visible:ring-2 focus-visible:ring-teal-600 focus-visible:outline-none">
                    <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-teal-50 text-teal-700 ring-1 ring-teal-700/10">
                      <Icon className="size-[18px]">{t.icon}</Icon>
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-1 text-sm font-medium text-zinc-900">
                        {t.title}
                        <Icon className="size-3.5 text-zinc-300 transition group-hover:translate-x-0.5 group-hover:text-teal-700">{ICONS.chevron}</Icon>
                      </span>
                      <span className="mt-1 block text-[13px] leading-snug text-zinc-500">{t.text}</span>
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}
