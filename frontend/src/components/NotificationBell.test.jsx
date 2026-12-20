import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import NotificationBell from "./NotificationBell";

vi.mock("../api/client", () => ({ api: vi.fn() }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

const item = (over = {}) => ({ id: 1, title: "P1 is due in 3 days", body: "Not submitted yet.", link: "/proposal", created_at: "2026-11-02T10:00:00Z", read: false, ...over });
const show = (data, refresh = vi.fn(), setData = vi.fn()) =>
  render(<MemoryRouter><NotificationBell inbox={{ data, setData, refresh }} /></MemoryRouter>);

describe("NotificationBell (F14)", () => {
  it("shows the unread count and the list", () => {
    show({ unread: 1, badge: 1, waiting_total: 0, waiting: {}, items: [item(), item({ id: 2, title: "Old one", read: true })], email_notifications: true });
    fireEvent.click(screen.getByLabelText("Notifications, 1 unread"));
    expect(screen.getByText("P1 is due in 3 days")).toBeTruthy();
    expect(screen.getByText("Old one")).toBeTruthy();
  });

  it("marks an alert read when opened, taking the fresh inbox from the reply", async () => {
    const refresh = vi.fn();
    const setData = vi.fn();
    const next = { unread: 0, badge: 0, waiting_total: 0, waiting: {}, items: [item({ read: true })], email_notifications: true };
    api.mockResolvedValue(next);
    show({ unread: 1, badge: 1, waiting_total: 0, waiting: {}, items: [item()], email_notifications: true }, refresh, setData);
    fireEvent.click(screen.getByLabelText("Notifications, 1 unread"));
    fireEvent.click(screen.getByText("P1 is due in 3 days"));
    await waitFor(() => expect(setData).toHaveBeenCalledWith(next));
    expect(api).toHaveBeenCalledWith("/notifications/1/read", { method: "POST", body: undefined });
    expect(refresh).not.toHaveBeenCalled();
  });

  it("saves the email setting", async () => {
    const setData = vi.fn();
    const next = { unread: 0, badge: 0, waiting_total: 0, waiting: {}, items: [], email_notifications: false };
    api.mockResolvedValue(next);
    show({ unread: 0, badge: 0, waiting_total: 0, waiting: {}, items: [], email_notifications: true }, vi.fn(), setData);
    fireEvent.click(screen.getByLabelText("Notifications"));
    expect(screen.getByText("You're all caught up.")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Email me these too"));
    await waitFor(() => expect(setData).toHaveBeenCalledWith(next));
    expect(api).toHaveBeenCalledWith("/notifications/settings", { method: "PUT", body: { email_notifications: false } });
  });

  it("keeps open work in the badge and a waiting list, even with every alert read", () => {
    show({ unread: 0, badge: 2, waiting_total: 2, items: [item({ read: true })], email_notifications: true, waiting: { deletion_requests: 2 } });
    const bell = screen.getByLabelText("Notifications, 2 waiting for you");
    expect(bell.textContent).toContain("2");
    fireEvent.click(bell);
    expect(screen.getByText("Waiting for you")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Deletion requests\s*2/ })).toBeTruthy();
  });
});
