import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { renderPage, version } from "../test-utils";
import ReviewPage from "./ReviewPage";

vi.mock("../api/client", () => ({ api: vi.fn(), download: vi.fn() }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

const thread = { id: 7, section: "methodology", resolved: false, comments: [
  { id: 1, body: "Explain the dataset.", author_name: "Dr. A", author_is_student: false, created_at: "2026-11-02T10:00:00Z" },
] };
const mine = (over = {}) => ({ thesis_code: "T12345678", title: "Thesis title", review_open: true, review_version_id: 1,
  max_feedback_chars: 2000, versions: [version({ threads: [thread] })], ...over });
const supervised = (over = {}) => [{ id: 3, code: "T12345678", group_name: "G", members: [], title: "Thesis title",
  is_supervisor: true, review_open: true, review_version_id: 1, max_feedback_chars: 2000, versions: [version()], ...over }];

describe("ReviewPage (F13)", () => {
  it("shows the empty state when there is no version yet", async () => {
    api.mockResolvedValue(mine({ versions: [] }));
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
    renderPage(<ReviewPage />, { role: "faculty" });
    expect(await screen.findByLabelText("Comment")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Decision"), { target: { value: "changes_requested" } });
    fireEvent.change(screen.getByLabelText("Decision note"), { target: { value: "Fix the timeline." } });
    fireEvent.submit(screen.getByLabelText("Decision").closest("form"));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/proposals/versions/1/review",
      { method: "PUT", body: { status: "changes_requested", note: "Fix the timeline." } }));
  });

  it("does not let a co-supervisor decide", async () => {
    api.mockResolvedValue(supervised({ is_supervisor: false }));
    renderPage(<ReviewPage />, { role: "faculty" });
    expect(await screen.findByLabelText("Comment")).toBeTruthy();
    expect(screen.queryByLabelText("Decision")).toBeNull();
  });

  it("takes no comments or decision once review is closed", async () => {
    api.mockResolvedValue(supervised({ review_open: false, versions: [version({ threads: [thread] })] }));
    renderPage(<ReviewPage />, { role: "faculty" });
    expect(await screen.findByText("Explain the dataset.")).toBeTruthy();
    expect(screen.queryByLabelText("Comment")).toBeNull();
    expect(screen.queryByLabelText("Reply")).toBeNull();
    expect(screen.queryByLabelText("Decision")).toBeNull();
  });
});
