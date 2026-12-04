import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import * as Y from "yjs";
import { SharedEditorProof } from "./SharedEditorProof";
import { applyTextChange } from "./textDiff";

describe("applyTextChange", () => {
  const cases: Array<[string, string]> = [
    ["", "hello"],
    ["hello", ""],
    ["print('hi')", "print('hi!')"],
    ["abc", "axc"],
    ["one\ntwo", "one\nTWO\nthree"],
    ["aaaa", "aa"],
    ["x", "💡x"],
  ];

  it.each(cases)("turns %j into %j in the shared text", (previous, next) => {
    const doc = new Y.Doc();
    const ytext = doc.getText("code");
    ytext.insert(0, previous);
    applyTextChange(ytext, previous, next);
    expect(ytext.toString()).toBe(next);
  });

  it("does nothing when the text is unchanged", () => {
    const doc = new Y.Doc();
    const ytext = doc.getText("code");
    ytext.insert(0, "same");
    let updates = 0;
    doc.on("update", () => updates++);
    applyTextChange(ytext, "same", "same");
    expect(updates).toBe(0);
  });

  it("refuses a Y.Text that is not part of a document", () => {
    const orphan = new Y.Text();
    expect(() => applyTextChange(orphan, "", "x")).toThrow(/Y\.Doc/);
  });
});

describe("SharedEditorProof join form", () => {
  it("asks for a name before any connection is opened", () => {
    render(<SharedEditorProof />);
    expect(
      screen.getByRole("heading", {
        name: /shared editing with server-enforced control/i,
      }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/your name/i)).toBeInTheDocument();
  });

  it("rejects a name with spaces or symbols", async () => {
    const user = userEvent.setup();
    render(<SharedEditorProof />);
    await user.type(screen.getByLabelText(/your name/i), "bad name!");
    await user.click(screen.getByRole("button", { name: "Join" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/letters, digits/i);
  });
});
