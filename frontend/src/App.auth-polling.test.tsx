import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";

import { App } from "./App";

const caregiver = {
  id: "f34807e0-a432-47ab-8b33-263c74ef0139",
  username_display: "alex",
  display_name: "Alex",
  role: "owner",
  is_active: true,
  identity_erased_at: null,
};

function renderApp() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function mockAuthApi(initialSetupRequired = false) {
  let authenticated = false;
  let setupRequired = initialSetupRequired;
  const calls: Array<{ path: string; method: string; body?: Record<string, unknown> }> = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(String(input), window.location.origin).pathname.replace("/api/v1", "");
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) as Record<string, unknown> : undefined;
    calls.push({ path, method, body });
    const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), {
      status,
      headers: { "Content-Type": "application/json" },
    });

    if (path === "/health/compatibility") return json({ status: "ready", api_contract_version: 1 });
    if (path === "/setup" && method === "GET") return json({ setup_required: setupRequired });
    if (path === "/setup" && method === "POST") {
      setupRequired = false;
      authenticated = true;
      return json({ caregiver });
    }
    if (path === "/sessions/current" && method === "GET") {
      return authenticated ? json(caregiver) : json({ detail: "unauthorized" }, 401);
    }
    if (path === "/sessions" && method === "POST") {
      authenticated = true;
      return json({ caregiver });
    }
    if (path === "/invitations/accept" && method === "POST") {
      authenticated = true;
      return json({ caregiver });
    }
    if (path === "/babies") return json([]);
    if (path === "/household") return json({
      id: "ddf6ba4b-0d29-48f1-9858-c28a092144ff",
      display_name: "Home",
      time_zone: "UTC",
      locale: "en",
      clock_format: "24h",
      measurement_system: "metric",
    });
    if (path === "/care-records/active-status") return json([]);
    return json({ detail: "not found" }, 404);
  }));
  return { calls, revoke: () => { authenticated = false; } };
}

async function waitAcrossTwoPollingWindows() {
  await act(async () => {
    await new Promise((resolve) => window.setTimeout(resolve, 10_500));
  });
}

async function expectAuthenticated() {
  expect(await screen.findByRole("heading", { name: "Who are we logging for?" })).toBeVisible();
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("unauthenticated session polling preserves login fields and nodes for two intervals", async () => {
  const { calls } = mockAuthApi();
  const originalUrl = window.location.href;
  renderApp();
  const username = await screen.findByRole("textbox", { name: "Username" });
  const password = screen.getByLabelText("Password");
  fireEvent.change(username, { target: { value: "alex" } });
  fireEvent.change(password, { target: { value: "correct horse battery" } });
  await new Promise((resolve) => window.setTimeout(resolve, 100));
  const initialSessionChecks = calls.filter(({ path }) => path === "/sessions/current").length;

  await waitAcrossTwoPollingWindows();

  expect(screen.getByLabelText("Username")).toBe(username);
  expect(screen.getByLabelText("Password")).toBe(password);
  expect((username as HTMLInputElement).value).toBe("alex");
  expect((password as HTMLInputElement).value).toBe("correct horse battery");
  expect(window.location.href).toBe(originalUrl);
  expect(calls.filter(({ path }) => path === "/sessions/current")).toHaveLength(initialSessionChecks);

  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await expectAuthenticated();
  expect(calls.some(({ path, method }) => path === "/sessions" && method === "POST")).toBe(true);
}, 30_000);

test("unauthenticated session polling preserves invitation mode and values for two intervals", async () => {
  const { calls } = mockAuthApi();
  renderApp();
  fireEvent.click(await screen.findByRole("button", { name: "I have an invitation code" }));
  const heading = screen.getByRole("heading", { name: "Use your invitation" });
  const token = screen.getByRole("textbox", { name: "Invitation code" });
  fireEvent.change(token, { target: { value: "abcdefghijklmnopqrstuvwx" } });
  const username = screen.getByRole("textbox", { name: "Username" });
  fireEvent.change(username, { target: { value: "new-caretaker" } });
  const displayName = screen.getByRole("textbox", { name: "Your name" });
  fireEvent.change(displayName, { target: { value: "New Caregiver" } });
  const password = screen.getByLabelText("Password");
  fireEvent.change(password, { target: { value: "a sufficiently long password" } });
  await new Promise((resolve) => window.setTimeout(resolve, 100));
  const initialSessionChecks = calls.filter(({ path }) => path === "/sessions/current").length;

  await waitAcrossTwoPollingWindows();

  expect(screen.getByRole("heading", { name: "Use your invitation" })).toBe(heading);
  expect(screen.getByRole("textbox", { name: "Invitation code" })).toBe(token);
  expect(screen.getByRole("textbox", { name: "Username" })).toBe(username);
  expect(screen.getByLabelText("Password")).toBe(password);
  expect((token as HTMLInputElement).value).toBe("abcdefghijklmnopqrstuvwx");
  expect((username as HTMLInputElement).value).toBe("new-caretaker");
  expect((displayName as HTMLInputElement).value).toBe("New Caregiver");
  expect((password as HTMLInputElement).value).toBe("a sufficiently long password");
  expect(calls.filter(({ path }) => path === "/sessions/current")).toHaveLength(initialSessionChecks);

  fireEvent.click(screen.getByRole("button", { name: "Join household" }));
  await expectAuthenticated();
  expect(calls.some(({ path, method }) => path === "/invitations/accept" && method === "POST")).toBe(true);
}, 30_000);

test("unauthenticated session polling preserves first-owner setup values for two intervals", async () => {
  const { calls } = mockAuthApi(true);
  renderApp();
  const setupToken = await screen.findByLabelText("Setup token");
  const username = screen.getByRole("textbox", { name: "Username" });
  const displayName = screen.getByRole("textbox", { name: "Your name" });
  const householdName = screen.getByRole("textbox", { name: "Household name" });
  const password = screen.getByLabelText("Password");
  fireEvent.change(setupToken, { target: { value: "a-valid-setup-token-long-enough" } });
  fireEvent.change(username, { target: { value: "first-owner" } });
  fireEvent.change(displayName, { target: { value: "First Owner" } });
  fireEvent.change(householdName, { target: { value: "The First Home" } });
  fireEvent.change(password, { target: { value: "a sufficiently long password" } });
  await new Promise((resolve) => window.setTimeout(resolve, 100));
  const initialSessionChecks = calls.filter(({ path }) => path === "/sessions/current").length;

  await waitAcrossTwoPollingWindows();

  expect(screen.getByLabelText("Setup token")).toBe(setupToken);
  expect(screen.getByRole("textbox", { name: "Username" })).toBe(username);
  expect(screen.getByRole("textbox", { name: "Your name" })).toBe(displayName);
  expect(screen.getByRole("textbox", { name: "Household name" })).toBe(householdName);
  expect(screen.getByLabelText("Password")).toBe(password);
  expect((setupToken as HTMLInputElement).value).toBe("a-valid-setup-token-long-enough");
  expect((username as HTMLInputElement).value).toBe("first-owner");
  expect((displayName as HTMLInputElement).value).toBe("First Owner");
  expect((householdName as HTMLInputElement).value).toBe("The First Home");
  expect((password as HTMLInputElement).value).toBe("a sufficiently long password");
  expect(calls.filter(({ path }) => path === "/sessions/current")).toHaveLength(initialSessionChecks);

  fireEvent.click(screen.getByRole("button", { name: "Create private household" }));
  await expectAuthenticated();
  expect(calls.some(({ path, method }) => path === "/setup" && method === "POST")).toBe(true);
}, 30_000);

test("authenticated session continues polling and revocation returns to login", async () => {
  const { calls, revoke } = mockAuthApi();
  renderApp();
  fireEvent.change(await screen.findByRole("textbox", { name: "Username" }), { target: { value: "alex" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "password" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await expectAuthenticated();

  await waitAcrossTwoPollingWindows();
  expect(calls.filter(({ path }) => path === "/sessions/current").length).toBeGreaterThanOrEqual(2);
  revoke();
  expect(await screen.findByRole("textbox", { name: "Username" }, { timeout: 7_000 })).toBeVisible();
}, 30_000);
