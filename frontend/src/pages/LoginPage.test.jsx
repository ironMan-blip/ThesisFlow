import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, login } from "../api/client";
import LoginPage from "./LoginPage";

vi.mock("../api/client", () => ({ api: vi.fn(), login: vi.fn() }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

const show = () => render(
  <MemoryRouter initialEntries={["/login"]}>
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<p>Dashboard</p>} />
    </Routes>
  </MemoryRouter>,
);
const fill = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

const OPTIONS = { verify_minutes: 30, min_password: 8, max_password: 128, password_hint: "8 to 128 characters", max_initials: 10, id_digits: 8, code_digits: 6,
  roles: [{ role: "student", email_domain: "g.bracu.ac.bd", needs_initials: false }, { role: "faculty", email_domain: "bracu.ac.bd", needs_initials: true }] };

describe("LoginPage (auth)", () => {
  beforeEach(() => api.mockResolvedValue(OPTIONS)); // the page always loads the form rules first
  it("resets a forgotten password with the emailed code, then asks to log in", async () => {
    api.mockResolvedValueOnce(OPTIONS).mockResolvedValueOnce(undefined).mockResolvedValueOnce(undefined);
    show();
    fireEvent.click(screen.getByRole("button", { name: "Forgot password?" }));
    fill("ID number", "10000001");
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/auth/password-reset", { method: "POST", body: { id_number: "10000001" } }));
    fill("Verification code", "123456");
    fill("New password", "Secret-Pass2");
    fireEvent.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByText("Password changed. Log in with your new password.")).toBeTruthy();
    expect(api).toHaveBeenCalledWith("/auth/password-reset/confirm",
      { method: "POST", body: { id_number: "10000001", code: "123456", new_password: "Secret-Pass2" } });
    expect(screen.getByRole("button", { name: "Log in" })).toBeTruthy();
  });

  it("logs in with ID number and password, then opens the dashboard", async () => {
    login.mockResolvedValue();
    show();
    fill("ID number", "10000001");
    fill("Password", "Secret-Pass1");
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByText("Dashboard")).toBeTruthy();
    expect(login).toHaveBeenCalledWith("10000001", "Secret-Pass1");
  });

  it("shows the API's reason when login fails", async () => {
    login.mockRejectedValue(new Error("Wrong ID number or password"));
    show();
    fill("ID number", "10000001");
    fill("Password", "Secret-Pass1");
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Wrong ID number or password");
  });

  it("registers with the rules from the API, verifies the emailed code and logs straight in", async () => {
    api.mockResolvedValueOnce(OPTIONS).mockResolvedValueOnce({ approved: false }).mockResolvedValueOnce({ approved: true });
    login.mockResolvedValue();
    show();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByPlaceholderText("you@g.bracu.ac.bd")).toBeTruthy();
    expect(screen.queryByLabelText("Initials")).toBeNull(); // students give no initials

    fill("Full name", "Test Student");
    fill("Email", "t@g.bracu.ac.bd");
    fill("ID number", "10000002");
    fill("Password", "Secret-Pass1");
    fireEvent.submit(screen.getByLabelText("Full name").closest("form"));
    await waitFor(() => expect(api).toHaveBeenLastCalledWith("/auth/register", { method: "POST", body: {
      email: "t@g.bracu.ac.bd", id_number: "10000002", password: "Secret-Pass1", full_name: "Test Student", role: "student", initials: "",
    } }));
    expect((await screen.findByRole("status")).textContent).toContain("emailed a 6-digit code to t@g.bracu.ac.bd");

    fill("Verification code", "123456");
    fireEvent.click(screen.getByRole("button", { name: "Verify email" }));
    await waitFor(() => expect(api).toHaveBeenLastCalledWith("/auth/verify-email", { method: "POST", body: {
      id_number: "10000002", password: "Secret-Pass1", code: "123456",
    } }));
    expect(await screen.findByText("Dashboard")).toBeTruthy();
    expect(login).toHaveBeenCalledWith("10000002", "Secret-Pass1");
  });

  it("asks for the code when an unverified sign-up logs in, and can send a new one", async () => {
    login.mockRejectedValue(Object.assign(new Error("Verify your email first: enter the code we sent to t@g.bracu.ac.bd."), { reason: "verify_email" }));
    api.mockResolvedValueOnce(OPTIONS).mockResolvedValue(null);
    show();
    fill("ID number", "10000001");
    fill("Password", "Secret-Pass1");
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect((await screen.findByRole("status")).textContent).toContain("enter the code we sent");
    expect(screen.getByLabelText("Verification code")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Send a new code" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/auth/verify-email/resend", { method: "POST", body: {
      id_number: "10000001", password: "Secret-Pass1",
    } }));
  });

  it("asks faculty for their initials", async () => {
    api.mockResolvedValue(OPTIONS);
    show();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    fireEvent.click(await screen.findByLabelText("faculty"));
    expect(screen.getByLabelText("Initials")).toBeTruthy();
    expect(screen.getByPlaceholderText("you@bracu.ac.bd")).toBeTruthy();
  });
});
