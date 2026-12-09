import {
  useEffect,
  useId,
  useReducer,
  useRef,
  useState,
  type PointerEvent,
} from "react";
import { Button } from "../../components/Button";
import {
  BOARD_WIDTH,
  boardReducer,
  initialBoard,
  isClosedCircle,
  placeObject,
  selectInside,
  type BoardObject,
  type ObjectKind,
  type Point,
  type Proposal,
} from "./model";
import { SAMPLE_ACTIVITY, SAMPLE_CODE, sampleExplanation } from "./samples";
import type { TutorReply } from "../../lib/insync";
import "./whiteboard.css";

// The live tutor (#30): a question in, a reply out. When it is absent the board
// keeps its sample, fixture-only behaviour.
export type AskTutor = (question: string) => Promise<TutorReply>;

type Message = {
  id: string;
  text: string;
  from: "you" | "sample" | "notice" | "tutor" | "thinking";
  selection?: BoardObject[];
  proposalId?: string;
  reply?: TutorReply;
};

function selectionText(objects: BoardObject[]): string {
  return objects
    .map((o) => `- ${o.kind === "code" ? "code" : "note"}: ${o.content.trim()}`)
    .join(NEWLINE);
}
const NEWLINE = String.fromCharCode(10);

// The question the tutor receives: the learner's words, then what they circled.
// Kept under the API's 1,000-character limit.
export function questionFor(question: string, objects: BoardObject[]): string {
  const asked = question.trim() || "Help me understand this part of my board.";
  if (!objects.length) return asked.slice(0, 1000);
  return `${asked}
I circled:
${selectionText(objects)}`.slice(0, 1000);
}
type Gesture =
  | { kind: "circle" | "draw"; pointerId: number; points: Point[] }
  | {
      kind: "move";
      pointerId: number;
      id: string;
      start: Point;
      origin: Point;
      point: Point;
    };
const names: Record<ObjectKind, string> = {
  text: "Note",
  code: "Python code",
  rectangle: "Rectangle",
  ellipse: "Ellipse",
  stroke: "Drawing",
};

function ObjectContent({ object }: { object: BoardObject }) {
  if (object.kind === "stroke")
    return (
      <svg
        className="drawing-content"
        viewBox={`0 0 ${object.width} ${object.height}`}
        aria-label="Freehand drawing"
      >
        <polyline
          points={object.points
            ?.map((point) => `${point.x},${point.y}`)
            .join(" ")}
        />
      </svg>
    );
  return object.kind === "code" ? (
    <pre>{object.content}</pre>
  ) : (
    <p className="object-text">{object.content || "Empty object"}</p>
  );
}

function ObjectEditor({
  object,
  onSave,
  inline = false,
  onCancel,
  onDraftChange,
}: {
  object: BoardObject;
  onSave: (content: string) => void;
  inline?: boolean;
  onCancel?: () => void;
  onDraftChange?: (content: string) => void;
}) {
  const editorId = useId();
  const [draft, setDraft] = useState(object.content);
  return (
    <form
      className={`object-editor ${inline ? "inline-object-editor" : ""}`}
      onKeyDown={(event) => {
        if (event.key === "Escape" && onCancel) {
          event.stopPropagation();
          onCancel();
        }
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
          event.preventDefault();
          event.currentTarget.requestSubmit();
        }
      }}
      onSubmit={(event) => {
        event.preventDefault();
        onSave(draft);
      }}
    >
      <label htmlFor={editorId}>
        Edit selected {names[object.kind].toLowerCase()}
      </label>
      <textarea
        autoFocus={inline}
        id={editorId}
        value={draft}
        maxLength={4000}
        rows={4}
        spellCheck={object.kind !== "code"}
        onChange={(event) => {
          setDraft(event.target.value);
          onDraftChange?.(event.target.value);
        }}
      />
      <Button type="submit" disabled={draft === object.content}>
        Save object
      </Button>
      {onCancel && <Button onClick={onCancel}>Cancel editing</Button>}
    </form>
  );
}

function ProposalReview({
  proposal,
  onApprove,
  onDismiss,
  live = false,
}: {
  proposal: Proposal;
  onApprove: () => void;
  onDismiss: () => void;
  live?: boolean;
}) {
  return (
    <section className="proposal" aria-label="Proposed board addition">
      <p className="proposal-label">
        {live
          ? `Suggested ${names[proposal.object.kind].toLowerCase()} · needs your approval`
          : `Proposed ${names[proposal.object.kind].toLowerCase()} · sample`}
      </p>
      <ObjectContent object={proposal.object} />
      {proposal.status === "pending" ? (
        <>
          <p>Review this content. It is not on your board yet.</p>
          <div className="proposal-actions">
            <Button onClick={onApprove}>Approve addition</Button>
            <Button className="secondary-button" onClick={onDismiss}>
              Dismiss
            </Button>
          </div>
        </>
      ) : (
        <p className="proposal-result">
          {proposal.status === "approved"
            ? "Approved and added. You can undo it on the board."
            : proposal.status === "dismissed"
              ? "Dismissed. Your board was not changed."
              : "Board changed. Ask again or restart the sample activity to review a fresh proposal."}
        </p>
      )}
    </section>
  );
}

export type LessonPreview = {
  title: string;
  heading: string;
  description: string;
  objects: BoardObject[];
  explanation: string;
  connections?: [string, string][];
};

export function WhiteboardPreview({
  lesson,
  sessionView = false,
  tutorOpen = true,
  onOpenTutor,
  onCloseTutor,
  askTutor,
  onTutorReply,
}: {
  lesson?: LessonPreview;
  sessionView?: boolean;
  tutorOpen?: boolean;
  onOpenTutor?: () => void;
  onCloseTutor?: () => void;
  askTutor?: AskTutor;
  onTutorReply?: (reply: TutorReply) => void;
} = {}) {
  const componentId = useId();
  const tutorHeadingId = `${componentId}-tutor`;
  const questionId = `${componentId}-question`;
  const boardHelpId = `${componentId}-help`;
  const [state, dispatch] = useReducer(boardReducer, {
    ...initialBoard,
    objects: lesson?.objects ?? [],
  });
  const [tool, setTool] = useState<"select" | "ask" | "pen">("select");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const editorDraft = useRef<{ id: string; content: string } | null>(null);
  const [gesture, setGesture] = useState<Gesture | null>(null);
  const gestureRef = useRef<Gesture | null>(null);
  const surface = useRef<HTMLDivElement>(null);
  const conversation = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [zoom, setZoom] = useState(1);
  useEffect(() => {
    if (sessionView && tutorOpen) composer.current?.focus();
  }, [sessionView, tutorOpen]);
  const [notice, setNotice] = useState(
    sessionView
      ? lesson
        ? "Select a lesson object, add a note, or use Ask + circle."
        : "Choose a topic above, or work on this scratch board."
      : "Add your own objects, or start the sample activity in the tutor panel.",
  );
  useEffect(() => {
    // Keep the latest reply visible without moving keyboard focus or the page.
    if (conversation.current)
      conversation.current.scrollTop = conversation.current.scrollHeight;
  }, [messages.length]);
  const selected = state.objects.filter((object) =>
    selectedIds.includes(object.id),
  );
  const canvasHeight = Math.max(
    900,
    ...state.objects.map((o) => o.y + o.height + 80),
    gesture?.kind === "move" ? gesture.point.y + 320 : 0,
  );

  function updateGesture(next: Gesture | null) {
    gestureRef.current = next;
    setGesture(next);
  }
  function finishEditing() {
    const draft = editorDraft.current;
    const changed =
      draft?.id === editingId &&
      state.objects.some(
        (object) => object.id === draft.id && object.content !== draft.content,
      )
        ? draft
        : null;
    if (changed)
      dispatch({ type: "edit", id: changed.id, content: changed.content });
    editorDraft.current = null;
    setEditingId(null);
    return changed;
  }
  function reportAskProblem(text: string) {
    setSelectedIds([]);
    setNotice(text);
    onOpenTutor?.();
    setMessages((previous) => [
      ...previous,
      { id: crypto.randomUUID(), from: "notice", text },
    ]);
  }
  function coordinates(event: PointerEvent): Point {
    const rect = surface.current!.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left) / zoom,
      y: (event.clientY - rect.top) / zoom,
    };
  }
  function makeObject(
    kind: ObjectKind,
    content: string,
    author: BoardObject["author"],
    anchor?: BoardObject,
  ): BoardObject {
    return {
      id: crypto.randomUUID(),
      kind,
      content,
      author,
      width: 340,
      height: 240,
      ...placeObject(state.objects, anchor),
      ...(anchor ? { anchorId: anchor.id } : {}),
    };
  }
  function addObject(kind: ObjectKind) {
    finishEditing();
    const object = makeObject(
      kind,
      kind === "code"
        ? "# Write your Python here"
        : kind === "text"
          ? "Write your idea here…"
          : "Label this concept",
      "learner",
    );
    dispatch({ type: "add", object });
    setSelectedIds([object.id]);
    if (sessionView) setEditingId(object.id);
    setTool("select");
    setNotice(
      `${names[kind]} added. Select its header to move it; edit its content below the board.`,
    );
  }
  function propose(
    text: string,
    object: BoardObject,
    selection?: BoardObject[],
    request?: string,
    revision = state.revision,
  ) {
    onOpenTutor?.();
    const id = crypto.randomUUID();
    dispatch({
      type: "propose",
      proposal: { id, object, revision, status: "pending" },
    });
    setMessages((previous) => [
      ...previous,
      ...(selection
        ? [
            {
              id: crypto.randomUUID(),
              from: "you" as const,
              text: request || "Help me understand this selection.",
              selection: selection.map((o) => ({ ...o })),
            },
          ]
        : []),
      { id: crypto.randomUUID(), from: "sample", text, proposalId: id },
    ]);
    setNotice(
      "Sample response ready in the tutor panel. Approve its proposed addition to place it on the board.",
    );
  }
  async function askLive(text: string, selection: BoardObject[]) {
    if (!askTutor) return;
    onOpenTutor?.();
    const thinking = crypto.randomUUID();
    setMessages((previous) => [
      ...previous,
      {
        id: crypto.randomUUID(),
        from: "you",
        text: question.trim() || "Help me understand this part of my board.",
        selection: selection.length
          ? selection.map((o) => ({ ...o }))
          : undefined,
      },
      {
        id: thinking,
        from: "thinking",
        text: "The tutor is reading your course material…",
      },
    ]);
    setQuestion("");
    setNotice("Asking your tutor…");
    try {
      const reply = await askTutor(text);
      onTutorReply?.(reply);
      const proposalId =
        reply.kind === "answer" && reply.explanation
          ? crypto.randomUUID()
          : undefined;
      if (proposalId) {
        const anchor = selection[0];
        dispatch({
          type: "propose",
          proposal: {
            id: proposalId,
            object: makeObject(
              "text",
              reply.explanation!,
              "sample-tutor",
              anchor,
            ),
            revision: state.revision,
            status: "pending",
          },
        });
      }
      setMessages((previous) =>
        previous.map((m) =>
          m.id === thinking
            ? {
                id: thinking,
                from: "tutor",
                text: reply.explanation ?? reply.message ?? "",
                reply,
                proposalId,
              }
            : m,
        ),
      );
      setNotice(
        proposalId
          ? "Your tutor replied. Approve the suggested note to place it on your board."
          : "Your tutor replied in the panel.",
      );
    } catch (error) {
      const text =
        error instanceof Error ? error.message : "The tutor could not reply.";
      setMessages((previous) =>
        previous.map((m) =>
          m.id === thinking ? { id: thinking, from: "notice", text } : m,
        ),
      );
      setNotice(text);
    }
  }
  function ask(objects: BoardObject[]) {
    const draft = finishEditing();
    const supported = objects
      .filter((object) => object.kind !== "stroke")
      .map((object) =>
        object.id === draft?.id
          ? { ...object, content: draft.content, editedByLearner: true }
          : object,
      );
    if (objects.length && !supported.length) {
      reportAskProblem(
        "Handwriting is not interpreted. Select text, code, or labeled shapes to ask for help.",
      );
      return;
    }
    if (!supported.length) {
      reportAskProblem(
        "No text, code, or labeled shape was found inside your circle. Circle part of a card, or select an object using the list below the board.",
      );
      return;
    }
    setSelectedIds(supported.map((o) => o.id));
    if (askTutor) {
      void askLive(questionFor(question, supported), supported);
      return;
    }
    const text =
      lesson &&
      supported.every((object) =>
        lesson.objects.some(
          (source) =>
            source.id === object.id && source.content === object.content,
        ),
      )
        ? lesson.explanation
        : sampleExplanation(supported);
    propose(
      text,
      makeObject("text", text, "sample-tutor", supported[0]),
      supported,
      question.trim(),
      state.revision + (draft ? 1 : 0),
    );
    setQuestion("");
  }
  function startCircle(event: PointerEvent<HTMLDivElement>) {
    if (
      (tool !== "ask" && tool !== "pen") ||
      event.button !== 0 ||
      !event.isPrimary ||
      gestureRef.current
    )
      return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    updateGesture({
      kind: tool === "pen" ? "draw" : "circle",
      pointerId: event.pointerId,
      points: [coordinates(event)],
    });
  }
  function startMove(
    event: PointerEvent<HTMLButtonElement>,
    object: BoardObject,
  ) {
    if (
      tool !== "select" ||
      event.button !== 0 ||
      !event.isPrimary ||
      gestureRef.current
    )
      return;
    event.preventDefault();
    event.stopPropagation();
    event.currentTarget.focus();
    event.currentTarget.setPointerCapture(event.pointerId);
    finishEditing();
    setSelectedIds([object.id]);
    updateGesture({
      kind: "move",
      pointerId: event.pointerId,
      id: object.id,
      start: coordinates(event),
      origin: { x: object.x, y: object.y },
      point: { x: object.x, y: object.y },
    });
  }
  function movePointer(event: PointerEvent) {
    const current = gestureRef.current;
    if (!current || current.pointerId !== event.pointerId) return;
    const point = coordinates(event);
    if (current.kind !== "move") {
      // Bound preview rendering work during very long gestures.
      const points =
        current.points.length >= 1000
          ? current.points.filter((_, i) => i % 2 === 0)
          : current.points;
      updateGesture({ ...current, points: [...points, point] });
    } else {
      updateGesture({
        ...current,
        point: {
          x: Math.max(
            0,
            Math.min(
              BOARD_WIDTH -
                (state.objects.find((object) => object.id === current.id)
                  ?.width ?? 340),
              current.origin.x + point.x - current.start.x,
            ),
          ),
          y: Math.max(0, current.origin.y + point.y - current.start.y),
        },
      });
    }
  }
  function endPointer(event: PointerEvent) {
    const current = gestureRef.current;
    if (!current || current.pointerId !== event.pointerId) return;
    updateGesture(null);
    if (current.kind === "move")
      dispatch({ type: "move", id: current.id, point: current.point });
    else if (current.kind === "draw") {
      const points = [...current.points, coordinates(event)].map((point) => ({
        x: Math.max(0, Math.min(BOARD_WIDTH - 8, point.x)),
        y: Math.max(0, point.y),
      }));
      if (points.length < 3) return;
      const x = Math.min(...points.map((point) => point.x));
      const y = Math.min(...points.map((point) => point.y));
      dispatch({
        type: "add",
        object: {
          id: crypto.randomUUID(),
          kind: "stroke",
          author: "learner",
          content: "Freehand drawing",
          x,
          y,
          width: Math.max(4, ...points.map((point) => point.x - x)) + 4,
          height: Math.max(4, ...points.map((point) => point.y - y)) + 4,
          points: points.map((point) => ({
            x: point.x - x + 2,
            y: point.y - y + 2,
          })),
        },
      });
      setNotice(
        "Drawing added. Use Undo or select it in the object list to delete it.",
      );
    } else {
      const points = [...current.points, coordinates(event)];
      if (!isClosedCircle(points)) {
        reportAskProblem(
          "Finish a closed circle around an object to ask. Your board is unchanged.",
        );
        return;
      }
      ask(selectInside(points, state.objects));
    }
  }

  return (
    <div className={`whiteboard-page ${sessionView ? "session-board" : ""}`}>
      {!sessionView && (
        <>
          <header className="whiteboard-heading">
            <div>
              <p className="eyebrow">Your space to understand</p>
              <h1>Think it through.</h1>
              <p>
                A whiteboard for ideas, questions, and the next small discovery.
              </p>
            </div>
            <span className="preview-tag">Interactive preview</span>
          </header>
          <p className="preview-notice">
            Sample tutor responses · No live AI or course retrieval · Work lasts
            until you leave or reload this page.
          </p>
        </>
      )}
      <div className="learning-workspace">
        <section className="board-workspace" aria-label="Personal whiteboard">
          <div
            className="board-toolbar"
            role="group"
            aria-label="Whiteboard tools"
          >
            <div className="tool-group">
              <Button
                aria-pressed={tool === "select"}
                onClick={() => {
                  setTool("select");
                  updateGesture(null);
                }}
              >
                Select / move
              </Button>
              <Button
                aria-pressed={tool === "ask"}
                onClick={() => {
                  finishEditing();
                  setTool("ask");
                  updateGesture(null);
                  setNotice(
                    "Circle any part of a text, code, or labeled-shape card. Release to send the selected cards and context to the tutor.",
                  );
                }}
              >
                Ask + circle
              </Button>
              {sessionView && (
                <Button
                  aria-pressed={tool === "pen"}
                  onClick={() => {
                    finishEditing();
                    setTool("pen");
                    updateGesture(null);
                    setNotice(
                      "PEN MODE · Draw on the board. Drawing does not request tutoring.",
                    );
                  }}
                >
                  Pen
                </Button>
              )}
            </div>
            <div className="tool-group">
              <Button onClick={() => addObject("text")}>+ Note</Button>
              <Button onClick={() => addObject("code")}>+ Code</Button>
              <Button onClick={() => addObject("rectangle")}>
                + Rectangle
              </Button>
              <Button onClick={() => addObject("ellipse")}>+ Ellipse</Button>
            </div>
            <div className="tool-group">
              <Button
                disabled={!state.past.length}
                onClick={() => {
                  editorDraft.current = null;
                  setEditingId(null);
                  dispatch({ type: "undo" });
                }}
              >
                Undo
              </Button>
              <Button
                disabled={!state.future.length}
                onClick={() => {
                  editorDraft.current = null;
                  setEditingId(null);
                  dispatch({ type: "redo" });
                }}
              >
                Redo
              </Button>
              <Button
                disabled={!selected.length}
                onClick={() => {
                  dispatch({ type: "delete", ids: selectedIds });
                  setSelectedIds([]);
                }}
              >
                Delete selected
              </Button>
            </div>
          </div>
          <p id={boardHelpId} className="board-help">
            {tool === "ask"
              ? "ASK MODE · Circle part of a card, then release to ask in the tutor panel. Images and handwriting are not interpreted."
              : tool === "pen"
                ? "PEN MODE · Draw freely. Use Ask + circle for tutoring about structured objects."
                : "SELECT MODE · Drag an object’s header to move it. Focus a header and use arrow keys for keyboard movement."}
          </p>
          <div
            className="board-scroll"
            role="region"
            tabIndex={0}
            aria-label="Scrollable whiteboard"
            aria-describedby={boardHelpId}
          >
            <div
              ref={surface}
              className={`board-surface ${tool === "ask" || tool === "pen" ? "asking" : ""}`}
              style={{ width: BOARD_WIDTH, height: canvasHeight, zoom }}
              onPointerDown={startCircle}
              onPointerMove={movePointer}
              onPointerUp={endPointer}
              onPointerCancel={() => updateGesture(null)}
              onLostPointerCapture={() => updateGesture(null)}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  updateGesture(null);
                  setTool("select");
                }
              }}
            >
              {lesson && (
                <div className="lesson-heading">
                  <p>{lesson.title}</p>
                  <h1>{lesson.heading}</h1>
                  <p>{lesson.description}</p>
                </div>
              )}
              {lesson?.connections && (
                <svg
                  className="lesson-connections"
                  width={BOARD_WIDTH}
                  height={canvasHeight}
                  aria-hidden="true"
                >
                  {lesson.connections.map(([fromId, toId]) => {
                    const from = state.objects.find(
                      (object) => object.id === fromId,
                    );
                    const to = state.objects.find(
                      (object) => object.id === toId,
                    );
                    if (!from || !to) return null;
                    const start =
                      gesture?.kind === "move" && gesture.id === fromId
                        ? gesture.point
                        : from;
                    const end =
                      gesture?.kind === "move" && gesture.id === toId
                        ? gesture.point
                        : to;
                    return (
                      <line
                        key={`${fromId}-${toId}`}
                        x1={start.x + from.width / 2}
                        y1={start.y + from.height / 2}
                        x2={end.x + to.width / 2}
                        y2={end.y + to.height / 2}
                      />
                    );
                  })}
                </svg>
              )}
              {!state.objects.length &&
                (sessionView ? (
                  // Design V1 "03 Scratch board".
                  <div className="board-empty">
                    <h2>A clean slate.</h2>
                    <p>
                      Jot down what you already know, paste some code, or open a
                      topic to start from its lesson cards.
                    </p>
                  </div>
                ) : (
                  <div className="board-empty">
                    <span aria-hidden="true">✦</span>
                    <h2>A little room for a big idea.</h2>
                    <p>
                      Add a note, sketch a concept with shapes, or approve a
                      sample activity to begin.
                    </p>
                  </div>
                ))}
              {state.objects.map((object, index) => {
                const position =
                  gesture?.kind === "move" && gesture.id === object.id
                    ? gesture.point
                    : object;
                return (
                  <article
                    key={object.id}
                    data-object-id={object.id}
                    className={`board-object object-${object.kind} ${selectedIds.includes(object.id) ? "is-selected" : ""} ${sessionView && editingId === object.id ? "is-editing" : ""} ${object.author === "sample-tutor" ? "sample-object" : ""}`}
                    aria-label={`${names[object.kind]} ${index + 1}`}
                    style={{
                      left: position.x,
                      top: position.y,
                      width: object.width,
                      height: object.height,
                    }}
                  >
                    <button
                      type="button"
                      className="object-handle"
                      aria-label={`Select and move ${names[object.kind].toLowerCase()} ${index + 1}`}
                      aria-pressed={selectedIds.includes(object.id)}
                      onClick={() => {
                        if (tool !== "select") return;
                        finishEditing();
                        setSelectedIds([object.id]);
                        if (sessionView && object.kind !== "stroke")
                          setEditingId(object.id);
                      }}
                      onPointerDown={(event) => startMove(event, object)}
                      onKeyDown={(event) => {
                        const delta: Record<string, Point> = {
                          ArrowLeft: { x: -10, y: 0 },
                          ArrowRight: { x: 10, y: 0 },
                          ArrowUp: { x: 0, y: -10 },
                          ArrowDown: { x: 0, y: 10 },
                        };
                        if (delta[event.key]) {
                          event.preventDefault();
                          dispatch({
                            type: "move",
                            id: object.id,
                            point: {
                              x: object.x + delta[event.key].x,
                              y: object.y + delta[event.key].y,
                            },
                          });
                        }
                      }}
                    >
                      <span>{names[object.kind]}</span>
                      <span>
                        {object.author === "sample-tutor"
                          ? object.editedByLearner
                            ? "Sample · edited by you"
                            : "Sample tutor"
                          : object.author === "lesson"
                            ? "Lesson example"
                            : "You"}{" "}
                        <span aria-hidden="true">⠿</span>
                      </span>
                    </button>
                    {object.anchorId && (
                      <span className="anchor-label">
                        {state.objects.some((o) => o.id === object.anchorId)
                          ? "About your selection"
                          : "Original selection removed"}
                      </span>
                    )}
                    {sessionView &&
                    editingId === object.id &&
                    object.kind !== "stroke" ? (
                      <ObjectEditor
                        key={`${object.id}:${object.content}`}
                        object={object}
                        inline
                        onDraftChange={(content) => {
                          editorDraft.current = { id: object.id, content };
                        }}
                        onSave={(content) => {
                          editorDraft.current = null;
                          dispatch({ type: "edit", id: object.id, content });
                          setEditingId(null);
                          setNotice(
                            "Object saved. Earlier pending tutor additions need a fresh review.",
                          );
                        }}
                        onCancel={() => {
                          editorDraft.current = null;
                          setEditingId(null);
                        }}
                      />
                    ) : sessionView && object.kind !== "stroke" ? (
                      <button
                        type="button"
                        className="edit-object-content"
                        aria-label={`Edit ${names[object.kind].toLowerCase()} ${index + 1} on board`}
                        onClick={() => {
                          if (tool !== "select") return;
                          finishEditing();
                          setSelectedIds([object.id]);
                          setEditingId(object.id);
                        }}
                      >
                        <ObjectContent object={object} />
                      </button>
                    ) : (
                      <ObjectContent object={object} />
                    )}
                  </article>
                );
              })}
              {(tool === "ask" || tool === "pen") && (
                <div className="ask-overlay" aria-hidden="true" />
              )}
              {(gesture?.kind === "circle" || gesture?.kind === "draw") && (
                <svg
                  className="circle-overlay"
                  width={BOARD_WIDTH}
                  height={canvasHeight}
                  aria-hidden="true"
                >
                  <polyline
                    points={gesture.points
                      .map((p) => `${p.x},${p.y}`)
                      .join(" ")}
                  />
                </svg>
              )}
            </div>
          </div>
          <p className="board-status" role="status">
            {notice}
          </p>
          {sessionView && (
            <div className="canvas-zoom" role="group" aria-label="Canvas zoom">
              <Button
                aria-label="Zoom out"
                disabled={zoom <= 0.5}
                onClick={() => {
                  updateGesture(null);
                  setZoom((value) => value - 0.25);
                }}
              >
                −
              </Button>
              <output aria-label="Zoom level">{zoom * 100}%</output>
              <Button
                aria-label="Zoom in"
                disabled={zoom >= 1.5}
                onClick={() => {
                  updateGesture(null);
                  setZoom((value) => value + 0.25);
                }}
              >
                +
              </Button>
            </div>
          )}
          <div className="board-details">
            <section aria-label="Object selection" className="object-list">
              <h2>
                Objects <span>{state.objects.length}</span>
              </h2>
              <p>Select objects here to ask without drawing.</p>
              {state.objects.length === 0 ? (
                <p className="muted">Your board is empty.</p>
              ) : (
                state.objects.map((object, index) => (
                  <label key={object.id}>
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(object.id)}
                      onChange={(event) =>
                        setSelectedIds((ids) =>
                          event.target.checked
                            ? [...ids, object.id]
                            : ids.filter((id) => id !== object.id),
                        )
                      }
                    />
                    <span>
                      {names[object.kind]} {index + 1}:{" "}
                      {object.content.slice(0, 40) || "Empty"}
                    </span>
                  </label>
                ))
              )}
            </section>
            {!sessionView &&
              selected.length === 1 &&
              selected[0].kind !== "stroke" && (
                <ObjectEditor
                  key={`${selected[0].id}:${selected[0].content}`}
                  object={selected[0]}
                  onSave={(content) => {
                    dispatch({ type: "edit", id: selected[0].id, content });
                    setNotice(
                      "Object saved in this preview. Earlier pending tutor additions need a fresh review.",
                    );
                  }}
                />
              )}
          </div>
        </section>
        <aside
          hidden={!tutorOpen}
          className="tutor-panel"
          aria-labelledby={tutorHeadingId}
        >
          <header className="tutor-heading">
            <span className="tutor-mark" aria-hidden="true">
              ✦
            </span>
            <div>
              <h2 id={tutorHeadingId}>Tutor panel</h2>
              <p>Sample conversation</p>
            </div>
            {onCloseTutor && (
              <Button
                className="close-tutor"
                aria-label="Close tutor"
                onClick={onCloseTutor}
              >
                ×
              </Button>
            )}
          </header>
          <div className="tutor-intro">
            <h3>{lesson?.title ?? "One idea at a time."}</h3>
            <p>
              {askTutor
                ? "Ask about this topic, or circle part of the board with Ask + circle. Answers come from your class materials, and nothing goes on your board until you approve it."
                : sessionView && !lesson
                  ? "Circle a note or code card with Ask + circle and I’ll explain it. Nothing goes on your board until you approve it."
                  : lesson
                    ? "Ask about this sample lesson or circle an object. Replies are prepared examples; live AI is awaiting integration."
                    : "Try a Python loops activity. Sample responses let you explore the interaction before live tutoring is connected."}
            </p>
            {!sessionView && (
              <Button
                onClick={() =>
                  propose(
                    SAMPLE_ACTIVITY,
                    makeObject("code", SAMPLE_CODE, "sample-tutor"),
                  )
                }
              >
                Start sample activity
              </Button>
            )}
          </div>
          <div
            ref={conversation}
            className="tutor-messages"
            aria-label="Tutor conversation"
            tabIndex={0}
          >
            {messages.map((message) => {
              const proposal = state.proposals.find(
                (p) => p.id === message.proposalId,
              );
              return (
                <article
                  key={message.id}
                  className={`tutor-message message-${message.from}`}
                >
                  <p className="message-author">
                    {message.from === "you"
                      ? "You"
                      : message.from === "notice"
                        ? "Selection feedback"
                        : message.from === "tutor"
                          ? message.reply?.ai_generated
                            ? "Tutor · AI-generated"
                            : "Tutor"
                          : message.from === "thinking"
                            ? "Tutor"
                            : "Sample tutor · fixture"}
                  </p>
                  <p
                    className={
                      message.from === "thinking" ? "caption" : undefined
                    }
                  >
                    {message.text}
                  </p>
                  {message.reply?.worked_example && (
                    <>
                      <p className="eyebrow-v1">Worked example</p>
                      <pre className="code-block">
                        {message.reply.worked_example}
                      </pre>
                    </>
                  )}
                  {!!message.reply?.sources.length && (
                    <p className="caption">
                      From{" "}
                      {[
                        ...new Set(
                          message.reply.sources.map((s) => s.material_title),
                        ),
                      ].join(", ")}
                    </p>
                  )}
                  {message.reply?.check_question && (
                    <p className="caption">
                      A check question is waiting in Check understanding.
                    </p>
                  )}
                  {message.selection && (
                    <details open>
                      <summary>
                        Selected content ({message.selection.length})
                      </summary>
                      {message.selection.map((object) => (
                        <div key={object.id}>
                          <strong>{names[object.kind]}</strong>
                          <ObjectContent object={object} />
                        </div>
                      ))}
                    </details>
                  )}
                  {proposal && (
                    <ProposalReview
                      proposal={proposal}
                      live={message.from === "tutor"}
                      onApprove={() => {
                        dispatch({ type: "approve", id: proposal.id });
                        setNotice(
                          message.from === "tutor"
                            ? "You approved it: the tutor's note is on your board."
                            : "Approved sample addition placed on the board.",
                        );
                      }}
                      onDismiss={() => {
                        dispatch({ type: "dismiss", id: proposal.id });
                        setNotice(
                          message.from === "tutor"
                            ? "Dismissed. Your board is unchanged."
                            : "Sample addition dismissed. Your board is unchanged.",
                        );
                      }}
                    />
                  )}
                </article>
              );
            })}
          </div>
          <form
            className="ask-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (selected.length) ask(selected);
              else if (askTutor && question.trim()) {
                void askLive(questionFor(question, []), []);
              } else if (sessionView && question.trim()) {
                setMessages((previous) => [
                  ...previous,
                  {
                    id: crypto.randomUUID(),
                    from: "you",
                    text: question.trim(),
                  },
                  {
                    id: crypto.randomUUID(),
                    from: "sample",
                    text: "Your question is recorded in this preview conversation. Live course-grounded replies are awaiting Tutor integration. Select an unedited lesson object to explore its prepared explanation.",
                  },
                ]);
                setQuestion("");
              }
            }}
          >
            <label htmlFor={questionId}>
              What feels unclear? <span>(optional)</span>
            </label>
            <textarea
              ref={composer}
              id={questionId}
              rows={3}
              maxLength={1000}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="Add a question about your selection…"
            />
            <Button
              type="submit"
              disabled={!selected.length && !(sessionView && question.trim())}
            >
              {selected.length || !sessionView
                ? `Ask about selection (${selected.length})`
                : "Send question"}
            </Button>
            <p>
              Circle with Ask, or select objects using the list. Every tutor
              addition needs your approval.
            </p>
          </form>
        </aside>
      </div>
    </div>
  );
}
