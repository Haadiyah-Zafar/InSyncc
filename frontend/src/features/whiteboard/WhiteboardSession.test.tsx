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

it("edits notes on the board, cancels drafts and undoes a saved edit", async () => {
  const user = setup();
  await user.click(screen.getByRole("button", { name: "Start session →" }));
  await user.click(screen.getByRole("button", { name: "01 · The tree rule" }));
  await user.click(
    screen.getByRole("button", { name: "Edit note 1 on board" }),
  );
  const board = screen.getByRole("region", { name: "Scrollable whiteboard" });
  const editor = within(board).getByRole("textbox", {
    name: "Edit selected note",
  });
  expect(editor).toHaveFocus();
  await user.clear(editor);
  await user.type(editor, "My inline reasoning");
  await user.keyboard("{Control>}{Enter}{/Control}");
  expect(within(board).getByText("My inline reasoning")).toBeVisible();
  await user.click(
    screen.getByRole("button", { name: "Edit note 1 on board" }),
  );
  await user.clear(
    within(board).getByRole("textbox", { name: "Edit selected note" }),
  );
  await user.type(
    within(board).getByRole("textbox", { name: "Edit selected note" }),
    "Discard this",
  );
  await user.keyboard("{Escape}");
  expect(within(board).getByText("My inline reasoning")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Undo" }));
  expect(
    within(board).queryByText("My inline reasoning"),
  ).not.toBeInTheDocument();
  expect(within(board).getByText(/Start at the root/)).toBeVisible();
});

it("retains check-question drafts and records practice answers in local history", async () => {
  const user = setup();
  await user.click(screen.getByRole("button", { name: "Start session →" }));
  expect(
    screen.getByRole("button", { name: "Check understanding" }),
  ).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Session history" }));
  expect(screen.getByText(/No practice answers yet/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Close lesson review" }));
  await user.click(screen.getByRole("button", { name: "01 · The tree rule" }));
  await user.click(screen.getByRole("button", { name: "Check understanding" }));
  const answer = screen.getByRole("textbox", { name: "Your reasoning" });
  expect(
    screen.getByRole("button", { name: "Submit practice answer" }),
  ).toBeDisabled();
  await user.type(answer, "40 is less than 50 and greater than 30.");
  await user.click(screen.getByRole("button", { name: "Close lesson review" }));
  await user.click(screen.getByRole("button", { name: "Check understanding" }));
  expect(screen.getByRole("textbox", { name: "Your reasoning" })).toHaveValue(
    "40 is less than 50 and greater than 30.",
  );
  await user.click(
    screen.getByRole("button", { name: "Submit practice answer" }),
  );
  expect(screen.getByText(/Answer recorded locally/)).toBeVisible();
  expect(
    screen.getByRole("button", { name: "Submit practice answer" }),
  ).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Session history" }));
  const history = screen.getByRole("region", {
    name: "Session answer history",
  });
  expect(
    within(history).getByText("40 is less than 50 and greater than 30."),
  ).toBeVisible();
  expect(within(history).getByText("Awaiting Tutor assessment")).toBeVisible();
});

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
