import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { ProgressPreview } from "./ProgressPreview";

it("shows the analysis and lets the teacher approve or dismiss", async () => {
  const user = userEvent.setup();
  render(<ProgressPreview />);
  expect(screen.getByRole("button", { name: "Ali" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByText(/Sample learners on the Loops topic/)).toBeVisible();
  expect(screen.getByText("3/6 = 0.50")).toBeVisible();

  const panel = screen.getByRole("region", { name: "Recommendations for Ali" });
  const cards = within(panel).getAllByRole("listitem");
  expect(cards).toHaveLength(2);
  expect(cards[0]).toHaveTextContent("Revise with additional explanation");
  expect(cards[0]).toHaveTextContent("High priority");
  expect(cards[1]).toHaveTextContent("More advanced practice");

  await user.click(within(cards[0]).getByRole("button", { name: "Approve" }));
  expect(within(cards[0]).getByRole("status")).toHaveTextContent(
    "goes to the Tutor Agent",
  );
  await user.click(within(cards[1]).getByRole("button", { name: "Dismiss" }));
  expect(within(cards[1]).getByRole("status")).toHaveTextContent(
    "No learning activity",
  );
});

it("steps through a learner's history", async () => {
  const user = userEvent.setup();
  render(<ProgressPreview />);
  await user.click(screen.getByRole("button", { name: "Hina" }));
  expect(screen.getByText("Showing 5 of 5 events")).toBeVisible();
  expect(
    screen.getAllByText(/Declined in two quizzes in a row/).length,
  ).toBeGreaterThan(0);

  await user.click(screen.getByRole("button", { name: "Start" }));
  expect(screen.getByText("Showing 0 of 5 events")).toBeVisible();
  expect(screen.getAllByText("Not assessed yet")).toHaveLength(2);
  expect(
    screen.getByText(/No recommendation. There is not enough evidence/),
  ).toBeVisible();
  expect(
    screen.getByRole("region", { name: "Class-level recommendations" }),
  ).toHaveTextContent("Ali; Daniyal; Hina");

  await user.click(screen.getByRole("button", { name: "Next event" }));
  expect(screen.getByText("Showing 1 of 5 events")).toBeVisible();
  expect(screen.getAllByText("Strong")).toHaveLength(2);
});
