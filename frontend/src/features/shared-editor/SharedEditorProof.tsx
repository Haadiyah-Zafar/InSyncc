import { useEffect, useRef, useState, type FormEvent } from "react";
import * as Y from "yjs";
import { WebsocketProvider } from "y-websocket";
import { Button } from "../../components/Button";
import { TextField } from "../../components/TextField";
import { applyTextChange } from "./textDiff";
import "./shared-editor.css";

/**
 * Two-window proof for issue #20: real Yjs documents over the FastAPI WebSocket backend, with
 * control enforced on the server. Development only; identity is a placeholder until #21.
 */

const SURFACES = ["python-editor", "whiteboard"] as const;
type Surface = (typeof SURFACES)[number];
const SURFACE_LABELS: Record<Surface, string> = {
  "python-editor": "Shared Python editor",
  whiteboard: "Shared whiteboard (text proof only)",
};
const NAME_PATTERN = /^[A-Za-z0-9_.-]{1,40}$/;
const SOCKET_BASE: string =
  import.meta.env.VITE_PROOF_WS_URL ?? "ws://127.0.0.1:8000";

type SurfaceControl = {
  holder: string | null;
  revision: number;
  rejected_writes: number;
};
type ControlState = Record<Surface, SurfaceControl>;

const ERROR_MESSAGES: Record<string, string> = {
  control_held: "Another person holds this surface.",
  not_holder: "Only the current holder can do that.",
  stale_control:
    "The control state changed. The screen has been updated; try again.",
  teacher_only: "Only a teacher can take control.",
  invalid_target: "Enter a valid name to pass control to.",
  unknown_operation: "That control request is not supported.",
  bad_message: "The server could not read that request.",
};

// Shown when the server refuses an edit. The codes are the approved contract (P0-09 C3).
const REJECTION_MESSAGES: Record<string, string> = {
  unauthorized:
    "Your edit was not saved: you do not hold control of this surface. Your copy has been rebuilt from the shared document.",
  stale_control:
    "Your edit was not saved: your control ended before the edit was sent. Your copy has been rebuilt from the shared document.",
  reconnect_required:
    "Your edit was not saved: you reconnected after losing control, so offline edits were discarded. Your copy has been rebuilt from the shared document.",
};

type Session = { user: string; teacher: boolean };

export function SharedEditorProof() {
  const [nameInput, setNameInput] = useState("");
  const [teacherInput, setTeacherInput] = useState(false);
  const [session, setSession] = useState<Session | null>(null);
  const [generation, setGeneration] = useState(0);
  const [texts, setTexts] = useState<Record<Surface, string>>({
    "python-editor": "",
    whiteboard: "",
  });
  const [control, setControl] = useState<ControlState | null>(null);
  const [passTargets, setPassTargets] = useState<Record<Surface, string>>({
    "python-editor": "",
    whiteboard: "",
  });
  const [notice, setNotice] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const docsRef = useRef<Record<Surface, Y.Doc> | null>(null);
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!session) return;
    const docs = {
      "python-editor": new Y.Doc(),
      whiteboard: new Y.Doc(),
    } as Record<Surface, Y.Doc>;
    docsRef.current = docs;
    const user = encodeURIComponent(session.user);
    const providers = SURFACES.map(
      (surface) =>
        new WebsocketProvider(
          `${SOCKET_BASE}/ws/proof/yjs/${user}`,
          surface,
          docs[surface],
        ),
    );
    const unobserve = SURFACES.map((surface) => {
      const ytext = docs[surface].getText("code");
      const update = () =>
        setTexts((previous) => ({ ...previous, [surface]: ytext.toString() }));
      ytext.observe(update);
      update();
      return () => ytext.unobserve(update);
    });
    const socket = new WebSocket(
      `${SOCKET_BASE}/ws/proof/control?user=${user}${session.teacher ? "&teacher=1" : ""}`,
    );
    socketRef.current = socket;
    socket.onopen = () => setConnected(true);
    socket.onclose = () => setConnected(false);
    socket.onmessage = (event: MessageEvent<string>) => {
      const message = JSON.parse(event.data) as {
        type: string;
        surfaces?: ControlState;
        code?: string;
        surface?: Surface;
      };
      if (message.type === "control" && message.surfaces) {
        setControl(message.surfaces);
      } else if (message.type === "error") {
        setNotice(
          ERROR_MESSAGES[message.code ?? ""] ?? "The request was refused.",
        );
      } else if (message.type === "rejected") {
        // The server refused an edit from this window. Its copy is now ahead of the shared
        // document, so discard it and rebuild from the server (P0-06 I).
        setNotice(
          REJECTION_MESSAGES[message.code ?? ""] ??
            REJECTION_MESSAGES.unauthorized,
        );
        setGeneration((value) => value + 1);
      }
    };
    return () => {
      unobserve.forEach((stop) => stop());
      providers.forEach((provider) => provider.destroy());
      socket.close();
      Object.values(docs).forEach((doc) => doc.destroy());
      docsRef.current = null;
      socketRef.current = null;
      setConnected(false);
    };
  }, [session, generation]);

  function send(payload: Record<string, unknown>) {
    const socket = socketRef.current;
    if (socket?.readyState === WebSocket.OPEN)
      socket.send(JSON.stringify(payload));
  }

  function join(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = nameInput.trim();
    if (!NAME_PATTERN.test(name)) {
      setNotice("Use 1 to 40 letters, digits, dots, dashes or underscores.");
      return;
    }
    setNotice(null);
    setControl(null);
    setSession({ user: name, teacher: teacherInput });
  }

  function leave() {
    setSession(null);
    setControl(null);
    setTexts({ "python-editor": "", whiteboard: "" });
  }

  function onEdit(surface: Surface, value: string) {
    const docs = docsRef.current;
    if (!docs || !session) return;
    const ytext = docs[surface].getText("code");
    applyTextChange(ytext, ytext.toString(), value);
  }

  if (!session) {
    return (
      <section className="page">
        <p className="eyebrow">Issue #20 proof</p>
        <h1>Shared editing with server-enforced control</h1>
        <p>
          Open this page in two browser windows. Each window joins with its own
          name. Only the person holding control of a surface can change it, and
          every other window sees the change live.
        </p>
        <form onSubmit={join}>
          <TextField
            label="Your name"
            value={nameInput}
            onChange={(event) => setNameInput(event.target.value)}
            maxLength={40}
            required
            autoComplete="off"
            hint="Placeholder identity for this proof. Real sign-in comes with issue #21."
          />
          <label className="checkbox">
            <input
              type="checkbox"
              checked={teacherInput}
              onChange={(event) => setTeacherInput(event.target.checked)}
            />{" "}
            Join as a teacher (can take control at any time)
          </label>
          <p>
            <Button type="submit">Join</Button>
          </p>
        </form>
        {notice && (
          <p role="alert" className="field-error">
            {notice}
          </p>
        )}
      </section>
    );
  }

  return (
    <section className="page">
      <p className="eyebrow">Issue #20 proof</p>
      <h1>Shared editing: joined as {session.user}</h1>
      <p className="muted" role="status">
        {connected
          ? "Connected to the control channel."
          : "Connecting or disconnected."}
      </p>
      {notice && (
        <p role="alert" className="field-error">
          {notice}
        </p>
      )}
      <p>
        <Button onClick={leave}>Leave</Button>{" "}
        <Button onClick={() => setGeneration((value) => value + 1)}>
          Rebuild my copy
        </Button>
      </p>
      {SURFACES.map((surface) => {
        const state = control?.[surface];
        const holds = state?.holder === session.user;
        const label = SURFACE_LABELS[surface];
        return (
          <section
            key={surface}
            aria-labelledby={`${surface}-heading`}
            className="shared-surface"
          >
            <h2 id={`${surface}-heading`}>{label}</h2>
            <p>
              Holder: <strong>{state?.holder ?? "nobody"}</strong> · Revision{" "}
              {state?.revision ?? 0} · Rejected writes:{" "}
              {state?.rejected_writes ?? 0}
            </p>
            <label htmlFor={`${surface}-text`}>Document text</label>
            <textarea
              className="proof-editor"
              id={`${surface}-text`}
              rows={8}
              value={texts[surface]}
              readOnly={!holds}
              onChange={(event) => onEdit(surface, event.target.value)}
              spellCheck={false}
            />
            <p className="muted">
              {holds
                ? "You hold control: your edits are shared."
                : "Read-only until you hold control."}
            </p>
            <p>
              <Button
                onClick={() =>
                  send({ op: "request", surface, revision: state?.revision })
                }
                disabled={!state || state.holder !== null}
              >
                Request control
              </Button>{" "}
              <Button
                onClick={() =>
                  send({ op: "release", surface, revision: state?.revision })
                }
                disabled={!holds}
              >
                Release
              </Button>{" "}
              {session.teacher && (
                <Button
                  onClick={() =>
                    send({ op: "take", surface, revision: state?.revision })
                  }
                >
                  Take control as teacher
                </Button>
              )}
            </p>
            <div className="pass-control">
              <TextField
                label="Pass control to"
                value={passTargets[surface]}
                onChange={(event) =>
                  setPassTargets((previous) => ({
                    ...previous,
                    [surface]: event.target.value,
                  }))
                }
                maxLength={40}
                autoComplete="off"
              />
              <Button
                onClick={() =>
                  send({
                    op: "pass",
                    surface,
                    target: passTargets[surface].trim(),
                    revision: state?.revision,
                  })
                }
                disabled={!holds}
              >
                Pass control
              </Button>
            </div>
          </section>
        );
      })}
    </section>
  );
}
