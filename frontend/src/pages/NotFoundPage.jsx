import { Link } from "react-router-dom";
import { Icon, ICONS } from "../components/ui";

export default function NotFoundPage() {
  return (
    <div className="flex flex-col items-center py-20 text-center">
      <span className="grid size-12 place-items-center rounded-xl bg-white text-zinc-500 shadow-xs ring-1 ring-zinc-200">
        <Icon>{ICONS.search}</Icon>
      </span>
      <p className="mt-6 text-sm font-semibold tabular-nums text-teal-700">404</p>
      <h1 className="mt-1 text-3xl font-semibold text-zinc-900">Page not found</h1>
      <p className="mt-2 max-w-md text-zinc-500">This page does not exist or you do not have access to it.</p>
      <Link to="/" className="btn btn-primary mt-8">
        <Icon className="size-4">{ICONS.home}</Icon>Back to dashboard
      </Link>
    </div>
  );
}
