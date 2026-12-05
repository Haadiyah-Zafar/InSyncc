import { execFileSync } from "node:child_process";
import { defineConfig } from "@playwright/test";

// Issue #22: the browser build needs the local Supabase URL and anon key. They come from the
// local stack (`scripts/services.sh up`) and are passed through the environment only; nothing is
// written to disk or printed.
function localSupabaseEnv(): void {
  if (process.env.VITE_SUPABASE_URL && process.env.VITE_SUPABASE_ANON_KEY)
    return;
  const output = execFileSync(
    "npx",
    ["--no-install", "supabase", "status", "-o", "env"],
    {
      cwd: new URL("..", import.meta.url),
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
      shell: true,
    },
  );
  const values = new Map<string, string>();
  for (const line of output.split(/\r?\n/)) {
    const match = /^([A-Z_]+)="?([^"]*)"?$/.exec(line.trim());
    if (match) values.set(match[1], match[2]);
  }
  process.env.VITE_SUPABASE_URL ??= values.get("API_URL");
  process.env.VITE_SUPABASE_ANON_KEY ??= values.get("ANON_KEY");
  process.env.SUPABASE_API_URL ??= values.get("API_URL");
  process.env.SUPABASE_SERVICE_ROLE_KEY ??= values.get("SERVICE_ROLE_KEY");
  process.env.SUPABASE_MAILPIT_URL ??= values.get("MAILPIT_URL");
}
localSupabaseEnv();

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:5173",
    browserName: "chromium",
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    },
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: "npm run dev",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
    },
    {
      command:
        "uv run --project ../backend --locked uvicorn app.main:create_app --factory --app-dir ../backend --host 127.0.0.1 --port 8000 --no-access-log",
      url: "http://127.0.0.1:8000/ready",
      // Development, so the issue #20 shared-editing routes exist (they are never mounted in test).
      // Development also connects to Redis at startup: run `scripts/services.sh up` first.
      env: { INSYNC_ENVIRONMENT: "development" },
      reuseExistingServer: false,
    },
  ],
});
