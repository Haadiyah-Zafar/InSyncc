import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { GroupingPreview } from "./GroupingPreview";

function memberNames(groupName: string) {
  const card = screen.getByRole("article", { name: groupName });
  return within(card)
    .getAllByRole("listitem")
    .map((item) => item.querySelector(".member-name")?.textContent);
}

it("shows the report example as two balanced groups", () => {
  render(<GroupingPreview />);
  expect(memberNames("Group 1")).toEqual([
    "Student A",
    "Student D",
    "Student E",
  ]);
  expect(memberNames("Group 2")).toEqual([
    "Student B",
    "Student C",
    "Student F",
  ]);
  const strategy = screen.getByRole("group", { name: "Strategy" });
  expect(
    within(strategy).getByRole("button", { name: "Balanced" }),
  ).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText("0.003")).toBeVisible();
  expect(screen.getByText(/Status:/)).toHaveTextContent("Proposed");
});

it("switches class and strategy, and lists students with no data", async () => {
  const user = userEvent.setup();
  render(<GroupingPreview />);
  await user.selectOptions(
    screen.getByLabelText("Sample class"),
    "Programming Fundamentals section (11 students)",
  );
  expect(screen.getAllByRole("article")).toHaveLength(4);
  expect(
    screen.getByRole("region", { name: "Needs teacher placement" }),
  ).toHaveTextContent("Daniyal");
  expect(memberNames("Group 1")).toEqual(["Ali", "Omar", "Zainab"]);

  await user.click(screen.getByRole("button", { name: "Strength-based" }));
  expect(memberNames("Group 1")).toEqual(["Ali", "Fatima", "Ayesha"]);
  expect(screen.getByText("14")).toBeVisible();

  await user.selectOptions(screen.getByLabelText("Maximum group size"), "5");
  expect(screen.getAllByRole("article")).toHaveLength(2);
});
