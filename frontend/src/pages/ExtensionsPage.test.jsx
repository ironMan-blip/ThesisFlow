import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { renderPage } from "../test-utils";
import ExtensionsPage from "./ExtensionsPage";

vi.mock("../api/client", () => ({ api: vi.fn() }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

const request = (over = {}) => ({
  id: 4, group_name: "Land Chain", thesis_code: "T12345678", phase: "P1", days: 5, reason: "A strike delayed our survey.",
  requested_by: "Ada", created_at: "2026-12-01T10:00:00Z", state: "supervisor", state_label: "Waiting for the supervisor",
  supervisor_name: "Dr. A", supervisor_note: "", decided_at: null, new_due_at: null, can_decide: false, ...over,
});
const page = (over = {}) => ({ requests: [], can_ask: false, ask_block: null, max_days: 14, min_reason: 20, max_reason: 2000, max_note: 500, ...over });

describe("ExtensionsPage (F15)", () => {
  it("lets a student send a request", async () => {
    api.mockResolvedValueOnce(page({ can_ask: true })).mockResolvedValueOnce(page({ requests: [request({ state: "supervisor" })] }));
    renderPage(<ExtensionsPage />);
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "A family emergency kept us away." } });
    fireEvent.click(screen.getByRole("button", { name: "Send request" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/extensions", { method: "POST", body: { days: 3, reason: "A family emergency kept us away." } }));
  });

  it("shows why a student can't ask", async () => {
    api.mockResolvedValue(page({ ask_block: "Your group already submitted P1" }));
    renderPage(<ExtensionsPage />);
    expect(await screen.findByText("Your group already submitted P1")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send request" })).toBeNull();
  });

  it("lets the supervisor approve with a note", async () => {
    api.mockResolvedValue(page({ requests: [request({ can_decide: true })] }));
    renderPage(<ExtensionsPage />, { role: "faculty" });
    fireEvent.change(await screen.findByLabelText("Note for the group (optional)"), { target: { value: "Fair" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/extensions/4/decision", { method: "POST", body: { approve: true, note: "Fair" } }));
  });

  it("shows the coordinator a decided request with no actions", async () => {
    api.mockResolvedValue(page({ requests: [request({ state: "approved", state_label: "Approved", supervisor_note: "Fair" })] }));
    renderPage(<ExtensionsPage />, { role: "coordinator" });
    expect(await screen.findByText("Dr. A: “Fair”")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });
});
