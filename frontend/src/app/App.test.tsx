import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";

afterEach(() => vi.unstubAllGlobals());
it("shows honest unauthenticated content and recovers from unknown routes", async () => {
  const user = userEvent.setup();
  render(
    <MemoryRouter initialEntries={["/student/private"]}>
      <App />
    </MemoryRouter>,
  );
  expect(
    screen.getByRole("heading", { name: "Page not found" }),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("link", { name: "Return home" }));
  expect(screen.getByText(/Learning activities are not/)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: /sign in/i }),
  ).not.toBeInTheDocument();
  expect(screen.getByRole("main")).toHaveFocus();
});
it("renders loading, failure, retry, and actual ready states", async () => {
  const user = userEvent.setup();
  const fetcher = vi
    .fn()
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "ready",
          scope: "application",
          checks: { application: "ready" },
        }),
      ),
    );
  vi.stubGlobal("fetch", fetcher);
  render(
    <MemoryRouter initialEntries={["/status"]}>
      <App />
    </MemoryRouter>,
  );
  expect(screen.getByRole("status")).toHaveTextContent("Checking");
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach");
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(
    await screen.findByRole("heading", { name: "Application ready" }),
  ).toBeInTheDocument();
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
});

it("keeps every preview page reachable from the navigation and its route", async () => {
  const user = userEvent.setup();
  render(
    <MemoryRouter initialEntries={["/"]}>
      <App />
    </MemoryRouter>,
  );
  const nav = screen.getByRole("navigation", { name: "Main" });
  for (const name of [
    "Whiteboard preview",
    "Quiz preview",
    "Grouping preview",
    "Progress preview",
  ]) {
    expect(nav).toContainElement(screen.getByRole("link", { name }));
  }
  await user.click(screen.getByRole("link", { name: "Quiz preview" }));
  expect(document.title).toBe("Quiz preview | InSync");
  await user.click(screen.getByRole("link", { name: "Grouping preview" }));
  expect(document.title).toBe("Grouping preview | InSync");
  await user.click(screen.getByRole("link", { name: "Progress preview" }));
  expect(document.title).toBe("Progress preview | InSync");
});
