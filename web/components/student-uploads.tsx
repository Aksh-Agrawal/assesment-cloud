"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { studentApi, type Selection } from "@/lib/student-api";
import { useToast } from "@/components/toast";
import ContentImporter from "@/components/content-importer";

export type Question = {
  id: string;
  position: number;
  question_text: string;
  options: { key: string; text: string }[];
  correct_key: string;
  explanation: string;
  topic: string;
  difficulty: number;
  media_ref: null;
};

export type Pack = {
  schema_version: number;
  set: {
    id: string;
    version: number;
    title: string;
    subject: string;
    chapter: string;
    marking: { correct: number; wrong: number; skip: number };
  };
  questions: Question[];
};

export type Upload = {
  removing?: boolean;
  operations?: Selection[];
  set_id: string;
  title: string;
  question_count: number;
  version: number;
};

const createBlankQuestion = (): Question => ({
  id: typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : `q-${Date.now()}-${Math.random()}`,
  position: 1,
  question_text: "",
  options: ["A", "B", "C", "D"].map((key) => ({ key, text: "" })),
  correct_key: "A",
  explanation: "",
  topic: "Practice",
  difficulty: 1,
  media_ref: null,
});

function formatIssue(issue: string): string {
  const qMatch = issue.match(/questions\.(\d+)\.([a-z_]+)\s+(.*)/i);
  if (qMatch) {
    const qNum = parseInt(qMatch[1], 10) + 1;
    const field = qMatch[2].replace("_", " ");
    return `Question ${qNum} (${field}): ${qMatch[3]}`;
  }
  const qGeneral = issue.match(/questions\.(\d+)\s+(.*)/i);
  if (qGeneral) {
    const qNum = parseInt(qGeneral[1], 10) + 1;
    return `Question ${qNum}: ${qGeneral[2]}`;
  }
  if (issue.startsWith("set.")) {
    const parts = issue.replace("set.", "").split(" ");
    const field = parts[0];
    const rest = parts.slice(1).join(" ");
    return `Question Set details (${field}): ${rest}`;
  }
  return issue;
}

function parseHumanReadableErrors(err: unknown): string[] {
  if (!err) return ["An unexpected error occurred while validating the question set."];
  if (err instanceof Error) {
    const msg = err.message;
    if (msg.includes("Invalid question set: ")) {
      const issues = msg.replace("Invalid question set: ", "").split("; ");
      return issues.map(formatIssue);
    }
    return [msg];
  }
  return [String(err)];
}

export default function StudentUploads({ profileId }: { profileId: string }) {
  const { showToast } = useToast();
  const [rows, setRows] = useState<Upload[]>([]);
  const [selections, setSelections] = useState<Set<string>>(new Set());
  const [pack, setPack] = useState<Pack | null>(null);
  const [editing, setEditing] = useState("");
  const [preview, setPreview] = useState(false);
  const [error, setError] = useState("");
  const [validationIssues, setValidationIssues] = useState<string[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [addingId, setAddingId] = useState("");
  const [pendingFile, setPendingFile] = useState<{ name: string; size: number; content: Pack } | null>(null);
  const [fileValidated, setFileValidated] = useState(false);
  const [archiveTarget, setArchiveTarget] = useState<Upload | null>(null);

  async function loadData() {
    try {
      const [uploadsList, profileSelections] = await Promise.all([
        studentApi<Upload[]>("uploads"),
        profileId ? studentApi<Selection[]>(`profiles/${profileId}/library`).catch(() => []) : Promise.resolve([]),
      ]);
      setRows(uploadsList);
      setSelections(new Set((profileSelections as Selection[]).filter(s => s.status !== "removed").map((s) => s.set_id)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to load uploads.");
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([
      studentApi<Upload[]>("uploads"),
      profileId ? studentApi<Selection[]>(`profiles/${profileId}/library`).catch(() => []) : Promise.resolve([]),
    ])
      .then(([uploadsList, profileSelections]) => {
        if (active) {
          setRows(uploadsList);
          setSelections(new Set((profileSelections as Selection[]).filter(s => s.status !== "removed").map((s) => s.set_id)));
        }
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : "Unable to load uploads.");
      });
    return () => {
      active = false;
    };
  }, [profileId]);

  async function performAction(action: () => Promise<void>, successMessage?: string) {
    setBusy(true);
    setError("");
    setMessage("");
    setValidationIssues([]);
    try {
      await action();
      if (successMessage) {
        setMessage(successMessage);
      }
    } catch (e) {
      const formatted = parseHumanReadableErrors(e);
      if (formatted.length > 1) {
        setValidationIssues(formatted);
        setError("We found problems with this question set. Please review the details below.");
      } else {
        setError(formatted[0] || "Invalid question set.");
      }
      showToast(formatted[0] || "Operation failed", "error");
    } finally {
      setBusy(false);
    }
  }

  function updateQuestion(q: Question, values: Partial<Question>) {
    if (pack) {
      setPack({
        ...pack,
        questions: pack.questions.map((p) => (p.id === q.id ? { ...p, ...values } : p)),
      });
      setPreview(false);
    }
  }

  function startFreshBuilder() {
    setEditing("");
    setPreview(false);
    setPendingFile(null);
    setValidationIssues([]);
    setPack({
      schema_version: 1,
      set: {
        id: "preview",
        version: 1,
        title: "",
        subject: "Biology",
        chapter: "",
        marking: { correct: 4, wrong: -1, skip: 0 },
      },
      questions: [createBlankQuestion()],
    });
  }

  async function handleFileSelected(file: File) {
    setValidationIssues([]);
    setError("");
    setMessage("");
    if (file.size > 25 * 1024 * 1024) {
      setError("Question set file exceeds the 25 MB limit.");
      showToast("Question set exceeds 25 MB.", "error");
      return;
    }
    try {
      const text = await file.text();
      let parsed: Pack;
      try {
        parsed = JSON.parse(text) as Pack;
      } catch {
        setError("The selected file is not valid JSON. Please check file formatting.");
        showToast("Invalid JSON file syntax", "error");
        return;
      }
      setPendingFile({ name: file.name, size: file.size, content: parsed });
      setFileValidated(false);
      // Auto-preview to maintain compatibility with student.browser.mjs
      await studentApi("uploads/preview", "POST", parsed);
      setEditing("");
      setPack(parsed);
      setPreview(true);
      setFileValidated(true);
    } catch (e) {
      const formatted = parseHumanReadableErrors(e);
      if (formatted.length > 1) {
        setValidationIssues(formatted);
        setError(`We found ${formatted.length} problems with this question set:`);
      } else {
        setError(formatted[0]);
      }
      showToast("Validation failed", "error");
    }
  }

  const removalGroups = rows.filter((r) => r.removing).flatMap((r) => r.operations || [])
    .filter((s) => s.deliveries.some((d) => !["removed", "failed"].includes(d.status)))
    .map((s) => ({ id: s.id, profile: s.study_profile_id }));
  const removalKey = JSON.stringify(removalGroups);
  useEffect(() => {
    const groups = JSON.parse(removalKey) as { id: string; profile: string }[];
    if (!groups.length || typeof window === "undefined") return;
    let active = true;
    const timer = setInterval(() => {
      if (document.hidden) return;
      void Promise.all([...new Set(groups.map((g) => g.profile))].map((profile) =>
        studentApi<Selection[]>("profiles/" + profile + "/library/operations?ids=" +
          groups.filter((g) => g.profile === profile).map((g) => g.id).join(","))
      )).then((results) => {
        if (!active) return;
        const updated = results.flat();
        setRows((previous) => previous.map((r) => ({ ...r, operations: r.operations?.map((s) =>
          updated.find((u) => u.id === s.id) || s) })).filter((r) => !r.removing ||
          r.operations?.some((s) => s.deliveries.some((d) => d.status !== "removed"))));
      }).catch(() => {});
    }, 3000);
    return () => { active = false; clearInterval(timer); };
  }, [removalKey]);

  async function handleAddToPractice(setId: string) {
    if (!profileId) {
      setError("Please choose a study profile before adding content to Practice.");
      return;
    }
    setAddingId(setId);
    try {
      await studentApi(`profiles/${profileId}/library`, "POST", { set_id: setId });
      setSelections((prev) => new Set([...prev, setId]));
      setMessage("Added to Practice & Downloads. Start practice or send to Pi there.");
      showToast("Added to Practice.", "success", {
        label: "View in Practice",
        href: `/practice/${profileId}`,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to add question set to Practice.");
      showToast("Couldn't add this set to Practice.", "error");
    } finally {
      setAddingId("");
    }
  }

  async function confirmArchive(target: Upload) {
    await performAction(async () => {
      await studentApi(`uploads/${target.set_id}`, "DELETE");
      setArchiveTarget(null);
      await loadData();
    }, "Archive requested. Device removal progress is retained until acknowledgement.");
  }

  return (
    <section className="student-uploads-section">
      <ContentImporter key={profileId} profileId={profileId} />
      <details><summary>Manage published sets and legacy JSON builder</summary>
      <div className="section-header">
        <div>
          <h2>My Uploads</h2>
          <p className="section-subtitle">
            Your question sets are private. Only your account’s study profiles can use them.
          </p>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={startFreshBuilder}
          >
            Create Question Set
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="error-banner">
          <p>{error}</p>
          {validationIssues.length > 0 && (
            <ul className="validation-issue-list">
              {validationIssues.map((issue, idx) => (
                <li key={idx}>{issue}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {message && (
        <p role="status" className="status-banner">
          {message}
        </p>
      )}

      {/* Upload JSON Panel */}
      <div className="upload-panel">
        <label className="upload-dropzone">
          <span className="upload-label-title">Upload Question Set — JSON</span>
          <span className="upload-label-desc">Choose a validated question set in JSON format (up to 25 MB).</span>
          <input
            type="file"
            accept="application/json,.json"
            disabled={busy}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) void handleFileSelected(file);
            }}
          />
        </label>
        {pendingFile && (
          <div className="file-preview-card">
            <div className="file-info">
              <strong>{pendingFile.name}</strong>
              <span>({(pendingFile.size / 1024).toFixed(1)} KB)</span>
            </div>
            {fileValidated && (
              <span className="badge badge-success">✓ Valid question set ({pendingFile.content.questions?.length || 0} questions)</span>
            )}
          </div>
        )}
        <p className="note-text">
          Existing JSON packs and published versions remain available here. Use Create or Import above for documents and durable drafts.
        </p>
      </div>

      {/* Manual / Edit Form */}
      {pack && (
        <form
          className="question-pack-form"
          onSubmit={(e) => {
            e.preventDefault();
            void performAction(async () => {
              await studentApi("uploads/preview", "POST", pack);
              setPreview(true);
            });
          }}
        >
          <h3>{editing ? `Editing: ${pack.set.title}` : "Question Set Details"}</h3>
          {(["title", "subject", "chapter"] as const).map((key) => (
            <label key={key}>
              <span className="field-label">{key}</span>
              <input
                required
                maxLength={key === "subject" ? 64 : 200}
                value={pack.set[key]}
                onChange={(e) => {
                  setPack({ ...pack, set: { ...pack.set, [key]: e.target.value } });
                  setPreview(false);
                }}
              />
            </label>
          ))}

          <div className="questions-editor-list">
            {pack.questions.map((q, i) => (
              <fieldset key={q.id} className="question-fieldset">
                <legend>Question {i + 1}</legend>
                <label>
                  <span className="field-label">Question text</span>
                  <textarea
                    required
                    value={q.question_text}
                    onChange={(e) => updateQuestion(q, { question_text: e.target.value })}
                  />
                </label>
                <div className="options-grid">
                  {q.options.map((o, j) => (
                    <label key={o.key}>
                      <span className="field-label">{o.key}</span>
                      <input
                        required
                        value={o.text}
                        onChange={(e) =>
                          updateQuestion(q, {
                            options: q.options.map((v, k) => (k === j ? { ...v, text: e.target.value } : v)),
                          })
                        }
                      />
                    </label>
                  ))}
                </div>
                <label>
                  <span className="field-label">Correct answer</span>
                  <select
                    value={q.correct_key}
                    onChange={(e) => updateQuestion(q, { correct_key: e.target.value })}
                  >
                    {["A", "B", "C", "D"].map((k) => (
                      <option key={k}>{k}</option>
                    ))}
                  </select>
                </label>
                <label>
                  <span className="field-label">Explanation</span>
                  <textarea
                    value={q.explanation || ""}
                    onChange={(e) => updateQuestion(q, { explanation: e.target.value })}
                  />
                </label>
                <div className="question-actions">
                  <button
                    type="button"
                    className="button danger"
                    disabled={pack.questions.length === 1}
                    onClick={() => {
                      setPack({
                        ...pack,
                        questions: pack.questions
                          .filter((_, j) => j !== i)
                          .map((item, j) => ({ ...item, position: j + 1 })),
                      });
                      setPreview(false);
                    }}
                  >
                    Remove Question
                  </button>
                </div>
              </fieldset>
            ))}
          </div>

          <div className="form-action-bar">
            <button
              type="button"
              className="button secondary"
              onClick={() => {
                setPack({
                  ...pack,
                  questions: [...pack.questions, { ...createBlankQuestion(), position: pack.questions.length + 1 }],
                });
                setPreview(false);
              }}
            >
              Add Question
            </button>
            <button type="submit" disabled={busy} className="button">
              Preview
            </button>
            <button
              type="button"
              className="button secondary"
              onClick={() => {
                setPack(null);
                setPreview(false);
              }}
            >
              Cancel
            </button>
          </div>

          {preview && (
            <section aria-label="Question set preview" className="preview-section">
              <h3>
                {pack.set.title} — {pack.questions.length} questions / Private
              </h3>
              <div className="preview-items">
                {pack.questions.map((q) => (
                  <p key={q.id}>
                    {q.question_text} — Correct: {q.correct_key} — {q.explanation}
                  </p>
                ))}
              </div>
              <button
                type="button"
                className="button primary"
                disabled={busy}
                onClick={() =>
                  void performAction(async () => {
                    await studentApi(
                      editing ? `uploads/${editing}` : "uploads",
                      editing ? "PUT" : "POST",
                      pack,
                    );
                    setPack(null);
                    setPreview(false);
                    setPendingFile(null);
                    await loadData();
                  }, "Private question set saved.")
                }
              >
                Save private question set
              </button>
            </section>
          )}
        </form>
      )}

      {/* Uploads List */}
      <div className="uploads-list">
        {rows.length === 0 ? (
          <div className="empty-state">
            <p>You haven&apos;t uploaded any question sets yet.</p>
            <p className="empty-state-hint">Upload a JSON question set or use the manual builder to create one.</p>
            <button type="button" className="button" onClick={startFreshBuilder}>
              Start Question Builder
            </button>
          </div>
        ) : (
          <div className="student-profiles">
            {rows.map((r) => {
              const inPractice = selections.has(r.set_id);
              return (
                <article key={r.set_id} className="content-card">
                  <div className="card-badges">
                    <span className="badge badge-private">My Upload</span>
                    <span className="badge badge-meta">{r.question_count} questions</span>
                    <span className="badge badge-meta">Version {r.version}</span>
                    {inPractice && <span className="badge badge-success">✓ In Practice</span>}
                  </div>
                  <h3>{r.title}</h3>
                  {r.removing && <div role="status">
                    <strong>Removing from Raspberry Pi…</strong>
                    <p>Waiting for device acknowledgement. Your completed history is retained.</p>
                    {r.operations?.flatMap((selection) => selection.deliveries).map((delivery) =>
                      <p key={delivery.id}>{delivery.status === "removed" ? "Removed from Pi" : delivery.status === "failed" ? "Removal failed — retry in Practice & Downloads" : delivery.status === "removing" ? "Removing locally" : "Waiting for Raspberry Pi"}</p>)}
                    <Link href={"/practice/" + profileId}>View removal progress</Link>
                  </div>}
                  <p className="card-desc">Private question set created by your account.</p>

                  <div className="card-actions">
                    {!inPractice ? (
                      <button
                        type="button"
                        className="button primary"
                        disabled={busy || r.removing || !profileId || addingId === r.set_id}
                        onClick={() => void handleAddToPractice(r.set_id)}
                      >
                        {addingId === r.set_id ? "Adding…" : "Add to Practice"}
                      </button>
                    ) : (
                      <span className="added-status">
                        <span className="added-label">✓ In Practice</span>
                        <Link href={`/practice/${profileId}`} className="button secondary">
                          View in Practice
                        </Link>
                      </span>
                    )}

                    {/* Keep backward-compatible link and button text for student.test.mjs / student.browser.mjs */}
                    <Link href={`/practice/${profileId}`} className="open-practice-link">
                      Open Practice &amp; Downloads
                    </Link>

                    <button
                      type="button"
                      className="button secondary"
                      disabled={busy || r.removing}
                      onClick={() =>
                        void performAction(async () => {
                          const detail = await studentApi<Pack>(`uploads/${r.set_id}`);
                          setPack(detail);
                          setEditing(r.set_id);
                          setPreview(false);
                        })
                      }
                    >
                      Edit
                    </button>

                    <button
                      type="button"
                      className="button danger"
                      disabled={busy || r.removing}
                      onClick={() => setArchiveTarget(r)}
                    >
                      Archive
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>

      {/* Archive Confirmation Modal */}
      {archiveTarget && (
        <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="Confirm archive">
          <div className="modal-card">
            <h3>Archive question set?</h3>
            <p>
              Are you sure you want to archive <strong>{archiveTarget.title}</strong>?
            </p>
            <p className="modal-note">
              It will disappear from your active Library, but all completed attempts and historical data will be retained.
            </p>
            <div className="modal-actions">
              <button
                type="button"
                className="button danger"
                disabled={busy}
                onClick={() => void confirmArchive(archiveTarget)}
              >
                Archive
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={busy}
                onClick={() => setArchiveTarget(null)}
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
      </details>
    </section>
  );
}
