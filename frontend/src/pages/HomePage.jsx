import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { api } from "../api/client";
import { Icon, ICONS } from "../components/ui";
import { when } from "../format";
import { sectionsFor, TOOLS } from "../tools";

function ToolCard({ to, icon, title, children }) {
  return (
    <Link to={to} className="card group flex flex-row items-start gap-3.5 bg-base-100 p-4 shadow-xs ring-1 ring-base-300 transition hover:shadow-sm hover:ring-zinc-300 active:scale-[0.99] focus-visible:ring-2 focus-visible:ring-teal-600 focus-visible:outline-none">
      <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-zinc-100 text-zinc-600 transition-colors group-hover:bg-teal-50 group-hover:text-teal-700">
        <Icon className="size-[18px]">{icon}</Icon>
      </span>
      <div className="min-w-0 flex-1">
        <h3 className="text-sm font-semibold text-zinc-900">{title}</h3>
        <p className="mt-0.5 text-sm text-zinc-500">{children}</p>
      </div>
    </Link>
  );
}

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
  if (timeline === undefined) return <div className="h-[104px] animate-pulse rounded-box bg-zinc-200/60" aria-hidden="true" />;
  const { next_deadline: next, next_deadline_left: left } = timeline;
  return (
    <Link to="/deadlines" className="card group flex flex-row flex-wrap items-center gap-x-6 gap-y-3 overflow-hidden bg-teal-800 p-6 text-white shadow-sm transition hover:bg-teal-900 focus-visible:ring-2 focus-visible:ring-teal-600 focus-visible:ring-offset-2 focus-visible:outline-none">
      <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-white/10 text-teal-50 ring-1 ring-white/15"><Icon>{TOOLS.deadlines.icon}</Icon></span>
      <div className="min-w-0 flex-1 basis-56">
        <p className="text-sm text-teal-100/80">{next.mine ? "Your next deadline" : "Next deadline"}</p>
        <p className="mt-0.5 text-lg font-semibold">{next.phase} {next.countdown_event} {when(next.countdown_to)}</p>
      </div>
      <p className="flex items-baseline gap-1.5">
        <span className="text-4xl font-semibold tabular-nums tracking-tight">{left.count}</span>
        <span className="text-sm text-teal-100/80">{left.unit} left</span>
      </p>
    </Link>
  );
}

// Requests and reviews other people are waiting on; counts come from the notifications inbox.
function WaitingForYou({ inbox }) {
  const waiting = Object.entries(inbox?.waiting ?? {}).filter(([tool, n]) => n > 0 && TOOLS[tool]);
  if (!waiting.length) return null;
  return (
    <section aria-labelledby="waiting-title" className="card overflow-hidden bg-base-100 shadow-xs ring-1 ring-base-300">
      <h2 id="waiting-title" className="flex items-center gap-2 border-b border-base-300 bg-amber-50/60 px-5 py-3 text-sm font-semibold text-amber-900">
        <span className="size-2 rounded-full bg-amber-500 motion-safe:animate-pulse" aria-hidden="true" />
        Waiting for you
      </h2>
      <ul className="divide-y divide-base-300">
        {waiting.map(([tool, n]) => (
          <li key={tool}>
            <Link to={TOOLS[tool].to} className="group flex items-center gap-3 px-5 py-3 text-sm transition-colors hover:bg-zinc-50 focus-visible:bg-zinc-50 focus-visible:outline-none">
              <Icon className="size-[18px] text-zinc-400">{TOOLS[tool].icon}</Icon>
              <span className="flex-1 font-medium text-zinc-900">{TOOLS[tool].title}</span>
              <span className="badge badge-sm badge-soft badge-warning tabular-nums">{n > 99 ? "99+" : n} waiting</span>
              <Icon className="size-4 text-zinc-300 transition group-hover:translate-x-0.5 group-hover:text-zinc-500">{ICONS.chevron}</Icon>
            </Link>
          </li>
        ))}
      </ul>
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
    <div className="space-y-8">
      <div>
        <p className="text-sm text-zinc-500">
          {new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
        </p>
        <h1 className="mt-1 text-2xl font-semibold text-zinc-900 sm:text-[1.75rem] sm:leading-9">{greeting()}, {user.first_name}</h1>
        <p className="mt-1.5 text-[15px] text-zinc-500 first-letter:uppercase">{user.role} dashboard</p>
      </div>

      <UpNext user={user} />
      <WaitingForYou inbox={inbox} />

      {sectionsFor(user.tools).map(([label, keys]) => (
        <section key={label} aria-labelledby={`section-${label}`}>
          <h2 id={`section-${label}`} className="mb-3 text-sm font-medium text-zinc-500">{label}</h2>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {keys.map((key) => {
              const t = TOOLS[key];
              return <ToolCard key={key} to={t.to} title={t.title} icon={t.icon}>{t.text}</ToolCard>;
            })}
          </div>
        </section>
      ))}
    </div>
  );
}
