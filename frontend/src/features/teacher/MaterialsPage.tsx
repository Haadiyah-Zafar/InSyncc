import {
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
} from "react";
import { api, type Material, type Topic } from "../../lib/insync";
import { useLoad } from "../student/useLoad";
import { NoClass, useTeacherClass } from "./TeacherLayout";

// Plain-language reasons for the processing codes (#27, #28).
export const FAILURE_REASON: Record<string, string> = {
  file_missing: "The stored file is missing. Upload it again.",
  file_changed: "The stored file changed after upload. Upload it again.",
  unreadable_file:
    "The file couldn't be read. Check it opens, then upload it again.",
  encrypted_file:
    "The PDF is password-protected. Remove the password and upload again.",
  no_text:
    "No text was found (a scanned PDF?). Upload a version with selectable text.",
  embedding_unavailable: "The AI service was busy. Retry in a few minutes.",
  storage_unavailable: "File storage was unavailable. Retry in a few minutes.",
  embedding_mismatch:
    "The AI service answered in an unexpected format. Retry later.",
  embedding_failed: "The AI service refused the request. Ask the InSync team.",
  embeddings_not_configured: "The AI service isn't set up on this server.",
  not_queued: "Processing couldn't start. Retry.",
};
const ACCEPT = ".pdf,.docx,.md,.markdown,.txt";
const MAX_BYTES = 10 * 1024 * 1024;

type Row = Material & { topic: Topic };

async function loadMaterials(
  classId: string,
): Promise<{ topics: Topic[]; rows: Row[] }> {
  const topics = await api.topics(classId);
  const lists = await Promise.all(
    topics.map(async (topic) =>
      (await api.materials(topic.topic_id)).map((m) => ({ ...m, topic })),
    ),
  );
  return {
    topics,
    rows: lists
      .flat()
      .sort((a, b) => b.uploaded_at.localeCompare(a.uploaded_at)),
  };
}

// Design V1 "T08 Materials": what the tutor can use (#27 upload and access,
// #28 processing). Statuses refresh every 4 s while a file is processing.
export function MaterialsPage() {
  const { current } = useTeacherClass();
  if (!current) return <NoClass />;
  return (
    <MaterialsView
      key={current.class_id}
      classId={current.class_id}
      name={current.name}
      archived={current.status === "archived"}
    />
  );
}

function MaterialsView({
  classId,
  name,
  archived,
}: {
  classId: string;
  name: string;
  archived: boolean;
}) {
  const [loaded, reload] = useLoad(() => loadMaterials(classId), [classId]);
  const [notice, setNotice] = useState<string | null>(null);
  const processing =
    loaded.state === "ready" &&
    loaded.data.rows.some((r) => r.status === "processing");
  useEffect(() => {
    if (!processing) return;
    const timer = setInterval(reload, 4000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [processing]);

  async function act(row: Row, action: "retry" | "delete" | "open") {
    try {
      if (action === "retry") {
        await api.retryMaterial(row.material_id);
        setNotice(`Processing “${row.title}” again.`);
      } else if (action === "delete") {
        if (
          !window.confirm(
            `Delete “${row.title}”? The tutor stops using it at once.`,
          )
        )
          return;
        await api.deleteMaterial(row.material_id);
        setNotice(`“${row.title}” was deleted.`);
      } else {
        const link = await api.downloadLink(row.material_id);
        window.open(link.url, "_blank");
        return;
      }
      reload();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "That didn't work.");
    }
  }

  return (
    <>
      <header className="stack">
        <p className="eyebrow-v1">{name} · what the tutor can use</p>
        <h1 className="display display-l">Materials</h1>
      </header>
      {notice && (
        <p className="banner" role="status">
          {notice}
        </p>
      )}
      <div className="split">
        <section className="card stack" aria-labelledby="files-heading">
          <h2 id="files-heading" className="display display-s">
            Uploaded files
          </h2>
          <p className="caption">
            The tutor answers only from ready files on the student's current
            topic.
          </p>
          {loaded.state === "loading" && <p className="caption">Loading…</p>}
          {loaded.state === "error" && (
            <p className="banner banner-danger" role="alert">
              {loaded.message}
            </p>
          )}
          {loaded.state === "ready" && loaded.data.rows.length > 0 && (
            <table className="table">
              <thead>
                <tr>
                  <th>File</th>
                  <th>Topic</th>
                  <th>Status</th>
                  <th>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {loaded.data.rows.map((row) => (
                  <tr key={row.material_id}>
                    <td>
                      <strong>{row.title}</strong>
                      <div className="caption mono">{row.file_name}</div>
                    </td>
                    <td>{row.topic.name}</td>
                    <td>
                      <StatusChip row={row} />
                    </td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        {row.status === "failed" && !archived && (
                          <button
                            type="button"
                            className="b b-s b-sec"
                            onClick={() => void act(row, "retry")}
                          >
                            Retry
                          </button>
                        )}
                        <button
                          type="button"
                          className="b b-s b-txt"
                          onClick={() => void act(row, "open")}
                        >
                          Open
                        </button>
                        {!archived && (
                          <button
                            type="button"
                            className="b b-s b-txt"
                            onClick={() => void act(row, "delete")}
                          >
                            Delete
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {loaded.state === "ready" && !loaded.data.rows.length && (
            <p className="muted-v1">No files yet. Upload one for a topic.</p>
          )}
        </section>
        {loaded.state === "ready" && (
          <UploadPanel
            topics={loaded.data.topics}
            disabled={archived}
            onUploaded={(m) => {
              const duplicate = loaded.data.rows.some(
                (r) => r.material_id === m.material_id,
              );
              setNotice(
                duplicate
                  ? `That file is already uploaded to this topic as “${m.title}”.`
                  : `“${m.title}” uploaded. It's being read now; you can keep working.`,
              );
              reload();
            }}
          />
        )}
      </div>
    </>
  );
}

function StatusChip({ row }: { row: Row }) {
  if (row.status === "ready")
    return <span className="chip chip-success">Ready</span>;
  if (row.status === "processing")
    return (
      <span className="chip chip-attention" role="status">
        Processing…
      </span>
    );
  return (
    <span className="stack" style={{ gap: 4 }}>
      <span className="chip chip-danger">Failed</span>
      <span className="caption">
        {FAILURE_REASON[row.processing_error ?? ""] ??
          "Processing failed. Retry."}
      </span>
    </span>
  );
}

function UploadPanel({
  topics,
  disabled,
  onUploaded,
}: {
  topics: Topic[];
  disabled: boolean;
  onUploaded: (m: Material) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [topicId, setTopicId] = useState(topics[0]?.topic_id ?? "");
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  function pick(next: File | null) {
    setError(null);
    if (next && next.size > MAX_BYTES) {
      setError("The file is larger than 10 MB.");
      return;
    }
    setFile(next);
    if (next && !title)
      setTitle(next.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "));
  }
  function drop(event: DragEvent) {
    event.preventDefault();
    setOver(false);
    pick(event.dataTransfer.files[0] ?? null);
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || !topicId) return;
    setBusy(true);
    setError(null);
    try {
      const material = await api.uploadMaterial(topicId, file, title);
      setFile(null);
      setTitle("");
      if (input.current) input.current.value = "";
      onUploaded(material);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The upload failed.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <aside className="card stack" aria-labelledby="upload-heading">
      <h2 id="upload-heading" className="display display-s">
        Upload
      </h2>
      {!topics.length ? (
        <p className="muted-v1">Add a topic on the Class page first.</p>
      ) : (
        <form className="stack" onSubmit={(e) => void submit(e)}>
          <div
            className={`dropzone${over ? " is-over" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={drop}
          >
            <span>Drop a file or</span>
            <button
              type="button"
              className="b b-s b-sec"
              disabled={disabled}
              onClick={() => input.current?.click()}
            >
              Choose file
            </button>
            <input
              ref={input}
              type="file"
              accept={ACCEPT}
              className="sr-only"
              aria-label="Choose a file to upload"
              onChange={(e) => pick(e.target.files?.[0] ?? null)}
            />
            <span className="caption">
              PDF, Word (DOCX), Markdown or plain text · up to 10 MB
            </span>
            {file && (
              <strong className="mono">
                {file.name} · {(file.size / 1024 / 1024).toFixed(1)} MB
              </strong>
            )}
          </div>
          <label htmlFor="material-title" className="caption">
            Title
          </label>
          <input
            id="material-title"
            className="field"
            value={title}
            maxLength={200}
            onChange={(e) => setTitle(e.target.value)}
          />
          <label htmlFor="material-topic" className="caption">
            Topic
          </label>
          <select
            id="material-topic"
            className="field"
            value={topicId}
            onChange={(e) => setTopicId(e.target.value)}
          >
            {topics.map((t) => (
              <option key={t.topic_id} value={t.topic_id}>
                {t.name}
              </option>
            ))}
          </select>
          {error && (
            <p className="banner banner-danger" role="alert">
              {error}
            </p>
          )}
          <button
            type="submit"
            className="b b-pri"
            disabled={disabled || busy || !file}
          >
            {busy ? "Uploading…" : "Upload"}
          </button>
        </form>
      )}
      <p className="caption">
        After upload the file is read and split into short sections so the tutor
        can quote it. You can keep working while that happens.
      </p>
    </aside>
  );
}
