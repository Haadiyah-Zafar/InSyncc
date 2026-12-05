import { expect, test, type Locator, type Page } from "@playwright/test";

// Issue #20: two real browser windows, each running the page's Yjs providers, against the real
// development backend (Redis and the proof routes must be running; see playwright.config.ts).

async function join(page: Page, name: string, teacher: boolean) {
  await page.goto("/shared-editor-proof");
  await page.getByLabel("Your name").fill(name);
  if (teacher) await page.getByLabel(/join as a teacher/i).check();
  await page.getByRole("button", { name: "Join" }).click();
  await expect(page.getByRole("status")).toHaveText(
    "Connected to the control channel.",
  );
}

function surface(page: Page, name: string): Locator {
  return page.getByRole("region", { name });
}

function editor(page: Page): Locator {
  return surface(page, "Shared Python editor").getByLabel("Document text");
}

test("two windows share the Python editor under server-enforced control", async ({
  browser,
}) => {
  const teacherWindow = await browser.newContext();
  const studentWindow = await browser.newContext();
  const teacher = await teacherWindow.newPage();
  const student = await studentWindow.newPage();
  await join(teacher, "teacher1", true);
  await join(student, "student1", false);
  const teacherEditor = editor(teacher);
  const studentEditor = editor(student);

  // Nobody holds control yet, so neither window can edit.
  await expect(teacherEditor).toBeEditable({ editable: false });
  await expect(studentEditor).toBeEditable({ editable: false });

  // The teacher takes control, types, and the student's window converges through Yjs.
  await surface(teacher, "Shared Python editor")
    .getByRole("button", { name: "Request control" })
    .click();
  await expect(surface(student, "Shared Python editor")).toContainText(
    "Holder: teacher1",
  );
  await teacherEditor.fill("print('hello')");
  await expect(studentEditor).toHaveValue("print('hello')");
  await expect(studentEditor).toBeEditable({ editable: false });

  // The teacher passes control to the student; the student's edits reach the teacher.
  await surface(teacher, "Shared Python editor")
    .getByLabel("Pass control to")
    .fill("student1");
  await surface(teacher, "Shared Python editor")
    .getByRole("button", { name: "Pass control" })
    .click();
  await expect(studentEditor).toBeEditable();
  await studentEditor.fill("print('hello')\nprint('student')");
  await expect(teacherEditor).toHaveValue("print('hello')\nprint('student')");

  // The teacher is no longer the holder. Force a write from that window, as a tampered client would.
  // The server refuses it, the window reports it, and the window rebuilds from the shared document.
  await teacherEditor.evaluate((element) => {
    const textarea = element as HTMLTextAreaElement;
    const setValue = Object.getOwnPropertyDescriptor(
      HTMLTextAreaElement.prototype,
      "value",
    )?.set;
    setValue?.call(textarea, `${textarea.value} BAD`);
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await expect(teacher.getByRole("alert")).toContainText(
    "Your edit was not saved",
  );
  await expect(teacherEditor).toHaveValue("print('hello')\nprint('student')");
  await expect(studentEditor).toHaveValue("print('hello')\nprint('student')");

  // Disconnect releases control (P0-06 H1): the student's window closes, and the teacher sees nobody holding it.
  await student.reload();
  await expect(surface(teacher, "Shared Python editor")).toContainText(
    "Holder: nobody",
  );

  // The teacher can always take control.
  await surface(teacher, "Shared Python editor")
    .getByRole("button", { name: "Take control as teacher" })
    .click();
  await expect(surface(teacher, "Shared Python editor")).toContainText(
    "Holder: teacher1",
  );
  await expect(teacherEditor).toBeEditable();
  await teacherEditor.fill(
    "print('hello')\nprint('student')\nprint('teacher again')",
  );

  // The student rejoins after a reload: the window rebuilds from the saved shared document.
  await join(student, "student1", false);
  await expect(editor(student)).toHaveValue(
    "print('hello')\nprint('student')\nprint('teacher again')",
  );

  await teacherWindow.close();
  await studentWindow.close();
});
