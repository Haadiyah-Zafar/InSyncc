import { useState, type ReactNode } from "react";
import { Button } from "../../components/Button";
import {
  LEVELS,
  WEIGHTS,
  explainStep,
  isFallback,
  levelName,
  percent,
  recordAnswer,
  results,
  selectNext,
  startQuiz,
  type QuizState,
  type Selection,
} from "./model";
import {
  QUIZ_LENGTH,
  REPORT_EXAMPLE,
  SAMPLE_BANK,
  TOPIC,
  type SampleQuestion,
} from "./samples";
import "./quiz-preview.css";

type Mode = "try" | "report";
type Feedback = { correct: boolean; explanation: string };

function ProgressPanel({ state }: { state: QuizState }) {
  const result = results(state);
  return (
    <aside className="quiz-panel" aria-labelledby="quiz-panel-heading">
      <h2 id="quiz-panel-heading">How the quiz is adapting</h2>
      <section aria-label="Difficulty level">
        <p className="panel-label">
          Current level: <strong>{levelName(state.currentLevel)}</strong>
        </p>
        <ol className="level-ladder">
          {[...LEVELS].reverse().map((level) => (
            <li
              key={level}
              className={level === state.currentLevel ? "current" : undefined}
              aria-current={level === state.currentLevel ? "step" : undefined}
            >
              {levelName(level)}
              <span>weight {WEIGHTS[level]}</span>
            </li>
          ))}
        </ol>
        <p className="panel-note">
          {state.streakCorrect === null
            ? "Streak: none yet."
            : `Streak: ${state.streakCount} ${state.streakCorrect ? "correct" : "wrong"} in a row at this level.`}
        </p>
      </section>
      <dl className="score-grid">
        <div>
          <dt>Raw accuracy</dt>
          <dd>
            {result.attempted > 0 && `${result.correct}/${result.attempted} · `}
            {percent(result.correct, result.attempted)}
          </dd>
        </div>
        <div>
          <dt>Weighted score</dt>
          <dd>
            {result.totalWeight > 0 &&
              `${result.correctWeight}/${result.totalWeight} · `}
            {percent(result.correctWeight, result.totalWeight)}
          </dd>
        </div>
      </dl>
      <section aria-label="Weak concepts">
        <p className="panel-label">Weak concepts in this quiz</p>
        {result.weakConcepts.length === 0 ? (
          <p className="panel-note">None yet.</p>
        ) : (
          <ul className="weak-list">
            {result.weakConcepts.map((concept) => (
              <li key={concept}>{concept}</li>
            ))}
          </ul>
        )}
      </section>
      <section aria-label="Answer history">
        <p className="panel-label">Answers</p>
        {state.answers.length === 0 ? (
          <p className="panel-note">No answers yet.</p>
        ) : (
          <table className="history">
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Concept</th>
                <th scope="col">Level</th>
                <th scope="col">Result</th>
              </tr>
            </thead>
            <tbody>
              {state.answers.map((answer, index) => (
                <tr key={answer.questionId}>
                  <td>{index + 1}</td>
                  <td>{answer.concept}</td>
                  <td>
                    {levelName(answer.servedLevel)}
                    {isFallback(answer) && " (fallback)"}
                  </td>
                  <td className={answer.correct ? "right" : "wrong"}>
                    {answer.correct ? "Correct" : "Wrong"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </aside>
  );
}

function TryQuiz() {
  const [quiz, setQuiz] = useState(() => startQuiz());
  const [current, setCurrent] = useState<Selection<SampleQuestion> | null>(() =>
    selectNext(startQuiz(), SAMPLE_BANK),
  );
  const [picked, setPicked] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<Feedback | null>(null);

  const finished = quiz.answers.length >= QUIZ_LENGTH;

  function submit() {
    if (!current || picked === null) return;
    const correct = picked === current.question.answer;
    const next = recordAnswer(quiz, current.question, correct);
    setFeedback({ correct, explanation: explainStep(quiz, next) });
    setQuiz(next);
  }

  function nextQuestion() {
    setCurrent(selectNext(quiz, SAMPLE_BANK));
    setPicked(null);
    setFeedback(null);
  }

  function restart() {
    const fresh = startQuiz();
    setQuiz(fresh);
    setCurrent(selectNext(fresh, SAMPLE_BANK));
    setPicked(null);
    setFeedback(null);
  }

  const result = results(quiz);
  let body: ReactNode;
  if (finished && !feedback) {
    body = (
      <section className="quiz-card" aria-labelledby="quiz-done-heading">
        <h2 id="quiz-done-heading">Quiz complete</h2>
        <p>
          You answered {result.attempted} questions. Raw accuracy{" "}
          {percent(result.correct, result.attempted)}, weighted score{" "}
          {percent(result.correctWeight, result.totalWeight)}. Your next quiz
          would start at <strong>{levelName(result.finalLevel)}</strong>.
        </p>
        <Button onClick={restart}>Start again</Button>
      </section>
    );
  } else if (!current) {
    body = (
      <section className="quiz-card" aria-labelledby="quiz-wait-heading">
        <h2 id="quiz-wait-heading">Waiting for the teacher</h2>
        <p>
          No approved question is left at any level. In InSync the attempt
          pauses here until the teacher approves a new question. Your answers
          are kept.
        </p>
        <Button onClick={restart}>Start again</Button>
      </section>
    );
  } else {
    const question = current.question;
    body = (
      <section className="quiz-card" aria-labelledby="question-heading">
        <p className="question-meta">
          Question {quiz.answers.length + (feedback ? 0 : 1)} of {QUIZ_LENGTH}
          <span className={`level-tag ${question.difficulty}`}>
            {levelName(question.difficulty)}
          </span>
          <span className="concept-tag">
            {TOPIC}: {question.concept}
          </span>
        </p>
        {current.isFallback && (
          <p className="fallback-note">
            No unanswered {levelName(quiz.currentLevel)} question is left, so an
            approved {levelName(question.difficulty)} question is used.
          </p>
        )}
        <h2 id="question-heading">{question.prompt}</h2>
        {question.code && <pre className="question-code">{question.code}</pre>}
        <fieldset disabled={feedback !== null}>
          <legend className="quiz-visually-hidden">Choose one answer</legend>
          {question.options.map((option, index) => (
            <label
              key={option}
              className={`option${picked === index ? " picked" : ""}`}
            >
              <input
                type="radio"
                name="answer"
                checked={picked === index}
                onChange={() => setPicked(index)}
              />
              <code>{option}</code>
            </label>
          ))}
        </fieldset>
        {feedback ? (
          <>
            <div
              className={`feedback ${feedback.correct ? "right" : "wrong"}`}
              role="status"
            >
              <strong>
                {feedback.correct ? (
                  "Correct."
                ) : (
                  <>
                    Not quite. The right answer is{" "}
                    <code>{question.options[question.answer]}</code>
                  </>
                )}
              </strong>
              <span className="feedback-detail">{feedback.explanation}</span>
            </div>
            <Button onClick={finished ? () => setFeedback(null) : nextQuestion}>
              {finished ? "See results" : "Next question"}
            </Button>
          </>
        ) : (
          <Button onClick={submit} disabled={picked === null}>
            Submit answer
          </Button>
        )}
      </section>
    );
  }

  return (
    <div className="quiz-layout">
      {body}
      <ProgressPanel state={quiz} />
    </div>
  );
}

function ReportExample() {
  const [step, setStep] = useState(0);
  let state = startQuiz();
  const notes: string[] = [];
  for (const { question, correct } of REPORT_EXAMPLE.slice(0, step)) {
    const next = recordAnswer(state, question, correct);
    notes.push(explainStep(state, next));
    state = next;
  }
  const done = step === REPORT_EXAMPLE.length;
  const upcoming = REPORT_EXAMPLE[step];

  return (
    <div className="quiz-layout">
      <section className="quiz-card" aria-labelledby="report-heading">
        <h2 id="report-heading">Report example (§5.4)</h2>
        <p>
          A new student starts at Medium and answers six questions. Step through
          to see each rule apply.
        </p>
        {step === 0 ? (
          <p className="panel-note">No answers yet.</p>
        ) : (
          <ol className="report-steps">
            {notes.map((note, index) => (
              <li key={REPORT_EXAMPLE[index].question.id}>
                <strong>
                  {REPORT_EXAMPLE[index].question.concept},{" "}
                  {levelName(REPORT_EXAMPLE[index].question.difficulty)}:{" "}
                  {REPORT_EXAMPLE[index].correct ? "correct" : "wrong"}.
                </strong>{" "}
                {note}
              </li>
            ))}
          </ol>
        )}
        {done && (
          <p className="feedback right" role="status">
            Matches the report: raw 3/6 (50%), weighted 6/14 (43%), final level
            Medium, Concept B weak.
          </p>
        )}
        <div className="report-actions">
          <Button onClick={() => setStep(step + 1)} disabled={done}>
            {upcoming
              ? `Answer ${step + 1}: ${upcoming.question.concept} (${levelName(upcoming.question.difficulty)})`
              : "All six answered"}
          </Button>
          <Button
            className="quiz-secondary"
            onClick={() => setStep(0)}
            disabled={step === 0}
          >
            Reset
          </Button>
        </div>
      </section>
      <ProgressPanel state={state} />
    </div>
  );
}

export function QuizPreview() {
  const [mode, setMode] = useState<Mode>("try");
  return (
    <div className="quiz-page">
      <header className="quiz-heading">
        <div>
          <p className="eyebrow">Practice that adapts</p>
          <h1>Questions that adapt to you.</h1>
          <p>
            Two right answers in a row and the questions get harder. Two wrong
            answers in a row and they get easier. This is how the Quiz Agent
            chooses your next question.
          </p>
        </div>
        <span className="quiz-tag">Interactive preview</span>
      </header>
      <p className="quiz-notice">
        Sample questions on the {TOPIC} topic · No live Quiz Agent or
        AI-generated questions · Nothing is saved after you leave or reload this
        page.
      </p>
      <div className="mode-switch" role="group" aria-label="Preview mode">
        <Button aria-pressed={mode === "try"} onClick={() => setMode("try")}>
          Try the quiz
        </Button>
        <Button
          aria-pressed={mode === "report"}
          onClick={() => setMode("report")}
        >
          Report example
        </Button>
      </div>
      {mode === "try" ? <TryQuiz /> : <ReportExample />}
    </div>
  );
}
