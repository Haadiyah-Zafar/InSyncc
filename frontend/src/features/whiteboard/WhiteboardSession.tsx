import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "../../components/Button";
import type { BoardObject } from "./model";
import { WhiteboardPreview, type LessonPreview } from "./WhiteboardPreview";
import { StudentLessonReview } from "../tutoring/StudentLessonReview";
import "./session.css";

function card(
  id: string,
  content: string,
  x: number,
  y: number,
  width = 280,
  height = 240,
): BoardObject {
  return { id, content, x, y, width, height, kind: "text", author: "lesson" };
}

// Authored design fixtures, never generated answers or course retrieval results.
const lessons: (LessonPreview & { checkQuestion: string })[] = [
  {
    title: "01 · The tree rule",
    checkQuestion:
      "Where would 40 go in the tree rooted at 50 with children 30 and 70? Explain both comparisons.",
    heading: "Every value has its place.",
    description: "Smaller values go left. Larger values go right.",
    objects: [
      card(
        "tree-rule",
        "Start at the root\n\nCompare a value with the current node. Follow the left or right branch until you find its place.\n\nWhere would 40 go?",
        100,
        180,
        280,
        342,
      ),
      { ...card("root-50", "50", 630, 220, 90, 90), kind: "ellipse" },
      { ...card("left-30", "30", 500, 370, 90, 90), kind: "ellipse" },
      { ...card("right-70", "70", 760, 370, 90, 90), kind: "ellipse" },
    ],
    explanation:
      "In this sample tree, 40 is smaller than 50, so go left. It is larger than 30, so take 30's right branch. The same comparison rule applies at each node.",
    connections: [
      ["root-50", "left-30"],
      ["root-50", "right-70"],
    ],
  },
  {
    title: "02 · Find a value",
    checkQuestion:
      "Which nodes do you visit when searching for 70 in this sample tree, and why can you skip the left branch?",
    heading: "Follow one branch at a time.",
    description: "Compare, choose a direction, and repeat.",
    objects: [
      card(
        "find-value",
        "Find 70\n\nStart at 50. Since 70 is larger, take the right branch. The next node contains 70, so the search stops.",
        100,
        180,
        360,
        300,
      ),
      {
        ...card(
          "search-code",
          "def contains(node, target):\n    while node is not None:\n        if node.value == target:\n            return True\n        if target < node.value:\n            node = node.left\n        else:\n            node = node.right\n    return False",
          500,
          180,
          440,
          342,
        ),
        kind: "code",
      },
    ],
    explanation:
      "This prepared search example compares the target with the current node. A match ends the search. A smaller target follows the left child, and a larger target follows the right child. Reaching an empty branch means the value was not found.",
  },
  {
    title: "03 · Try it yourself",
    checkQuestion:
      "Where would you insert 60 in this tree? Explain the direction at each comparison.",
    heading: "Make the next connection.",
    description: "Explain your reasoning on the board.",
    objects: [
      card(
        "practice",
        "Start with root 50, left child 30, and right child 70.\n\nWhere would you insert 40?\nWhere would you insert 60?\n\nAdd a note with the comparisons you make.",
        100,
        180,
        380,
        300,
      ),
    ],
    explanation:
      "For this sample practice, compare each new value with 50 first, then compare it with the next node. Write down both comparisons and the branch you choose. This prepared hint does not assess your answer or record mastery.",
  },
];

export function WhiteboardSession() {
  const [started, setStarted] = useState(false);
  const [topic, setTopic] = useState<number | null>(null);
  const [visited, setVisited] = useState<number[]>([]);
  const [tutorOpen, setTutorOpen] = useState(false);
  const [navigationNotice, setNavigationNotice] = useState("");
  const [reviewMode, setReviewMode] = useState<"check" | "history" | null>(
    null,
  );
  const reviewLauncher = useRef<HTMLButtonElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);

  function chooseTopic(index: number) {
    setReviewMode(null);
    setTopic(index);
    setVisited((previous) =>
      previous.includes(index) ? previous : [...previous, index],
    );
  }
  function closeTutor() {
    setTutorOpen(false);
    launcher.current?.focus();
  }
  function openTutor() {
    setReviewMode(null);
    setTutorOpen(true);
  }
  function closeReview() {
    setReviewMode(null);
    reviewLauncher.current?.focus();
  }

  return (
    <div
      className={`session-page ${started ? "is-focused" : "is-welcome"}`}
      onKeyDown={(event) => {
        if (
          event.key === "Escape" &&
          (event.target as HTMLElement).closest(".tutor-panel, .welcome-tutor")
        )
          closeTutor();
        if (
          event.key === "Escape" &&
          (event.target as HTMLElement).closest(".lesson-review-panel")
        )
          closeReview();
      }}
    >
      {!started && (
        <aside className="session-navigation" aria-label="Workspace navigation">
          <Link to="/" className="session-brand">
            InSync.
          </Link>
          <p>WORKSPACE</p>
          <Link to="/">Home</Link>
          <Button
            onClick={() =>
              setNavigationNotice(
                "This preview contains one sample Data Structures lesson. Class enrollment is awaiting integration.",
              )
            }
          >
            My classes
          </Button>
          <Button
            onClick={() =>
              setNavigationNotice(
                "Study groups are awaiting the collaboration module.",
              )
            }
          >
            Study groups
          </Button>
          <Button
            onClick={() =>
              setNavigationNotice(
                "Learning progress is awaiting the evidence and progress services.",
              )
            }
          >
            My progress
          </Button>
          <p>SAMPLE CLASS</p>
          <strong>Data Structures</strong>
          <span>Binary search trees</span>
          {navigationNotice && <p role="status">{navigationNotice}</p>}
        </aside>
      )}
      <div className="session-main">
        {started ? (
          <header className="session-controls">
            <div className="session-course">
              <Button
                onClick={() => {
                  setStarted(false);
                  setTutorOpen(false);
                  setReviewMode(null);
                }}
              >
                ← Exit
              </Button>
              <strong>Data Structures</strong>
            </div>
            <nav aria-label="Lesson topics" className="topic-milestones">
              {lessons.map((lesson, index) => (
                <Button
                  key={lesson.title}
                  aria-current={topic === index ? "step" : undefined}
                  onClick={() => chooseTopic(index)}
                >
                  {lesson.title}
                </Button>
              ))}
            </nav>
            <span className="session-progress">
              {topic === null
                ? "Session started"
                : `Topic ${topic + 1} of ${lessons.length}`}
            </span>
          </header>
        ) : (
          <header className="session-welcome">
            <div>
              <p>Workspace / Data Structures</p>
              <h1>Your learning whiteboard</h1>
              <p>A fresh space for your next session.</p>
            </div>
            <Button
              onClick={() => {
                setStarted(true);
                setTutorOpen(false);
              }}
            >
              {visited.length ? "Resume session →" : "Start session →"}
            </Button>
          </header>
        )}
        {started && (
          <div
            className="session-study-actions"
            role="group"
            aria-label="Student tutoring tools"
          >
            <Button
              disabled={topic === null}
              onClick={(event) => {
                reviewLauncher.current = event.currentTarget;
                setTutorOpen(false);
                setReviewMode("check");
              }}
            >
              Check understanding
            </Button>
            <Button
              onClick={(event) => {
                reviewLauncher.current = event.currentTarget;
                setTutorOpen(false);
                setReviewMode("history");
              }}
            >
              Session history
            </Button>
          </div>
        )}
        <div className="session-canvas-area">
          <p className="session-disclosure">
            Sample lesson and prepared tutor replies · Work lasts until reload
            or leaving this screen.
          </p>
          <div hidden={!started || topic !== null}>
            <WhiteboardPreview
              sessionView
              tutorOpen={tutorOpen && started && topic === null}
              onOpenTutor={openTutor}
              onCloseTutor={closeTutor}
            />
          </div>
          {lessons.map(
            (lesson, index) =>
              visited.includes(index) && (
                <div key={lesson.title} hidden={!started || topic !== index}>
                  <WhiteboardPreview
                    sessionView
                    lesson={lesson}
                    tutorOpen={tutorOpen && started && topic === index}
                    onOpenTutor={openTutor}
                    onCloseTutor={closeTutor}
                  />
                </div>
              ),
          )}
          {!started && tutorOpen && (
            <aside className="welcome-tutor" aria-label="Tutor panel">
              <h2>Your pencil tutor</h2>
              <Button onClick={closeTutor}>Close tutor</Button>
              <p>
                Start or resume your session to ask about the sample lesson.
              </p>
            </aside>
          )}
          <button
            ref={launcher}
            type="button"
            className="tutor-launcher"
            aria-label={tutorOpen ? "Hide tutor" : "Open tutor"}
            aria-expanded={tutorOpen}
            onClick={() => {
              setReviewMode(null);
              setTutorOpen((open) => !open);
            }}
          >
            Ask tutor
          </button>
        </div>
        {started && topic !== null && (
          <nav className="lesson-pagination" aria-label="Lesson navigation">
            <Button
              onClick={() => {
                setTopic(null);
                setReviewMode(null);
              }}
            >
              Scratch board
            </Button>
            <Button
              disabled={topic === 0}
              onClick={() => chooseTopic(topic - 1)}
            >
              ← Previous topic
            </Button>
            <span>
              {visited.length} of {lessons.length} topics opened
            </span>
            <Button
              disabled={topic === lessons.length - 1}
              onClick={() => chooseTopic(topic + 1)}
            >
              Next topic →
            </Button>
          </nav>
        )}
        <StudentLessonReview
          mode={reviewMode}
          topic={topic}
          lessons={lessons}
          onClose={closeReview}
          onOpenTopic={chooseTopic}
        />
      </div>
    </div>
  );
}
