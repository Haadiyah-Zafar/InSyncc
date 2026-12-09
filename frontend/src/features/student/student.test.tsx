import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiRequest, ApiError } from "../../lib/api";
import type { TutorReply } from "../../lib/insync";
import { CheckPanel } from "./CheckPanel";
import {
  questionFor,
  WhiteboardPreview,
} from "../whiteboard/WhiteboardPreview";
import type { BoardObject } from "../whiteboard/model";

afterEach(() => {
  vi.unstubAllGlobals();
});

const reply: TutorReply = {
  kind: "answer",
  level: 1,
  repeated_question: false,
  message: null,
  explanation: "range(a, b) counts from a up to, but not including, b.",
  worked_example: "for i in range(1, 4):\n    print(i)",
  check_question: {
    question: "What does range(1, 4) produce?",
    options: ["1, 2, 3, 4", "1, 2, 3", "0, 1, 2, 3"],
  },
  interaction_id: "11111111-1111-4111-8111-111111111111",
  sources: [
    { material_id: "m", material_title: "Loops notes", chunk_index: 0 },
  ],
  ai_generated: true,
};

function respond(body: unknown, status = 200) {
  return vi.fn().mockResolvedValue(
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
}

describe("API client", () => {
  it("sends JSON with an idempotency key on every change", async () => {
    const fetcher = respond({ ok: true });
    vi.stubGlobal("fetch", fetcher);
    await apiRequest("POST", "/things", { json: { a: 1 } }, "key-1");
    const [url, init] = fetcher.mock.calls[0]!;
    expect(url).toBe("/api/things");
    expect(init.method).toBe("POST");
    expect(init.body).toBe('{"a":1}');
    expect(init.headers["Idempotency-Key"]).toBe("key-1");
    expect(init.headers["Content-Type"]).toBe("application/json");
  });

  it("surfaces the backend's error code and message", async () => {
    vi.stubGlobal(
      "fetch",
      respond({ error: { code: "class_archived", message: "Archived." } }, 409),
    );
    const error = await apiRequest("PATCH", "/classes/x", { json: {} }).catch(
      (e: unknown) => e,
    );
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("class_archived");
    expect((error as ApiError).message).toBe("Archived.");
    expect((error as ApiError).status).toBe(409);
  });
});

describe("Check understanding", () => {
  it("marks the answer on the server and only then reveals the correct option", async () => {
    const fetcher = respond({
      correct: false,
      selected_option: 0,
      correct_option: 1,
      level: 1,
      correct_streak: 0,
    });
    vi.stubGlobal("fetch", fetcher);
    const onResult = vi.fn();
    const user = userEvent.setup();
    render(<CheckPanel reply={reply} onClose={() => {}} onResult={onResult} />);
    expect(screen.queryByText(/The answer is/)).not.toBeInTheDocument();
    await user.click(screen.getByLabelText("1, 2, 3, 4"));
    await user.click(screen.getByRole("button", { name: "Submit answer" }));
    expect(
      await screen.findByText(/The answer is “1, 2, 3”/),
    ).toBeInTheDocument();
    const [url, init] = fetcher.mock.calls[0]!;
    expect(url).toBe(
      `/api/tutoring-interactions/${reply.interaction_id}/answer`,
    );
    expect(JSON.parse(init.body)).toEqual({ selected_option: 0 });
    expect(onResult).toHaveBeenCalledWith(
      expect.objectContaining({ level: 1 }),
    );
  });

  it("asks for a question first when there is none", () => {
    render(<CheckPanel reply={null} onClose={() => {}} onResult={() => {}} />);
    expect(
      screen.getByText(/Ask your tutor a question first/),
    ).toBeInTheDocument();
  });
});

describe("Ask + circle with the live tutor", () => {
  const lessonCard: BoardObject = {
    id: "lesson-code",
    kind: "code",
    content: "for n in range(1, 5):\n    print(n)",
    x: 40,
    y: 40,
    width: 400,
    height: 160,
    author: "lesson",
  };

  it("sends the learner's words and the circled content", () => {
    const question = questionFor("Why does it stop at 4?", [lessonCard]);
    expect(question).toContain("Why does it stop at 4?");
    expect(question).toContain("I circled:");
    expect(question).toContain("- code: for n in range(1, 5):");
    expect(questionFor("x".repeat(2000), []).length).toBe(1000);
  });

  it("shows the live reply and keeps its note off the board until approved", async () => {
    const askTutor = vi.fn().mockResolvedValue(reply);
    const onTutorReply = vi.fn();
    const user = userEvent.setup();
    render(
      <WhiteboardPreview
        sessionView
        lesson={{
          title: "Loops",
          heading: "Loops",
          description: "",
          objects: [lessonCard],
          explanation: "",
        }}
        askTutor={askTutor}
        onTutorReply={onTutorReply}
      />,
    );
    await user.type(
      screen.getByLabelText(/What feels unclear/),
      "Why does range stop early?",
    );
    await user.click(screen.getByRole("button", { name: "Send question" }));
    expect(askTutor).toHaveBeenCalledWith("Why does range stop early?");
    expect(await screen.findByText("Tutor · AI-generated")).toBeInTheDocument();
    expect(screen.getByText(/From Loops notes/)).toBeInTheDocument();
    expect(onTutorReply).toHaveBeenCalledWith(reply);
    expect(screen.getAllByText(/needs your approval/).length).toBeGreaterThan(
      0,
    );
  });
});
