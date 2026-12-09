import { useRef, useState } from "react";
import { Button } from "../../components/Button";

type Answer = {
  id: string;
  topic: number;
  title: string;
  question: string;
  text: string;
};

export function StudentLessonReview({
  mode,
  topic,
  lessons,
  onClose,
  onOpenTopic,
}: {
  mode: "check" | "history" | null;
  topic: number | null;
  lessons: { title: string; checkQuestion: string }[];
  onClose: () => void;
  onOpenTopic: (topic: number) => void;
}) {
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [notices, setNotices] = useState<Record<number, string>>({});
  const submitted = useRef<HTMLParagraphElement>(null);
  if (!mode) return null;
  const lesson = topic === null ? undefined : lessons[topic];
  const draft = topic === null ? "" : (drafts[topic] ?? "");
  return (
    <section
      className="lesson-review-panel"
      aria-label={
        mode === "check" ? "Check understanding" : "Session answer history"
      }
    >
      <header>
        <h2>
          {mode === "check" ? "Check understanding" : "Session answer history"}
        </h2>
        <Button onClick={onClose} aria-label="Close lesson review">
          ×
        </Button>
      </header>
      <p className="review-disclosure">
        Sample lesson · Answers remain here until reload or leaving this screen.
      </p>
      {mode === "check" && lesson && topic !== null ? (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const text = draft.trim();
            if (!text) return;
            setAnswers((previous) => [
              ...previous,
              {
                id: crypto.randomUUID(),
                topic,
                title: lesson.title,
                question: lesson.checkQuestion,
                text,
              },
            ]);
            setDrafts((previous) => ({ ...previous, [topic]: "" }));
            setNotices((previous) => ({
              ...previous,
              [topic]:
                "Answer recorded locally. Tutor grading and saved learning evidence are awaiting integration.",
            }));
            submitted.current?.focus();
          }}
        >
          <p>{lesson.title}</p>
          <h3>{lesson.checkQuestion}</h3>
          <label htmlFor="lesson-check-answer">Your reasoning</label>
          <textarea
            id="lesson-check-answer"
            autoFocus
            maxLength={2000}
            rows={6}
            value={draft}
            onChange={(event) =>
              setDrafts((previous) => ({
                ...previous,
                [topic]: event.target.value,
              }))
            }
          />
          <Button type="submit" disabled={!draft.trim()}>
            Submit practice answer
          </Button>
          <p ref={submitted} tabIndex={-1} role="status">
            {notices[topic] || "Explain your comparisons in your own words."}
          </p>
        </form>
      ) : mode === "check" ? (
        <p>Select a topic first to open its check question.</p>
      ) : null}
      {mode === "history" && (
        <>
          {answers.length === 0 ? (
            <p>
              No practice answers yet. Open a topic and choose Check
              understanding.
            </p>
          ) : (
            <ol>
              {answers.map((answer) => (
                <li key={answer.id}>
                  <h3>{answer.title}</h3>
                  <p>{answer.question}</p>
                  <p className="submitted-answer">{answer.text}</p>
                  <p>Awaiting Tutor assessment</p>
                  <Button onClick={() => onOpenTopic(answer.topic)}>
                    Return to {answer.title}
                  </Button>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  );
}
