import { useCallback, useEffect, useState } from "react";
import { api, download } from "../api/client";
import { Alerts, EmptyState, GroupName, ICONS, PageHeader, Skeleton, VersionInfo } from "../components/ui";
import { Review, ReviewBadge } from "../components/Review";
import { useAction } from "../useAction";

// SRS F13 view (ReviewPage): reviewers comment on sections of the latest version and the supervisor decides; students reply.
// Faculty see every thesis they supervise or co-supervise; a student sees their own thesis.
export default function ReviewPage() {
  const [board, setBoard] = useState(null); // GET /proposals/review: the theses with versions, flagged for this viewer
  const { busy, error, notice, setError, run, clear } = useAction();
  const reviewer = board?.reviewer;

  const load = useCallback(async () => setBoard(await api("/proposals/review")), []);

  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, [load, setError]);

  const get = (v) => download(v.download_path, v.original_filename).catch((err) => setError(err.message));

  return (
    <div className="space-y-8">
      <PageHeader
        title="Proposal review"
        intro={!board ? null : reviewer
          ? "Comment on sections of each group's latest proposal version and, as supervisor, decide on it."
          : "Your supervisor's comments on your proposal, your replies and their decision."}
        help={[
          "Comments are opened on one section of the latest version. Students reply; a reviewer can resolve a comment, which closes it.",
          "Only the supervisor decides: approve, ask for changes or reject (the last two need a note). A decision is final; a new upload starts a new review.",
          "Older versions keep their decision and comments. Review is open only while the thesis is active.",
        ]}
      />

      <Alerts error={error} notice={notice} floating onDismiss={clear} />

      {!board ? (
        <Skeleton rows={2} row="h-28 rounded-xl" className="space-y-4" />
      ) : !board.theses.length ? (
        <section className="card bg-base-100 shadow-xs ring-1 ring-base-300">
          <EmptyState icon={ICONS.file} title="Nothing to review yet">
            {reviewer ? "Proposal versions of your thesis groups appear here once they upload." : "Your versions appear here once you upload a proposal."}
          </EmptyState>
        </section>
      ) : (
        <ul className="space-y-4">
          {board.theses.map((t) => (
            <li key={t.id} className="card bg-base-100 shadow-xs ring-1 ring-base-300">
              <div className="border-b border-base-300 px-5 py-4">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <h2 className="font-semibold tabular-nums text-zinc-900">{t.code ?? "No thesis ID yet"}</h2>
                  {reviewer && <span className="text-sm text-zinc-600"><GroupName thesis={t} /></span>}
                </div>
                {t.title && <p className="mt-0.5 break-words text-sm text-zinc-500">{t.title}</p>}
              </div>
              <ul className="divide-y divide-base-300">
                {t.versions.map((v) => (
                  <li key={v.id} className={`px-5 py-5 ${v.is_latest ? "" : "bg-zinc-50/40"}`}>
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                      <VersionInfo v={v} />
                      <div className="flex shrink-0 flex-wrap items-center gap-2">
                        <ReviewBadge v={v} />
                        <button onClick={() => get(v)} aria-label={`Download ${t.code ?? "proposal"} v${v.version_no}`} className="btn btn-sm">Download</button>
                      </div>
                    </div>
                    <Review v={v} board={board} run={run} busy={busy} reload={load} />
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
