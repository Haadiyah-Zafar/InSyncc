import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";
import { WhiteboardSession } from "./WhiteboardSession";

function setup() {
  render(
    <MemoryRouter>
      <WhiteboardSession />
    </MemoryRouter>,
  );
  return userEvent.setup();
}

it("starts with a blank focused board and preserves topic work when navigating and resuming", async () => {
  const user = setup();
  expect(screen.getByLabelText("Workspace navigation")).toBeVisible();
  expect(
    screen.queryByRole("region", { name: "Scrollable whiteboard" }),
  ).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Start session →" }));
  expect(
    screen.queryByLabelText("Workspace navigation"),
  ).not.toBeInTheDocument();
  expect(
    within(
      screen.getByRole("region", { name: "Scrollable whiteboard" }),
    ).queryAllByRole("article"),
  ).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "01 · The tree rule" }));
  await user.click(screen.getByRole("button", { name: "+ Note" }));
  const edit = screen.getByLabelText("Edit selected note");
  await user.clear(edit);
  await user.type(edit, "My reasoning stays with topic one");
  await user.click(screen.getByRole("button", { name: "Save object" }));
  await user.click(screen.getByRole("button", { name: "Next topic →" }));
  expect(
    screen.getByRole("heading", { name: "Follow one branch at a time." }),
  ).toBeVisible();
  await user.click(screen.getByRole("button", { name: "← Previous topic" }));
  expect(
    screen.getByText("My reasoning stays with topic one", {
      selector: ".object-text",
    }),
  ).toBeVisible();
  await user.click(screen.getByRole("button", { name: "← Exit" }));
  await user.click(screen.getByRole("button", { name: "Resume session →" }));
  expect(
    screen.getByText("My reasoning stays with topic one", {
      selector: ".object-text",
    }),
  ).toBeVisible();
});

it("keeps conversation and drafts when the tutor is closed and requires approval for selected help", async () => {
  const user = setup();
  await user.click(screen.getByRole("button", { name: "Start session →" }));
  await user.click(screen.getByRole("button", { name: "01 · The tree rule" }));
  await user.click(screen.getByRole("button", { name: "Open tutor" }));
  await user.type(
    screen.getByRole("textbox", { name: /What feels unclear/ }),
    "Can you explain this?",
  );
  await user.click(screen.getByRole("button", { name: "Close tutor" }));
  expect(screen.getByRole("button", { name: "Open tutor" })).toHaveFocus();
  await user.click(screen.getByRole("button", { name: "Open tutor" }));
  expect(
    screen.getByRole("textbox", { name: /What feels unclear/ }),
  ).toHaveValue("Can you explain this?");
  await user.click(screen.getByRole("button", { name: "Send question" }));
  expect(screen.getByText("Can you explain this?")).toBeVisible();
  await user.click(screen.getByRole("checkbox", { name: /Note 1:/ }));
  await user.click(
    screen.getByRole("button", { name: "Ask about selection (1)" }),
  );
  const board = screen.getByRole("region", { name: "Scrollable whiteboard" });
  expect(within(board).getAllByRole("article")).toHaveLength(4);
  await user.click(screen.getByRole("button", { name: "Approve addition" }));
  expect(within(board).getAllByRole("article")).toHaveLength(5);
  await user.click(screen.getByRole("button", { name: "02 · Find a value" }));
  expect(screen.queryByText("Can you explain this?")).not.toBeVisible();
  await user.click(screen.getByRole("button", { name: "01 · The tree rule" }));
  expect(screen.getByText("Can you explain this?")).toBeVisible();
});
