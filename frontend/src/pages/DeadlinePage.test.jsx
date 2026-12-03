import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { renderPage } from "../test-utils";
import DeadlinePage from "./DeadlinePage";

vi.mock("../api/client", () => ({ api: vi.fn() }));
// Semester setup is F1 (another member's feature): only its wrapper role matters here.
vi.mock("./SemesterSetup", () => ({ default: ({ children }) => children }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

const NOW = "2026-11-10T00:00:00Z";
const phase = (p, over = {}) => ({ phase: p, status: "not_set", mine: false, due_at: null, grace_days: 0, penalty_per_day: 0,
  due_date: null, due_time: "23:59", countdown_to: null, submission_status: null, ...over });
const timeline = (over = {}) => ({ now: NOW, can_edit: false, show_registration: false, semester_id: 1,
  milestones: [phase("P1"), phase("P2"), phase("P3")], ...over });

describe("DeadlinePage (F12)", () => {
  it("shows a phase whose deadline is not set", async () => {
    api.mockResolvedValue(timeline());
    renderPage(<DeadlinePage />);
    expect((await screen.findAllByText("The coordinator has not set this deadline yet.")).length).toBe(3);
  });

  it("shows the student's late days and penalty from the API", async () => {
    api.mockResolvedValue(timeline({ milestones: [phase("P1", {
      status: "grace", status_label: "Grace time", mine: true, due_at: "2026-11-08T17:59:00Z", grace_days: 3, penalty_per_day: 10,
      submission_status: "late", submitted_at: "2026-11-09T12:00:00Z", late_days: 2, penalty_percent: 20,
      submission_label: "2 late days · −20%", countdown_to: "2026-11-11T17:59:00Z", countdown_label: "Grace ends in",
    })] }));
    renderPage(<DeadlinePage />);
    expect(await screen.findByText("Your phase")).toBeTruthy();
    expect(screen.getAllByText("Grace time").length).toBe(2); // status badge and the grace field
    expect(screen.getByText("3 days")).toBeTruthy();
    expect(screen.getByText(/2 late days · −20%/)).toBeTruthy();
    expect(screen.getByText("10% per day")).toBeTruthy();
    // Counts down from the server's clock, not the browser's: 1 day 17:59 left at NOW.
    expect(screen.getByText("Grace ends in")).toBeTruthy();
    expect(screen.getByText(/^1 days 17 hrs 5[89] min/)).toBeTruthy();
  });

  it("shows an on-time submission", async () => {
    api.mockResolvedValue(timeline({ milestones: [phase("P2", {
      status: "open", mine: true, due_at: "2026-11-20T17:59:00Z", submission_status: "on_time", submission_label: "On time", submitted_at: "2026-11-09T12:00:00Z",
    })] }));
    renderPage(<DeadlinePage />);
    expect(await screen.findByText(/On time/)).toBeTruthy();
  });

  it("shows a load error", async () => {
    api.mockRejectedValue(new Error("Service unavailable."));
    renderPage(<DeadlinePage />);
    expect((await screen.findByRole("alert")).textContent).toContain("Service unavailable.");
  });

  it("lets the coordinator save a phase's due date, grace time and penalty", async () => {
    const data = timeline({ can_edit: true, semesters: [{ id: 1, name: "Fall 2026" }], current_semester_id: 1,
      max_grace_days: 7, max_penalty_per_day: 100, milestones: [phase("P1")] });
    api.mockResolvedValue(data);
    renderPage(<DeadlinePage />, { role: "coordinator" });
    const save = await screen.findByRole("button", { name: "Save P1" });
    const form = save.closest("form");
    fireEvent.change(form.querySelector("[name=due_date]"), { target: { value: "2026-12-20" } });
    fireEvent.change(form.querySelector("[name=grace_days]"), { target: { value: "2" } });
    fireEvent.change(form.querySelector("[name=penalty_per_day]"), { target: { value: "10" } });
    fireEvent.submit(form);
    await waitFor(() => expect(api).toHaveBeenCalledWith("/milestones/P1", { method: "PUT", body: {
      due_local: "2026-12-20T23:59", grace_days: 2, penalty_per_day: 10, semester_id: 1,
    } }));
    expect((await screen.findByRole("status")).textContent).toContain("P1 deadline saved.");
  });
});
