import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { QuizPreview } from "./QuizPreview";
import { SAMPLE_BANK } from "./samples";

function correctOption(prompt: string, code?: string) {
  const question = SAMPLE_BANK.find(
    (item) =>
      item.prompt === prompt && (code === undefined || item.code === code),
  );
  if (!question) throw new Error(`Unknown question: ${prompt}`);
  return question.options[question.answer];
}

function currentQuestion() {
  const heading = screen.getByRole("heading", { level: 2, name: /\?$/ });
  const code = heading.parentElement?.querySelector("pre")?.textContent;
  return correctOption(heading.textContent ?? "", code ?? undefined);
}

it("starts at Medium with no score and moves up after two correct answers", async () => {
  const user = userEvent.setup();
  render(<QuizPreview />);
  const panel = screen.getByRole("complementary");
  expect(
    within(panel).getByText("Medium", { selector: "strong" }),
  ).toBeVisible();
  expect(within(panel).getAllByText("No answers yet")).toHaveLength(2);

  const submit = screen.getByRole("button", { name: "Submit answer" });
  expect(submit).toBeDisabled();
  for (let i = 0; i < 2; i += 1) {
    await user.click(screen.getByRole("radio", { name: currentQuestion() }));
    await user.click(screen.getByRole("button", { name: "Submit answer" }));
    expect(screen.getByRole("status")).toHaveTextContent("Correct.");
    await user.click(screen.getByRole("button", { name: "Next question" }));
  }
  expect(within(panel).getByText("Hard", { selector: "strong" })).toBeVisible();
  expect(within(panel).getByText(/2\/2 · 100%/)).toBeVisible();
  expect(within(panel).getByText(/4\/4 · 100%/)).toBeVisible();
});

it("shows the right answer and the rule after a wrong answer", async () => {
  const user = userEvent.setup();
  render(<QuizPreview />);
  const right = currentQuestion();
  const wrong = screen
    .getAllByRole("radio")
    .find((radio) => radio.closest("label")?.textContent !== right);
  await user.click(wrong!);
  await user.click(screen.getByRole("button", { name: "Submit answer" }));
  expect(screen.getByRole("status")).toHaveTextContent(
    `Not quite. The right answer is ${right}`,
  );
  expect(screen.getByRole("status")).toHaveTextContent(/1 of 2/);
  expect(screen.getByRole("radio", { name: right })).toBeDisabled();
});

it("steps through the report example to the report's numbers", async () => {
  const user = userEvent.setup();
  render(<QuizPreview />);
  await user.click(screen.getByRole("button", { name: "Report example" }));
  for (let i = 0; i < 6; i += 1)
    await user.click(screen.getByRole("button", { name: /^Answer \d/ }));
  expect(screen.getByRole("status")).toHaveTextContent(
    "raw 3/6 (50%), weighted 6/14 (43%), final level Medium, Concept B weak",
  );
  const panel = screen.getByRole("complementary");
  expect(within(panel).getByText("3/6 · 50%")).toBeVisible();
  expect(within(panel).getByText("6/14 · 43%")).toBeVisible();
  expect(
    within(panel).getByText("Concept B", { selector: "li" }),
  ).toBeVisible();
  expect(
    screen.getByRole("button", { name: "All six answered" }),
  ).toBeDisabled();

  await user.click(screen.getByRole("button", { name: "Reset" }));
  expect(within(panel).getAllByText("No answers yet")).toHaveLength(2);
});
