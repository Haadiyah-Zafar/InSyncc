import { expect, test, type Page } from "@playwright/test";
import { randomBytes } from "node:crypto";

// Issue #22, real-service check: the browser talks to the local Supabase Auth stack
// (`scripts/services.sh up`). Test accounts are created and deleted through the admin API with the
// service-role key, which is read from the environment and never printed.

const apiUrl = process.env.SUPABASE_API_URL ?? "http://127.0.0.1:54321";
const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY ?? "";

type Account = { id: string; email: string; password: string };
const created: Account[] = [];

async function adminRequest(method: string, path: string, body?: unknown) {
  const response = await fetch(`${apiUrl}/auth/v1${path}`, {
    method,
    headers: {
      apikey: serviceKey,
      Authorization: `Bearer ${serviceKey}`,
      "Content-Type": "application/json",
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok)
    throw new Error(
      `Auth admin ${method} ${path} failed with ${response.status}`,
    );
  return response.status === 204 ? null : response.json();
}

// A seeded teacher is created here the way the pilot does it (decision A1): service key, app_metadata.
async function seedAccount(role: "student" | "teacher"): Promise<Account> {
  const suffix = `${Date.now()}-${randomBytes(3).toString("hex")}`;
  const password = randomBytes(12).toString("hex");
  const email = `e2e-${role}-${suffix}@example.com`;
  const user = (await adminRequest("POST", "/admin/users", {
    email,
    password,
    email_confirm: true,
    app_metadata: { role },
    user_metadata: { display_name: `E2E ${role}` },
  })) as { id: string };
  const account = { id: user.id, email, password };
  created.push(account);
  return account;
}

async function signIn(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel(/^email/i).fill(email);
  await page.getByLabel(/^password/i).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test.beforeAll(() => {
  if (!serviceKey)
    throw new Error(
      "Start the local stack (scripts/services.sh up) so the Supabase keys are available.",
    );
});

test.afterAll(async () => {
  for (const account of created) {
    await adminRequest("DELETE", `/admin/users/${account.id}`).catch(
      () => undefined,
    );
  }
});

test("a student signs up, stays signed in after reload, signs out, and signs back in", async ({
  page,
}) => {
  const suffix = `${Date.now()}-${randomBytes(3).toString("hex")}`;
  const email = `e2e-signup-${suffix}@example.com`;
  const password = randomBytes(12).toString("hex");
  // Created by signup, so it is cleaned up here rather than through seedAccount.
  await page.goto("/signup");
  await page.getByLabel(/display name/i).fill("E2E Ada");
  await page.getByLabel(/^email/i).fill(email);
  await page.getByLabel(/^password/i).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(
    page.getByRole("heading", { name: "Welcome, E2E Ada" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Teacher area", exact: true }),
  ).toHaveCount(0);
  const users = (await adminRequest(
    "GET",
    "/admin/users?page=1&per_page=1000",
  )) as { users: { id: string; email: string }[] };
  const signedUp = users.users.find((user) => user.email === email);
  if (signedUp) created.push({ id: signedUp.id, email, password });

  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Welcome, E2E Ada" }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);

  await signIn(page, email, "not-the-password");
  await expect(page.getByRole("alert")).toHaveText(
    "Email or password is incorrect. Check them and try again.",
  );

  await signIn(page, email, password);
  await expect(
    page.getByRole("heading", { name: "Welcome, E2E Ada" }),
  ).toBeVisible();
});

test("a seeded teacher sees the teacher area; a student is refused it", async ({
  browser,
}) => {
  const teacher = await seedAccount("teacher");
  const student = await seedAccount("student");

  const teacherWindow = await browser.newContext();
  const teacherPage = await teacherWindow.newPage();
  await signIn(teacherPage, teacher.email, teacher.password);
  await expect(
    teacherPage.getByRole("link", { name: "Teacher area", exact: true }),
  ).toBeVisible();
  await teacherPage
    .getByRole("link", { name: "Teacher area", exact: true })
    .click();
  await expect(
    teacherPage.getByRole("heading", { name: "Teacher area" }),
  ).toBeVisible();
  await teacherWindow.close();

  const studentWindow = await browser.newContext();
  const studentPage = await studentWindow.newPage();
  await signIn(studentPage, student.email, student.password);
  await expect(
    studentPage.getByRole("heading", { name: /Welcome/ }),
  ).toBeVisible();
  await expect(
    studentPage.getByRole("link", { name: "Teacher area", exact: true }),
  ).toHaveCount(0);
  await studentPage.goto("/teacher-area");
  await expect(studentPage.getByRole("alert")).toContainText(
    "Your account does not have teacher access.",
  );
  await studentWindow.close();
});

test("a reset request gives the same answer for an unknown address", async ({
  page,
}) => {
  await page.goto("/reset-password");
  await page.getByLabel(/^email/i).fill(`nobody-${Date.now()}@example.com`);
  await page.getByRole("button", { name: "Send reset link" }).click();
  await expect(page.getByRole("status")).toHaveText(
    "If an account exists for that email, a reset link is on its way.",
  );
});

// Reads the reset email from the local mail catcher (Mailpit) and returns the Supabase recovery link.
async function recoveryLinkFor(email: string): Promise<string> {
  const mailpit = process.env.SUPABASE_MAILPIT_URL ?? "http://127.0.0.1:54324";
  let link: string | null = null;
  await expect
    .poll(
      async () => {
        const list = (await (
          await fetch(`${mailpit}/api/v1/messages`)
        ).json()) as {
          messages: { ID: string; To: { Address: string }[] }[];
        };
        const found = list.messages.find((message) =>
          message.To.some((to) => to.Address === email),
        );
        if (!found) return null;
        const message = (await (
          await fetch(`${mailpit}/api/v1/message/${found.ID}`)
        ).json()) as {
          HTML: string;
          Text: string;
        };
        const match = /https?:\/\/[^\s"'<>]+\/auth\/v1\/verify[^\s"'<>]*/.exec(
          `${message.HTML}\n${message.Text}`,
        );
        link = match ? match[0].replace(/&amp;/g, "&") : null;
        return link;
      },
      { timeout: 20_000, intervals: [500] },
    )
    .not.toBeNull();
  return link as unknown as string;
}

test("a student resets the password from the emailed link and signs in with the new one", async ({
  page,
}) => {
  const student = await seedAccount("student");
  await page.goto("/reset-password");
  await page.getByLabel(/^email/i).fill(student.email);
  await page.getByRole("button", { name: "Send reset link" }).click();
  await expect(page.getByRole("status")).toContainText(
    "If an account exists for that email",
  );

  const link = await recoveryLinkFor(student.email);
  await page.goto(link);
  await expect(
    page.getByRole("heading", { name: "Set a new password" }),
  ).toBeVisible();

  const newPassword = randomBytes(12).toString("hex");
  await page.getByLabel(/^new password/i).fill(newPassword);
  await page.getByLabel(/^confirm new password/i).fill(newPassword);
  await page.getByRole("button", { name: "Save password" }).click();
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, student.email, student.password);
  await expect(page.getByRole("alert")).toHaveText(
    "Email or password is incorrect. Check them and try again.",
  );
  await signIn(page, student.email, newPassword);
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
  student.password = newPassword;
});
