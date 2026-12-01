import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { renderPage, version } from "../test-utils";
import ReviewPage from "./ReviewPage";

vi.mock("../api/client", () => ({ api: vi.fn(), download: vi.fn() }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

const thread = { id: 7, section: "methodology", section_label: "Methodology", resolved: false, can_reply: true, can_resolve: false,
  comments: [{ id: 1, body: "Explain the dataset.", author_name: "Dr. A", author_is_student: false, created_at: "2026-11-02T10:00:00Z" }] };
// GET /proposals/review: the backend sets every can_* flag; the page only shows what they allow.
const board = (reviewer, versions) => ({
  reviewer, max_feedback_chars: 2000,
  sections: [{ value: "general", label: "General" }, { value: "methodology", label: "Methodology" }],
  decisions: [{ value: "approved", label: "Approve" }, { value: "changes_requested", label: "Ask for changes" }],
  theses: versions.length ? [{ id: 3, code: "T12345678", group_name: "G", members: [], title: "Thesis title", versions }] : [],
});
const mine = (versions = [version({ threads: [thread] })]) => board(false, versions);
const supervised = (over = {}) => board(true, [version({ can_comment: true, can_decide: true, ...over })]);

describe("ReviewPage (F13)", () => {
  it("shows the empty state when there is no version yet", async () => {
    api.mockResolvedValue(mine([]));
    renderPage(<ReviewPage />);
    expect(await screen.findByText("Nothing to review yet")).toBeTruthy();
  });

  it("shows a load error", async () => {
    api.mockRejectedValue(new Error("Service unavailable."));
    renderPage(<ReviewPage />);
    expect((await screen.findByRole("alert")).textContent).toContain("Service unavailable.");
  });

  it("lets a student read and reply to a section comment, but not decide", async () => {
    api.mockResolvedValue(mine());
    renderPage(<ReviewPage />);
    expect(await screen.findByText("Explain the dataset.")).toBeTruthy();
    expect(screen.getByText("Methodology")).toBeTruthy();
    expect(screen.queryByLabelText("Decision")).toBeNull();
    expect(screen.queryByLabelText("Comment")).toBeNull();

    api.mockResolvedValue(null);
    fireEvent.change(screen.getByLabelText("Reply"), { target: { value: "Added in section 3." } });
    fireEvent.submit(screen.getByLabelText("Reply").closest("form"));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/proposals/threads/7/comments", { method: "POST", body: { body: "Added in section 3." } }));
  });

  it("lets the supervisor comment on a section and decide on the latest version", async () => {
    api.mockResolvedValue(supervised());
    renderPage(<ReviewPage />);
    expect(await screen.findByLabelText("Comment")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Decision"), { target: { value: "changes_requested" } });
    fireEvent.change(screen.getByLabelText("Decision note"), { target: { value: "Fix the timeline." } });
    fireEvent.submit(screen.getByLabelText("Decision").closest("form"));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/proposals/versions/1/review",
      { method: "PUT", body: { status: "changes_requested", note: "Fix the timeline." } }));
  });

  it("does not let a co-supervisor decide", async () => {
    api.mockResolvedValue(supervised({ can_decide: false }));
    renderPage(<ReviewPage />);
    expect(await screen.findByLabelText("Comment")).toBeTruthy();
    expect(screen.queryByLabelText("Decision")).toBeNull();
  });

  it("takes no comments or decision once review is closed", async () => {
    api.mockResolvedValue(board(true, [version({ threads: [{ ...thread, can_reply: false }] })]));
    renderPage(<ReviewPage />);
    expect(await screen.findByText("Explain the dataset.")).toBeTruthy();
    expect(screen.queryByLabelText("Comment")).toBeNull();
    expect(screen.queryByLabelText("Reply")).toBeNull();
    expect(screen.queryByLabelText("Decision")).toBeNull();
  });
});
