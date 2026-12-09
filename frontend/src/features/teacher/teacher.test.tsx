import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { AuthProvider } from "../auth/AuthContext";
import { TeacherLayout } from "./TeacherLayout";
import { ClassPage } from "./ClassPage";
import { MaterialsPage } from "./MaterialsPage";
import { TeacherDashboard } from "./TeacherDashboard";

type Call = { method: string; path: string; body: unknown };
let calls: Call[] = [];
let routes: Record<string, { status?: number; body: unknown }> = {};

const CLASS = {
  class_id: "c1",
  name: "Programming Fundamentals",
  status: "active",
  teacher_name: "Ms Example",
  relation: "teacher",
  created_at: "2026-12-09T08:00:00Z",
};
const TOPIC = {
  topic_id: "t1",
  class_id: "c1",
  name: "Loops",
  description: null,
};

beforeEach(() => {
  calls = [];
  routes = {
    "GET /classes": { body: [CLASS] },
    "GET /classes/c1/topics": { body: [TOPIC] },
    "GET /topics/t1/concepts": { body: [] },
  };
  localStorage.clear();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init.method ?? "GET";
      const body =
        init.body instanceof FormData
          ? init.body
          : init.body
            ? JSON.parse(init.body as string)
            : undefined;
      calls.push({ method, path, body });
      const route = routes[`${method} ${path}`] ?? {
        status: 404,
        body: { error: { code: "not_found", message: "Not found." } },
      };
      return new Response(
        route.status === 204 ? null : JSON.stringify(route.body),
        {
          status: route.status ?? 200,
        },
      );
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

function shell(page: ReactNode) {
  return render(
    <MemoryRouter>
      <AuthProvider client={null}>
        <TeacherLayout>{page}</TeacherLayout>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("Class (T05)", () => {
  it("lists members and reports emails without a student account", async () => {
    routes["GET /classes/c1/members"] = {
      body: [
        {
          student_id: "s1",
          full_name: "Sara Khan",
          email: "sara@example.test",
          status: "enrolled",
          joined_at: "2026-12-09T09:00:00Z",
        },
        {
          student_id: "s2",
          full_name: "Ali Raza",
          email: "ali@example.test",
          status: "pending",
          joined_at: null,
        },
      ],
    };
    routes["POST /classes/c1/invitations"] = {
      body: {
        student_id: "s3",
        full_name: "Omar",
        email: "omar@example.test",
        status: "pending",
        joined_at: null,
      },
    };
    const user = userEvent.setup();
    shell(<ClassPage />);
    expect(await screen.findByText("Sara Khan")).toBeInTheDocument();
    expect(screen.getByText("Invited")).toBeInTheDocument();
    expect(
      screen.getByText(/1 enrolled · 1 invited · 0 declined/),
    ).toBeInTheDocument();

    await user.type(
      screen.getByLabelText(/Emails, one per line/),
      "omar@example.test",
    );
    await user.click(screen.getByRole("button", { name: "Send invitations" }));
    expect(await screen.findByText(/1 invitation sent/)).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")).toMatchObject({
      path: "/classes/c1/invitations",
      body: { email: "omar@example.test" },
    });

    routes["POST /classes/c1/invitations"] = {
      status: 404,
      body: {
        error: {
          code: "student_not_found",
          message: "No student account uses this email address.",
        },
      },
    };
    await user.type(
      screen.getByLabelText(/Emails, one per line/),
      "nobody@example.test",
    );
    await user.click(screen.getByRole("button", { name: "Send invitations" }));
    expect(
      await screen.findByText(/No student account for: nobody@example.test/),
    ).toBeInTheDocument();
  });
});

describe("Materials (T08)", () => {
  it("explains a failure, retries it and uploads a file", async () => {
    routes["GET /topics/t1/materials"] = {
      body: [
        {
          material_id: "m1",
          topic_id: "t1",
          title: "Scanned notes",
          status: "failed",
          file_name: "scan.pdf",
          file_type: "pdf",
          uploaded_at: "2026-12-09T09:00:00Z",
          job_id: "j1",
          processing_error: "no_text",
        },
      ],
    };
    routes["POST /materials/m1/retry"] = { body: {} };
    routes["POST /topics/t1/materials"] = {
      body: {
        material_id: "m2",
        topic_id: "t1",
        title: "loops",
        status: "processing",
        file_name: "loops.md",
        file_type: "markdown",
        uploaded_at: "2026-12-09T10:00:00Z",
        job_id: "j2",
        processing_error: null,
      },
    };
    const user = userEvent.setup();
    shell(<MaterialsPage />);
    expect(await screen.findByText(/No text was found/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(
      calls.some(
        (c) => c.method === "POST" && c.path === "/materials/m1/retry",
      ),
    ).toBe(true);

    const file = new File(["# Loops"], "loops.md", { type: "text/markdown" });
    await user.upload(screen.getByLabelText("Choose a file to upload"), file);
    await user.click(screen.getByRole("button", { name: "Upload" }));
    expect(
      await screen.findByText(/uploaded\. It's being read now/),
    ).toBeInTheDocument();
    const upload = calls.find(
      (c) => c.path === "/topics/t1/materials" && c.method === "POST",
    )!;
    expect(upload.body).toBeInstanceOf(FormData);
    expect((upload.body as FormData).get("file")).toBeInstanceOf(File);
  });
});

describe("Dashboard (T01)", () => {
  it("shows the tutor's material gaps and lets the teacher resolve one", async () => {
    routes["GET /classes/c1/tutoring-flags"] = {
      body: [
        {
          flag_id: "f1",
          topic_id: "t1",
          topic_name: "Loops",
          question: "What is a do-while loop?",
          created_at: "2026-12-09T09:00:00Z",
          resolved_at: null,
        },
        {
          flag_id: "f2",
          topic_id: "t1",
          topic_name: "Loops",
          question: "What is photosynthesis?",
          created_at: "2026-12-09T09:05:00Z",
          resolved_at: null,
        },
      ],
    };
    routes["GET /topics/t1/materials"] = { body: [] };
    routes["POST /tutoring-flags/f1/resolve"] = { body: {} };
    const user = userEvent.setup();
    shell(<TeacherDashboard />);
    const gaps = await screen.findByRole("region", { name: "Material gaps" });
    expect(await within(gaps).findByText(/2 times/)).toBeInTheDocument();
    expect(
      within(gaps).getByText("“What is a do-while loop?”"),
    ).toBeInTheDocument();
    await user.click(
      within(gaps).getAllByRole("button", { name: "Mark handled" })[0]!,
    );
    expect(calls.some((c) => c.path === "/tutoring-flags/f1/resolve")).toBe(
      true,
    );
  });
});
