import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import App from "../App";
import { AuthProvider } from "../auth/AuthContext";
import "../i18n";

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const me = {
  id: "1", username: "ana", full_name: "Ana Test", language: "ro", mfa_enabled: false,
  must_change_password: false, roles: ["driver"], permissions: ["transport.read"],
};

describe("login flow", () => {
  it("shows the Romanian login form and signs in", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(401, { code: "not_authenticated" })) // initial refresh
      .mockResolvedValueOnce(json(200, { access_token: "t", mfa_required: false, user: me }));
    render(<MemoryRouter><AuthProvider><App /></AuthProvider></MemoryRouter>);
    await screen.findByText("Intră");
    fireEvent.change(screen.getByLabelText("Utilizator"), { target: { value: "ana" } });
    fireEvent.change(screen.getByLabelText("Parolă"), { target: { value: "Parola-123x" } });
    fireEvent.click(screen.getByText("Intră"));
    await screen.findByText("Bună, Ana Test");
    // Driver has no admin permissions -> no admin navigation
    expect(screen.queryByText("Utilizatori")).toBeNull();
  });

  it("asks for an MFA code when required", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(401, {}))
      .mockResolvedValueOnce(json(200, { access_token: null, mfa_required: true, mfa_token: "m" }));
    render(<MemoryRouter><AuthProvider><App /></AuthProvider></MemoryRouter>);
    await screen.findByText("Intră");
    fireEvent.change(screen.getByLabelText("Utilizator"), { target: { value: "ana" } });
    fireEvent.change(screen.getByLabelText("Parolă"), { target: { value: "x" } });
    fireEvent.click(screen.getByText("Intră"));
    await waitFor(() => expect(screen.getByLabelText("Cod")).toBeTruthy());
  });

  it("shows a translated error for wrong credentials", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(401, {}))
      .mockResolvedValueOnce(json(401, { code: "invalid_credentials" }));
    render(<MemoryRouter><AuthProvider><App /></AuthProvider></MemoryRouter>);
    await screen.findByText("Intră");
    fireEvent.change(screen.getByLabelText("Utilizator"), { target: { value: "ana" } });
    fireEvent.change(screen.getByLabelText("Parolă"), { target: { value: "x" } });
    fireEvent.click(screen.getByText("Intră"));
    await screen.findByText("Utilizator sau parolă greșită.");
  });

  it("forces a password change for temporary passwords", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      json(200, { access_token: "t", user: { ...me, must_change_password: true } }),
    );
    render(<MemoryRouter><AuthProvider><App /></AuthProvider></MemoryRouter>);
    await screen.findByText("Pentru siguranță, schimbă parola temporară înainte de a continua.");
  });
});
