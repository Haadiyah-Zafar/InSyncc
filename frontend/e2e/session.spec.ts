import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/whiteboard");
  await page.getByRole("button", { name: "Start session →" }).click();
});

test("session selection requires approval and pen strokes do not request tutoring", async ({
  page,
}) => {
  const board = page.getByRole("region", { name: "Scrollable whiteboard" });
  await expect(board.getByRole("article")).toHaveCount(0);
  await page.getByRole("button", { name: "01 · The tree rule" }).click();
  await expect(board.getByRole("article")).toHaveCount(4);
  await page.getByRole("button", { name: "Ask + circle" }).click();
  const box = await board.locator('[data-object-id="left-30"]').boundingBox();
  if (!box) throw new Error("Lesson node must be visible");
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  await page.mouse.move(cx + 65, cy);
  await page.mouse.down();
  for (let step = 1; step <= 48; step++) {
    const angle = (step * Math.PI) / 24;
    await page.mouse.move(cx + 65 * Math.cos(angle), cy + 65 * Math.sin(angle));
  }
  await page.mouse.up();
  await expect(
    page.getByRole("button", { name: "Approve addition" }),
  ).toBeVisible();
  await expect(board.getByRole("article")).toHaveCount(4);
  await page.getByRole("button", { name: "Approve addition" }).click();
  await expect(board.getByRole("article")).toHaveCount(5);
  await page.getByRole("button", { name: "Close tutor" }).click();
  await page.getByRole("button", { name: "Pen", exact: true }).click();
  const bounds = await board.boundingBox();
  if (!bounds) throw new Error("Board must be visible");
  await page.mouse.move(bounds.x + 450, bounds.y + 90);
  await page.mouse.down();
  for (let step = 1; step <= 12; step++) {
    await page.mouse.move(bounds.x + 450 + step * 5, bounds.y + 90 + step * 3);
  }
  await page.mouse.up();
  await expect(board.getByRole("article")).toHaveCount(6);
  await expect(page.getByRole("button", { name: "Open tutor" })).toBeVisible();
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(board.getByRole("article")).toHaveCount(5);
  await page.getByRole("button", { name: "Zoom out" }).click();
  await expect(page.getByRole("status", { name: "Zoom level" })).toHaveText(
    "75%",
  );
});

test("topic work and conversation survive navigation, exit and resume", async ({
  page,
}) => {
  await page.getByRole("button", { name: "01 · The tree rule" }).click();
  await page.getByRole("button", { name: "+ Note", exact: true }).click();
  await page.getByLabel("Edit selected note").fill("My saved topic reasoning");
  await page.getByRole("button", { name: "Save object" }).click();
  await page.getByRole("button", { name: "Open tutor" }).click();
  await page
    .getByRole("textbox", { name: /What feels unclear/ })
    .fill("My follow-up question");
  await page.getByRole("button", { name: "Close tutor" }).click();
  await page.getByRole("button", { name: "Next topic →" }).click();
  await page.getByRole("button", { name: "← Previous topic" }).click();
  await expect(
    page.getByText("My saved topic reasoning", { exact: true }).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "← Exit" }).click();
  await page.getByRole("button", { name: "Resume session →" }).click();
  await page.getByRole("button", { name: "Open tutor" }).click();
  await expect(
    page.getByRole("textbox", { name: /What feels unclear/ }),
  ).toHaveValue("My follow-up question");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Open tutor" })).toBeFocused();
});
