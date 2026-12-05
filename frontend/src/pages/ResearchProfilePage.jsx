import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Alerts, PageHeader, Skeleton } from "../components/ui";
import { when } from "../format";
import { useAction } from "../useAction";

const split = (s) => s.split(",").map((t) => t.trim()).filter(Boolean);
const SYNC = {
  none: ["No OpenAlex ID yet", "bg-zinc-50 text-zinc-600 ring-zinc-200"],
  waiting: ["Waiting to fetch your papers", "bg-amber-50 text-amber-800 ring-amber-600/20"],
  ok: ["Up to date", "bg-teal-50 text-teal-800 ring-teal-600/20"],
  failed: ["Could not fetch your papers", "bg-red-50 text-red-800 ring-red-600/20"],
};

export default function ResearchProfilePage() {
  const [profile, setProfile] = useState(null);
  const { busy, error, notice, setError, run } = useAction();

  useEffect(() => {
    api("/recommendations/profile").then(setProfile).catch((err) => setError(err.message));
  }, [setError]);

  // While the papers are waiting to be fetched, look again every few seconds.
  useEffect(() => {
    if (profile?.sync.status !== "waiting") return;
    const timer = setInterval(() => api("/recommendations/profile").then(setProfile).catch(() => {}), 5000);
    return () => clearInterval(timer);
  }, [profile?.sync.status]);

  const save = (e) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    run("save", async () => {
      setProfile(await api("/recommendations/profile", { method: "PUT", body: { interests: split(f.get("interests")), openalex_author: f.get("openalex_author") || null } }));
      return "Profile saved.";
    });
  };

  const [label, tone] = profile ? SYNC[profile.sync.status] : [];

  return (
    <div className="space-y-8">
      <PageHeader
        title="Research profile"
        intro="What you research, so groups can find you when they look for a supervisor."
        help={[
          "List the topics you supervise, and paste your OpenAlex author ID or ORCID iD. The app then fetches your recent papers from OpenAlex, now and every week, to match them with a group's topic.",
          "To find your OpenAlex ID, search your name on openalex.org and open your profile: the ID is the letter A and the digits in the address (like A5023888391).",
          "Students and the coordinator see your name, the topics you list and the titles of your closest papers when they search. Only supervisors with room for another group are suggested.",
          "Without an OpenAlex ID you can still be matched on the topics you list.",
        ]}
      />

      <Alerts error={error} notice={notice} />

      {!profile ? (
        <Skeleton rows={2} row="h-24 rounded-xl" className="space-y-4" />
      ) : (
        <form onSubmit={save} className="card max-w-xl space-y-5 p-6">
          <h2 className="font-semibold">Your research</h2>
          <label className="label">
            Topics you supervise
            <input name="interests" defaultValue={profile.interests.join(", ")} placeholder="machine learning, computer vision, nlp" className="input" />
            <span className="mt-1 block text-xs font-normal text-zinc-500">Separate with commas, up to {profile.max_interests}.</span>
          </label>
          <label className="label">
            OpenAlex author ID or ORCID iD
            <input name="openalex_author" defaultValue={profile.openalex_author ?? ""} placeholder="A5023888391 or 0000-0002-1825-0097" className="input" />
            <span className="mt-1 block text-xs font-normal text-zinc-500">A link to your OpenAlex or ORCID page works too. Leave it empty to be matched on your topics only.</span>
          </label>
          <div className="space-y-1">
            <p className="flex flex-wrap items-center gap-2 text-sm">
              <span className={`badge ${tone}`}>{label}</span>
              {profile.sync.status === "ok" && <span className="tabular-nums text-zinc-600">{profile.sync.papers} papers fetched {when(profile.sync.synced_at)}</span>}
            </p>
            {profile.sync.status === "failed" && (
              <p className="break-words text-sm text-amber-800">{profile.sync.note}. It is tried again within hours{profile.sync.papers > 0 && `; the ${profile.sync.papers} papers fetched before are still used`}.</p>
            )}
          </div>
          <button disabled={busy === "save"} className="btn-primary w-full">{busy === "save" ? "Saving…" : "Save profile"}</button>
        </form>
      )}
    </div>
  );
}
