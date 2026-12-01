import { useCallback, useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api, download } from "../api/client";
import { Alerts, EmptyState, GroupName, ICONS, PageHeader, Skeleton, VersionInfo } from "../components/ui";
import { Review, ReviewBadge } from "../components/Review";
import { useAction } from "../useAction";

// SRS F13 view (ReviewPage): reviewers comment on sections of the latest version and the supervisor decides; students reply.
// Faculty see every thesis they supervise or co-supervise; a student sees their own thesis.
export default function ReviewPage() {
  const { user } = useOutletContext();
  const reviewer = user.role === "faculty";
  const [theses, setTheses] = useState(null);
  const { busy, error, notice, setError, run, clear } = useAction();

  const load = useCallback(async () => {
    if (reviewer) return setTheses(await api("/theses"));
    const p = await api("/proposals/mine");
    setTheses([{ ...p, id: "mine", code: p.thesis_code }]);
  }, [reviewer]);

  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, [load, setError]);

  const get = (v) => download(v.download_path, v.original_filename).catch((err) => setError(err.message));
  const withVersions = theses?.filter((t) => t.versions.length) ?? [];

  return (
    <div className="space-y-8">
      <PageHeader
        title="Proposal review"
        intro={reviewer
          ? "Comment on sections of each group's latest proposal version and, as supervisor, decide on it."
          : "Your supervisor's comments on your proposal, your replies and their decision."}
        help={[
          "Comments are opened on one section of the latest version. Students reply; a reviewer can resolve a comment, which closes it.",
          "Only the supervisor decides: approve, ask for changes or reject (the last two need a note). A decision is final; a new upload starts a new review.",
          "Older versions keep their decision and comments. Review is open only while the thesis is active.",
        ]}
      />

      <Alerts error={error} notice={notice} floating onDismiss={clear} />

      {!theses ? (
        <Skeleton rows={2} row="h-28 rounded-xl" className="space-y-4" />
      ) : !withVersions.length ? (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300">
          <EmptyState icon={ICONS.file} title="Nothing to review yet">
            {reviewer ? "Proposal versions of your thesis groups appear here once they upload." : "Your versions appear here once you upload a proposal."}
          </EmptyState>
        </section>
      ) : (
        <ul className="space-y-4">
          {withVersions.map((t) => (
            <li key={t.id} className="card bg-base-100 shadow-xs ring-1 ring-base-300 p-6">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-semibold tabular-nums">{t.code ?? "No thesis ID yet"}</h2>
                {reviewer && <GroupName thesis={t} />}
              </div>
              {t.title && <p className="mt-1 text-sm font-medium">{t.title}</p>}
              <ul className="mt-4 divide-y divide-zinc-100 border-t border-zinc-100">
                {t.versions.map((v) => (
                  <li key={v.id} className="space-y-2 py-3">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <VersionInfo v={v} />
                      <div className="flex flex-wrap items-center gap-2">
                        <ReviewBadge status={v.review_status} />
                        <button onClick={() => get(v)} className="btn btn-sm">Download</button>
                      </div>
                    </div>
                    <Review v={v} open={t.review_open} target={t.review_version_id} reviewer={reviewer} supervisor={reviewer && t.is_supervisor}
                      maxChars={t.max_feedback_chars} run={run} busy={busy} reload={load} />
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
