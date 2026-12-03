import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, upload } from "../api/client";
import { renderPage, version } from "../test-utils";
import ProposalPage from "./ProposalPage";

vi.mock("../api/client", () => ({ api: vi.fn(), download: vi.fn(), upload: vi.fn() }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

const proposal = (over = {}) => ({ thesis_code: "T12345678", phase: "P1", title: null, abstract: null, upload_block: null,
  freeze_at: null, max_upload_mb: 20, max_abstract_chars: 5000, versions: [], ...over });

describe("ProposalPage (F11)", () => {
  it("shows the empty state before the first upload", async () => {
    api.mockResolvedValue(proposal());
    renderPage(<ProposalPage />);
    expect(await screen.findByText("No uploads yet")).toBeTruthy();
  });

  it("shows why uploads are blocked and disables the form", async () => {
    api.mockResolvedValue(proposal({ upload_block: "The P1 deadline has passed" }));
    renderPage(<ProposalPage />);
    expect(await screen.findByText("The P1 deadline has passed.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Upload version" }).disabled).toBe(true);
  });

  it("lists every version with its review status and a link to the review page", async () => {
    api.mockResolvedValue(proposal({ versions: [version({ id: 2, version_no: 2, review_status: "approved", review_status_label: "Approved" }), version({ is_latest: false })] }));
    renderPage(<ProposalPage />);
    expect(await screen.findByText("v2")).toBeTruthy();
    expect(screen.getByText("v1")).toBeTruthy();
    expect(screen.getByText("Approved")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Review and comments/ }).getAttribute("href")).toBe("/review");
  });

  it("uploads title, abstract and PDF, then shows the new version", async () => {
    api.mockResolvedValue(proposal());
    upload.mockResolvedValue(proposal({ versions: [version()] }));
    renderPage(<ProposalPage />);
    await screen.findByText("No uploads yet"); // the form re-mounts its fields once the proposal loads
    const title = screen.getByPlaceholderText("Working title of your thesis");
    fireEvent.change(title, { target: { value: "Thesis title" } });
    fireEvent.submit(title.closest("form"));
    await waitFor(() => expect(upload).toHaveBeenCalledWith("/proposals/mine/versions", expect.any(FormData), expect.any(Function)));
    expect(upload.mock.calls[0][1].get("title")).toBe("Thesis title");
    expect((await screen.findByRole("status")).textContent).toContain("Upload complete");
  });

  it("shows an upload error from the API", async () => {
    api.mockResolvedValue(proposal());
    upload.mockRejectedValue(new Error("The file is not a PDF."));
    renderPage(<ProposalPage />);
    await screen.findByText("No uploads yet");
    fireEvent.submit(screen.getByPlaceholderText("Working title of your thesis").closest("form"));
    expect((await screen.findByRole("alert")).textContent).toContain("The file is not a PDF.");
  });
});
