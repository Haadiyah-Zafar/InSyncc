import { useEffect, useRef, useState, type FormEvent } from "react";
import { GROUP_CODE, GROUP_OUTPUT, GROUP_PROBLEM } from "../teacher/samples";

// Shared board and Python editor for a group (design V1 "08 Shared group
// workspace" and "T06 Observe a live group"). Each surface has its own control
// holder (P0-06 H1: pass-on, release, teacher take-over). Sample state only:
// the real Yjs surfaces, permission checks and runner come with #49-#53 and
// #64. Edit-control time-outs and request queues are still open.

export type Person = { key: string; name: string; colour: string };
export const LENA: Person = { key: "lena", name: "Lena", colour: "#7a5af8" };
export const OMAR: Person = { key: "omar", name: "Omar", colour: "#ff9d77" };
export const ALEX: Person = { key: "alex", name: "Alex", colour: "#009ef4" };

export type Step = { id: string; text: string; by: Person; moving?: boolean };
export const INITIAL_STEPS: Step[] = [
  { id: "s1", text: "total = 0", by: LENA },
  { id: "s2", text: "n = 3 → total = 3", by: ALEX },
  { id: "s3", text: "n = 5 → total = 8", by: OMAR, moving: true },
];

type Surface = "board" | "code";
type Holder = { name: string; you: boolean } | null;

export function SharedSurfaces({
  viewer,
  you,
  steps,
  onAddStep,
  onActivity,
}: {
  viewer: "student" | "teacher";
  you: Person;
  steps: Step[];
  onAddStep?: (text: string) => void;
  onActivity?: (text: string) => void;
}) {
  const [surface, setSurface] = useState<Surface>("board");
  const [holders, setHolders] = useState<Record<Surface, Holder>>({
    board: { name: OMAR.name, you: false },
    code: null,
  });
  const previous = useRef<Record<Surface, Holder>>({ board: null, code: null });
  const [requested, setRequested] = useState<Surface | null>(null);
  const [code, setCode] = useState(GROUP_CODE);
  const [draft, setDraft] = useState("");
  const timer = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (timer.current) window.clearTimeout(timer.current);
    },
    [],
  );

  const holder = holders[surface];
  const youHold = holder?.you === true;
  const label = surface === "board" ? "whiteboard" : "Python editor";
  const holderText = (s: Surface) => {
    const h = holders[s];
    if (!h) return "Free · nobody editing";
    return h.you ? "You’re editing" : `${h.name} is editing`;
  };

  function give(s: Surface, to: Holder, activity: string) {
    previous.current = { ...previous.current, [s]: holders[s] };
    setHolders((current) => ({ ...current, [s]: to }));
    onActivity?.(activity);
  }

  function request() {
    if (!holder) {
      give(surface, { name: you.name, you: true }, `You took ${label} control`);
      return;
    }
    setRequested(surface);
    const s = surface;
    const from = holder.name;
    // The holder passes control on (H1); here it happens after a moment.
    timer.current = window.setTimeout(() => {
      setRequested(null);
      give(
        s,
        { name: you.name, you: true },
        `${from} passed ${s === "board" ? "whiteboard" : "Python editor"} control to you`,
      );
    }, 1500);
  }

  function takeOver() {
    give(
      surface,
      { name: you.name, you: true },
      `Your teacher took ${label} control`,
    );
  }

  function handBack() {
    const back = viewer === "teacher" ? previous.current[surface] : null;
    give(
      surface,
      back ?? null,
      viewer === "teacher"
        ? `Control handed back to ${back?.name ?? "the group"}`
        : `You handed back ${label} control`,
    );
  }

  function addStep(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    onAddStep?.(draft.trim());
    setDraft("");
  }

  return (
    <section className="card stack shared-surfaces" aria-label="Shared work">
      <div className="row" role="group" aria-label="Shared surfaces">
        {(["board", "code"] as const).map((s) => (
          <button
            key={s}
            type="button"
            className="surface-tab"
            aria-pressed={surface === s}
            onClick={() => setSurface(s)}
          >
            <strong>{s === "board" ? "Whiteboard" : "Python editor"}</strong>{" "}
            <span className="caption">{holderText(s)}</span>
          </button>
        ))}
      </div>
      <div className="control-chip" role="status">
        <span>
          {holder ? (
            <>
              <strong>{holder.you ? "You" : holder.name}</strong>{" "}
              {holder.you ? "have" : "has"} {label} control
            </>
          ) : (
            <>Nobody is editing the {label}</>
          )}
        </span>
        {viewer === "student" &&
          !youHold &&
          (requested === surface ? (
            <button
              type="button"
              className="b b-s b-qui"
              onClick={() => {
                if (timer.current) window.clearTimeout(timer.current);
                setRequested(null);
              }}
            >
              Requested · cancel
            </button>
          ) : (
            <button type="button" className="b b-s b-sha" onClick={request}>
              Request control
            </button>
          ))}
        {viewer === "teacher" && !youHold && (
          <button type="button" className="b b-s b-sec" onClick={takeOver}>
            Take control
          </button>
        )}
        {youHold && (
          <button type="button" className="b b-s b-qui" onClick={handBack}>
            Hand back
          </button>
        )}
      </div>

      {surface === "board" ? (
        <div className="shared-board" aria-label="Shared board">
          <p className="eyebrow-v1">
            Shared board · {youHold ? "you’re editing" : "view only"}
          </p>
          <div className="problem-card">
            <p className="eyebrow-v1">
              {viewer === "teacher"
                ? "Problem · from you"
                : "Challenge · your teacher"}
            </p>
            <p>{GROUP_PROBLEM}</p>
          </div>
          <ol className="trace" aria-label="Placed steps">
            {steps.map((step) => (
              <li
                key={step.id}
                className="trace-step"
                style={{ borderColor: step.by.colour }}
              >
                <span className="mono">{step.text}</span>
                <span
                  className="name-tag"
                  style={{ background: step.by.colour }}
                >
                  {step.by.key === you.key ? "You" : step.by.name}
                  {step.moving && " · moving"}
                </span>
              </li>
            ))}
          </ol>
          {youHold && viewer === "student" && (
            <form className="row" onSubmit={addStep}>
              <label className="sr-only" htmlFor="new-step">
                Add a step
              </label>
              <input
                id="new-step"
                className="field"
                style={{ flex: "1 1 220px" }}
                placeholder="n = 2 → total = 10"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
              />
              <button
                type="submit"
                className="b b-s b-sha"
                disabled={!draft.trim()}
              >
                Place step
              </button>
            </form>
          )}
          <p className="caption">
            Outline colour shows who placed each item, and every item also
            carries a name tag.
            {viewer === "student" &&
              " Your personal board stays private — nothing here is copied into it."}
          </p>
        </div>
      ) : (
        <div className="stack" aria-label="Shared Python editor">
          <label className="sr-only" htmlFor="group-code">
            Python code
          </label>
          <textarea
            id="group-code"
            className="code-block code-editor"
            value={code}
            readOnly={!youHold}
            spellCheck={false}
            onChange={(e) => setCode(e.target.value)}
            rows={8}
          />
          <p className="caption">Last run by Lena · 2:39 PM · finished</p>
          <pre className="code-block" aria-label="Output">
            {GROUP_OUTPUT}
          </pre>
          <p className="caption">
            Running code is a separate permission from editing.
            {viewer === "teacher" &&
              " Whether a teacher can run code here is still to be decided."}
          </p>
        </div>
      )}
    </section>
  );
}
