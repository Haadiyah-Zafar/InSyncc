import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { AuthProvider } from "../auth/AuthContext";
import { TeacherLayout } from "./TeacherLayout";
import { GroupsPage, QuestionsPage, RecommendationsPage } from "./ReviewPages";
import { InsightsPage } from "./InsightsPage";
import { NewQuizPage, QuizzesPage } from "./QuizPages";
import { ObservePage, SessionsPage } from "./SessionPages";
import { ScratchBoard, SuggestionExample } from "../student/SampleScreens";
import { GroupWorkspace } from "../group/GroupWorkspace";

// Slice 3: the sample-data screens. Class, topics, concepts and materials come
// from a fake API; everything else is the screens' own sample state.
let calls: string[] = [];
let routes: Record<string, unknown> = {};

beforeEach(() => {
  calls = [];
  routes = {
    "GET /classes": [
      {
        class_id: "c1",
        name: "Programming Fundamentals",
        status: "active",
        teacher_name: "Ms Example",
        relation: "teacher",
        created_at: "2026-12-09T08:00:00Z",
      },
    ],
    "GET /classes/c1/topics": [
      { topic_id: "t1", class_id: "c1", name: "Loops", description: null },
      { topic_id: "t2", class_id: "c1", name: "Recursion", description: null },
    ],
    "GET /topics/t1/concepts": [
      { concept_id: "k1", topic_id: "t1", name: "Iteration and state updates" },
      { concept_id: "k2", topic_id: "t1", name: "Termination and bounds" },
    ],
    "GET /topics/t1/materials": [
      { material_id: "m1", topic_id: "t1", status: "ready" },
      { material_id: "m2", topic_id: "t1", status: "ready" },
    ],
    "GET /topics/t2/materials": [
      { material_id: "m3", topic_id: "t2", status: "processing" },
    ],
  };
  localStorage.clear();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const key = `${init.method ?? "GET"} ${path}`;
      calls.push(key);
      return key in routes
        ? new Response(JSON.stringify(routes[key]), { status: 200 })
        : new Response(
            JSON.stringify({ error: { code: "not_found", message: "No." } }),
            { status: 404 },
          );
    }),
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function teacher(page: ReactNode) {
  return render(
    <MemoryRouter>
      <AuthProvider client={null}>
        <TeacherLayout>{page}</TeacherLayout>
      </AuthProvider>
    </MemoryRouter>,
  );
}
function student(page: ReactNode) {
  return render(
    <MemoryRouter>
      <AuthProvider client={null}>{page}</AuthProvider>
    </MemoryRouter>,
  );
}

describe("Recommendations (T02)", () => {
  it("approves one and dismisses another; nothing is sent to the API", async () => {
    const user = userEvent.setup();
    teacher(<RecommendationsPage />);
    expect(await screen.findByText("4 waiting · oldest first")).toBeVisible();
    expect(
      screen.getByText("Termination and bounds: 5 of 11 correct · 0.45 · Weak"),
    ).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(screen.getByRole("status")).toHaveTextContent(
      "Approved. Sent to Tutor Agent.",
    );
    expect(screen.getByText("3 waiting · oldest first")).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Jordan Price/ }));
    await user.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.getByRole("status")).toHaveTextContent("Dismissed.");
    expect(calls.every((c) => c.startsWith("GET "))).toBe(true);
  });
});

describe("Quiz questions (T03)", () => {
  it("shows the correct answer to the teacher and saves an edit as v2", async () => {
    const user = userEvent.setup();
    teacher(<QuestionsPage />);
    expect(await screen.findByText("Needed now")).toBeVisible();
    expect(
      screen.getAllByText("Correct answer · hidden from students"),
    ).toHaveLength(3);
    const draft = screen
      .getByText(/what is total\?/)
      .closest("article") as HTMLElement;
    await user.click(within(draft).getByRole("button", { name: "Edit" }));
    await user.click(
      within(draft).getByRole("button", { name: "Save as v2 and approve" }),
    );
    expect(within(draft).getByRole("status")).toHaveTextContent(
      "Version 2 is in the quiz.",
    );
  });
});

describe("Group proposal (T04)", () => {
  it("cannot be approved until the student with no data is placed", async () => {
    const user = userEvent.setup();
    teacher(<GroupsPage />);
    const approve = await screen.findByRole("button", {
      name: "Approve groups",
    });
    expect(approve).toBeDisabled();
    const select = screen.getByRole("combobox", { name: "Place in" });
    await user.selectOptions(select, "1");
    expect(screen.getByRole("alert")).toHaveTextContent("That group is full.");
    await user.selectOptions(select, "0");
    expect(approve).toBeEnabled();
    expect(
      screen.getByText("3 students · mean 0.69 (Mei not counted)"),
    ).toBeVisible();
    await user.click(approve);
    expect(screen.getByRole("status")).toHaveTextContent("Groups approved.");
  });
});

describe("Insights (T07)", () => {
  it("shows exact fractions and the class-level proposal", async () => {
    const user = userEvent.setup();
    teacher(<InsightsPage />);
    const row = (await screen.findByRole("rowheader", { name: "Amira Khan" }))
      .parentElement as HTMLElement;
    expect(row).toHaveTextContent("4/10 · 0.40");
    expect(row).toHaveTextContent("↑ improving");
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(screen.getByRole("status")).toHaveTextContent("Approved.");
  });
});

describe("Quizzes (T09) and New quiz (T10)", () => {
  it("retries a failed draft", async () => {
    const user = userEvent.setup();
    teacher(<QuizzesPage />);
    await user.click(
      await screen.findByRole("button", { name: /Draft from the 3 Dec/ }),
    );
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(screen.getByText("Trying again now")).toBeVisible();
  });

  it("uses the class's real topics and concepts", async () => {
    const user = userEvent.setup();
    teacher(<NewQuizPage />);
    const draft = await screen.findByRole("button", {
      name: "Draft questions",
    });
    expect(draft).toBeDisabled();
    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Topic" }),
      "t1",
    );
    await user.click(
      await screen.findByRole("checkbox", { name: "Termination and bounds" }),
    );
    expect(draft).toBeEnabled();
    await user.click(draft);
    expect(screen.getByRole("status")).toHaveTextContent("Drafting 12");
    expect(
      await screen.findByText(/12 drafts ready/, {}, { timeout: 4000 }),
    ).toBeVisible();
  });
});

describe("Learning session (T11)", () => {
  it("warns about a topic without ready files, then runs and ends", async () => {
    const user = userEvent.setup();
    teacher(<SessionsPage />);
    const topic = await screen.findByRole("combobox", { name: "Topic" });
    await screen.findByRole("option", { name: "Recursion" });
    await user.selectOptions(topic, "t2");
    expect(screen.getByText(/no ready material yet/)).toHaveTextContent(
      "(1 still processing)",
    );
    await user.selectOptions(topic, "t1");
    expect(screen.getByText("2 ready files")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Start session" }));
    expect(screen.getByText(/Running since/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "End session" }));
    await user.click(screen.getByRole("button", { name: "End session" }));
    expect(screen.getByText(/The Quiz Agent is drafting/)).toBeVisible();
  });
});

describe("Shared surfaces (08, T06)", () => {
  it("lets the teacher take and hand back control of one surface only", async () => {
    const user = userEvent.setup();
    teacher(<ObservePage />);
    await user.click(
      await screen.findByRole("button", { name: "Take control" }),
    );
    expect(
      screen.getByRole("button", { name: /Whiteboard You’re editing/ }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: /Python editor Free/ }),
    ).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Hand back" }));
    expect(
      screen.getByRole("button", { name: /Whiteboard Omar is editing/ }),
    ).toBeVisible();
  });

  it("gives the student control after a request, then lets them place a step", async () => {
    const user = userEvent.setup();
    student(<GroupWorkspace />);
    await user.click(screen.getByRole("button", { name: "Request control" }));
    expect(
      screen.getByRole("button", { name: "Requested · cancel" }),
    ).toBeVisible();
    await screen.findByRole("button", { name: "Hand back" }, { timeout: 4000 });
    await user.type(
      screen.getByRole("textbox", { name: "Add a step" }),
      "n = 2 → total = 10",
    );
    await user.click(screen.getByRole("button", { name: "Place step" }));
    expect(
      within(screen.getByRole("list", { name: "Placed steps" })).getByText(
        "n = 2 → total = 10",
      ),
    ).toBeVisible();
    // The Python editor stays read only: control is per surface.
    await user.click(screen.getByRole("button", { name: /Python editor/ }));
    expect(
      screen.getByRole("textbox", { name: "Python code" }),
    ).toHaveAttribute("readonly");
  });
});

describe("Tutor suggestion (05) and scratch board (03)", () => {
  it("approves changes one at a time and blocks an out-of-date suggestion", async () => {
    const user = userEvent.setup();
    student(<SuggestionExample />);
    await user.click(
      screen.getByRole("button", { name: "Approve: Add a trace table" }),
    );
    expect(screen.getByText("Tutor · you approved")).toBeVisible();
    await user.type(
      screen.getByRole("textbox", { name: "You · asked about" }),
      "!",
    );
    const note = screen.getByRole("button", {
      name: "Approve: Add a note card",
    });
    expect(note).toBeDisabled();
    expect(screen.getByText(/Out of date\./)).toBeVisible();
    await user.click(
      screen.getByRole("button", { name: "Get an updated suggestion" }),
    );
    expect(note).toBeEnabled();
  });

  it("starts the scratch board empty", () => {
    student(<ScratchBoard />);
    expect(screen.getByText("A clean slate.")).toBeVisible();
  });
});
