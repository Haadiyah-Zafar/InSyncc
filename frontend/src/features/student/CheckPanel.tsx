import { useEffect, useState } from "react";
import { api, type CheckResult, type TutorReply } from "../../lib/insync";

// Design V1 "06 Check understanding". The check question comes with each tutor
// answer; the server marks it (multiple choice, user decision 9 Dec 2026) and
// returns the new level (P0-05 F). The correct option is shown only afterwards.
export function CheckPanel({
  reply,
  onClose,
  onResult,
}: {
  reply: TutorReply | null;
  onClose: () => void;
  onResult: (result: CheckResult) => void;
}) {
  const [selected, setSelected] = useState<number | null>(null);
  const [result, setResult] = useState<CheckResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setSelected(null);
    setResult(null);
    setError(null);
  }, [reply?.interaction_id]);

  async function submit(choice: number | null) {
    if (!reply?.interaction_id) return;
    setBusy(true);
    setError(null);
    try {
      const marked = await api.answerCheck(reply.interaction_id, choice);
      setResult(marked);
      onResult(marked);
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Your answer could not be saved.",
      );
    } finally {
      setBusy(false);
    }
  }

  const question = reply?.check_question;
  return (
    <aside className="side-panel" aria-labelledby="check-heading">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 id="check-heading" className="display display-s">
          Check understanding
        </h2>
        <button
          type="button"
          className="b b-s b-qui"
          onClick={onClose}
          aria-label="Close check panel"
        >
          ✕
        </button>
      </div>
      {!question ? (
        <p className="muted-v1">
          Ask your tutor a question first. Every explanation ends with one check
          question for you here.
        </p>
      ) : (
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            void submit(selected);
          }}
        >
          <p>
            <strong>{question.question}</strong>
          </p>
          <fieldset
            className="stack"
            style={{ border: 0, padding: 0, margin: 0 }}
          >
            <legend className="caption">Choose one answer</legend>
            {question.options.map((option, index) => {
              const state =
                result && index === result.correct_option
                  ? " is-correct"
                  : result && index === result.selected_option
                    ? " is-wrong"
                    : "";
              return (
                <label key={option} className={`option${state}`}>
                  <input
                    type="radio"
                    name="check-option"
                    value={index}
                    checked={selected === index}
                    disabled={!!result || busy}
                    onChange={() => setSelected(index)}
                  />
                  <span>{option}</span>
                </label>
              );
            })}
          </fieldset>
          {error && (
            <p className="banner banner-danger" role="alert">
              {error}
            </p>
          )}
          {result ? (
            <div
              role="status"
              className={`banner ${result.correct ? "banner-success" : result.correct === false ? "banner-danger" : ""}`}
            >
              <strong>
                {result.correct === null
                  ? "Skipped. Nothing changes."
                  : result.correct
                    ? "Correct."
                    : `Not quite. The answer is “${question.options[result.correct_option]}”.`}
              </strong>{" "}
              You're on level {result.level}
              {result.correct_streak === 1
                ? ". One more correct answer moves you up a level."
                : "."}
            </div>
          ) : (
            <div className="row">
              <button
                type="submit"
                className="b b-pri"
                disabled={selected === null || busy}
              >
                {busy ? "Checking…" : "Submit answer"}
              </button>
              <button
                type="button"
                className="b b-txt"
                disabled={busy}
                onClick={() => void submit(null)}
              >
                Skip
              </button>
            </div>
          )}
        </form>
      )}
      <p className="caption">
        Two correct answers in a row raise your level; a wrong answer lowers it.
        Skipping changes nothing.
      </p>
    </aside>
  );
}
