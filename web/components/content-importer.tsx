"use client";
/* eslint-disable @next/next/no-img-element -- Private image previews use authorized same-origin requests. */

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { studentApi } from "@/lib/student-api";
import styles from "./content-importer.module.css";

type Candidate = {
  id: string; position: number; question_text: string; question_type: "mcq" | "numeric" | "descriptive";
  options: { key: string; text: string }[]; correct_key: string; explanation: string;
  subject: string; chapter: string; topic: string; difficulty: number;
  source_filename: string; source_page: number | null; source_number: string;
  warnings: string[]; reviewed: boolean; media_ids: string[];
};
type Metadata = { title: string; subject: string; chapter: string; exam_context: string; language: string; source: string; marking?: Record<string, number> | null };
type Draft = { metadata: Metadata; questions: Candidate[]; source_text?: string; headers?: string[] };
type Job = { id: string; profile_id: string; status: string; revision: number; draft: Draft; warnings: string[];
  error_message: string | null; result_set_id: string | null; resource_id: string | null;
  assets: { id: string; filename: string; mime_type: string; retained: boolean }[] };
type Summary = { id: string; title: string; status: string; question_count: number };
const blank = (): Candidate => ({ id: "q-" + crypto.randomUUID().replaceAll("-", ""), position: 1,
  question_text: "", question_type: "mcq", options: Array.from("ABCD", key => ({ key, text: "" })),
  correct_key: "", explanation: "", subject: "", chapter: "", topic: "", difficulty: 1,
  source_filename: "", source_page: null, source_number: "", warnings: [], reviewed: false, media_ids: [] });
const columnFields = ["question_text", "option_a", "option_b", "option_c", "option_d", "correct_key", "explanation", "subject", "chapter", "topic", "difficulty"];

async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(path, { method, cache: "no-store", credentials: "same-origin",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : data.detail?.message || "Unable to save. Your review is still here; try again.");
  return data;
}

export default function ContentImporter({ profileId, token, initialJobId }: { profileId?: string; token?: string; initialJobId?: string }) {
  const base = token ? `/api/mobile-upload/${token}/imports` : `/api/student/profiles/${profileId}/imports`;
  const [job, setJob] = useState<Job | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [rows, setRows] = useState<Summary[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [listRefresh, setListRefresh] = useState(0);
  const [mode, setMode] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [answerKeys, setAnswerKeys] = useState<File[]>([]);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [progress, setProgress] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [page, setPage] = useState(0);
  const [published, setPublished] = useState(false);
  const [inPractice, setInPractice] = useState(false);
  const [deliveryQueued, setDeliveryQueued] = useState(false);
  const uploadKey = useRef("");
  const request = useRef<XMLHttpRequest | null>(null);
  const ready = job && ["needs_review", "failed"].includes(job.status);
  const completed = job && ["published", "resource"].includes(job.status);
  const processing = job && ["queued", "processing"].includes(job.status);
  const jobId = job?.id;

  useEffect(() => {
    if (!token && !profileId) return;
    let active = true;
    api<{ items: Summary[]; next_offset: number | null }>(base).then(data => {
      if (active) { setRows(data.items); setNext(data.next_offset); }
    }).catch(e => { if (active) setError(e.message); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [base, token, profileId, listRefresh]);

  useEffect(() => {
    if (!initialJobId) return;
    let active = true;
    api<Job>(`${base}/${initialJobId}`).then(data => { if (active) { setJob(data); setDraft(data.draft); } })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [base, initialJobId]);

  useEffect(() => {
    if (!processing || !jobId) return;
    let active = true;
    const timer = setInterval(() => {
      void api<Job>(`${base}/${jobId}`).then(data => {
        if (active) { setJob(data); setDraft(data.draft); setError(""); }
      }).catch(e => { if (active) setError(e.message); });
    }, 2500);
    return () => { active = false; clearInterval(timer); };
  }, [base, jobId, processing]);

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (dirty) event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  async function action(callback: () => Promise<void>) {
    setBusy(true); setError(""); setMessage("");
    try { await callback(); } catch (e) { setError(e instanceof Error ? e.message : "Please try again."); }
    finally { setBusy(false); }
  }
  function accept(data: Job) { setJob(data); setDraft(data.draft); setDirty(false); }
  function editQuestion(id: string, patch: Partial<Candidate>) {
    setDraft(old => old && ({ ...old, questions: old.questions.map(q => q.id === id ? { ...q, reviewed: false, ...patch } : q) }));
    setDirty(true);
  }
  function updateQuestions(questions: Candidate[]) {
    setDraft(old => old && ({ ...old, questions: questions.map((q, i) => ({ ...q, position: i + 1 })) })); setDirty(true);
  }
  async function save(): Promise<Job> {
    const data = await api<Job>(`${base}/${job!.id}`, "PUT", { revision: job!.revision, draft });
    accept(data); setMessage("Draft saved. You can return to it later."); return data;
  }
  async function create(manual = false) {
    const body = new FormData();
    if (!manual) {
      files.forEach(file => body.append("files", file));
      answerKeys.forEach(file => body.append("answer_keys", file));
    }
    body.append("mapping", JSON.stringify(mapping));
    if (!uploadKey.current) uploadKey.current = crypto.randomUUID();
    await action(() => new Promise<void>((resolve, reject) => {
      const xhr = new XMLHttpRequest(); request.current = xhr;
      xhr.open("POST", base); xhr.setRequestHeader("Idempotency-Key", uploadKey.current); xhr.timeout = 90000;
      xhr.upload.onprogress = event => { if (event.lengthComputable) setProgress(Math.round(event.loaded / event.total * 100)); };
      xhr.onload = () => {
        setProgress(null);
        try {
          const data = JSON.parse(xhr.responseText);
          if (xhr.status >= 400) throw new Error(typeof data.detail === "string" ? data.detail : data.detail?.message || "Upload failed. Retry the same files.");
          accept(data); setPage(0); resolve();
        } catch (e) { reject(e); }
      };
      xhr.onerror = xhr.ontimeout = () => { setProgress(null); reject(new Error("Upload interrupted. Retry the same files; this will not create a duplicate import.")); };
      xhr.onabort = () => { setProgress(null); reject(new Error("Upload stopped. Retry or resume the draft if it was already saved.")); };
      setProgress(0); xhr.send(body);
    }));
  }
  async function publish(resource: boolean) {
    const saved = dirty ? await save() : job!;
    const result = await api<Job>(`${base}/${saved.id}/publish`, "POST", { revision: saved.revision, mode: resource ? "resource" : "assessment" });
    accept(result); setPublished(true); setMessage(resource ? "Private learning resource saved. This is ungraded." : "Private question set published and saved to My Library.");
  }
  async function open(id: string) { await action(async () => { accept(await api<Job>(`${base}/${id}`)); setPage(0); setPublished(false); setInPractice(false); setDeliveryQueued(false); }); }
  const total = draft?.questions.length || 0;
  const reviewPage = Math.min(page, Math.max(0, Math.ceil(total / 10) - 1));
  const invalid = draft?.questions.filter(q => !q.reviewed || !q.question_text.trim() || q.question_type === "descriptive" || q.media_ids.length ||
    (q.question_type === "mcq" && (!Array.from("ABCD").includes(q.correct_key) || q.options.length !== 4 || q.options.some(o => !o.text.trim()))) ||
    (q.question_type === "numeric" && !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(q.correct_key))).length || 0;

  return <section className={styles.root} aria-label="Create or Import">
    <h2>Create or Import</h2>
    <p>Bring your own questions, worksheets or notes. Everything stays private to your account.</p>
    <ol className={styles.stages} aria-label="Import stages">
      {["Choose", "Processing", "Review and edit", "Save or publish"].map((stage, i) => <li key={stage} aria-current={i === (completed ? 3 : processing ? 1 : job ? 2 : 0) ? "step" : undefined}>{stage}</li>)}
    </ol>
    {error && <div role="alert" className="error-banner"><p>{error}</p></div>}
    {message && <p role="status">{message}</p>}
    {!job && <>
      <div className={styles.choices}>
        {[["document", "Upload a Document"], ["photos", "Upload Photos"], ["spreadsheet", "Import a Spreadsheet"], ["manual", "Create Questions Manually"], ["json", "Import Existing JSON Pack"]].map(([value, label]) =>
          <button key={value} type="button" className="button secondary" aria-pressed={mode === value} disabled={busy || (!token && !profileId)} onClick={() => { setMode(value); setFiles([]); setAnswerKeys([]); uploadKey.current = ""; }}>{label}</button>)}
      </div>
      {mode && <div className={styles.panel}>
        {mode === "manual" ? <button className="button" disabled={busy} onClick={() => void create(true)}>Open question builder</button> : <>
          <label>{mode === "photos" ? "Photos in page order" : "Choose your file"}
            <input type="file" multiple={mode === "photos"} disabled={busy}
              accept={mode === "photos" ? ".png,.jpg,.jpeg,.webp" : mode === "spreadsheet" ? ".csv,.xlsx" : mode === "json" ? ".json" : ".pdf,.docx"}
              onChange={e => { setFiles(Array.from(e.target.files || [])); uploadKey.current = ""; }} /></label>
          <p>Up to 10 files and 20 MB total. Text recognition for scans and photos requires a configured server.</p>
          {files.length > 0 && <ol>{files.map((file, i) => <li key={`${file.name}-${i}`}>{file.name}
            <button type="button" className="button secondary" disabled={busy || i === 0} aria-label={`Move ${file.name} earlier`} onClick={() => { const changed = [...files]; [changed[i - 1], changed[i]] = [changed[i], changed[i - 1]]; setFiles(changed); uploadKey.current = ""; }}>Move earlier</button></li>)}</ol>}
          {mode !== "json" && <label>Separate answer key (optional PDF or DOCX)<input type="file" accept=".pdf,.docx" disabled={busy} onChange={e => { setAnswerKeys(Array.from(e.target.files || [])); uploadKey.current = ""; }} /></label>}
          {mode === "spreadsheet" && <p>{!token && <a href="/api/student/import-template.csv" download>Download sample CSV template</a>} Column aliases are detected automatically. You can map columns during review.</p>}
          <button className="button" disabled={busy || !files.length} onClick={() => void create()}>Upload and extract</button>
        </>}
      </div>}
      {progress !== null && <div role="status"><label>Uploading <progress max={100} value={progress} /> {progress}%</label><button type="button" className="button secondary" onClick={() => request.current?.abort()}>Stop upload</button></div>}
      {<div className={styles.panel}><h3>{token ? "Imports from this QR link" : "Recent drafts and imports"}</h3>
        <button className="button secondary" disabled={busy || loading} onClick={() => { setLoading(true); setError(""); setListRefresh(value => value + 1); }}>Refresh imports</button>
        {loading ? <div aria-busy="true" className={styles.skeleton}>Loading your drafts…</div> : rows.length ? rows.map(row => <article key={row.id}><h4>{row.title}</h4><p>{row.question_count} candidates · {row.status.replaceAll("_", " ")}</p><button className="button secondary" disabled={busy} onClick={() => void open(row.id)}>Open import</button></article>) : <p>No drafts yet. Choose a way to start above.</p>}
        {next !== null && <button className="button secondary" disabled={busy} onClick={() => void action(async () => { const data = await api<{ items: Summary[]; next_offset: number | null }>(`${base}?offset=${next}`); setRows(old => [...old, ...data.items]); setNext(data.next_offset); })}>More imports</button>}
      </div>}
    </>}
    {processing && <div className={styles.skeleton} role="status" aria-live="polite"><h3>{job.status === "queued" ? "Waiting to process" : "Reading your document"}</h3><p>Your original is saved. You can leave and resume this import later. Processing time depends on the document.</p><button className="button secondary" disabled={busy} onClick={() => void action(async () => accept(await api<Job>(`${base}/${job.id}/cancel`, "POST")))}>Cancel processing</button></div>}
    {job && !processing && job.status !== "cancelled" && draft && <>
      {job.warnings.length > 0 && <details className={styles.panel} open><summary>Extraction notes</summary><ul>{job.warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul></details>}
      {job.error_message && <div className="error-banner" role="alert"><p>{job.error_message}</p><button className="button secondary" disabled={busy} onClick={() => void action(async () => accept(await api<Job>(`${base}/${job.id}/retry`, "POST", { revision: job.revision })))}>Retry processing</button><p>You can also add questions manually or save the original as a learning resource.</p></div>}
      {!!draft.headers?.length && ready && <details className={styles.panel}><summary>Map spreadsheet columns</summary><p>Re-extraction is available before you save corrections.</p><div className={styles.grid}>{columnFields.map(field => <label key={field}>{field.replaceAll("_", " ")}<select value={mapping[field] || ""} onChange={e => setMapping(old => ({ ...old, [field]: e.target.value }))}><option value="">Detect automatically</option>{draft.headers!.map((h, i) => <option key={i} value={h}>{h}</option>)}</select></label>)}</div><button className="button secondary" disabled={busy || dirty} onClick={() => void action(async () => accept(await api<Job>(`${base}/${job.id}/retry`, "POST", { revision: job.revision, mapping })))}>Extract with these columns</button></details>}
      <fieldset className={styles.panel} disabled={busy || !!completed}><legend>Content details</legend><div className={styles.grid}>
        {(["title", "subject", "chapter", "exam_context", "language", "source"] as const).map(field => <label key={field}>{field.replaceAll("_", " ")}<input value={draft.metadata[field] || ""} maxLength={field === "subject" || field === "language" ? 64 : field === "exam_context" ? 100 : 200} onChange={e => { setDraft({ ...draft, metadata: { ...draft.metadata, [field]: e.target.value } }); setDirty(true); }} /></label>)}
      </div></fieldset>
      <p>{total} candidates found · {invalid} need review for graded practice. Check the original for missed questions.</p>
      {job.assets.length > 0 && <details className={styles.panel}><summary>Original sources and images</summary>{job.assets.filter(a => a.retained).map(asset => <div key={asset.id}><a href={`${base}/${job.id}/assets/${asset.id}`} download>{asset.filename}</a>{asset.mime_type.startsWith("image/") && <img className={styles.sourceImage} src={`${base}/${job.id}/assets/${asset.id}`} alt={`Original source: ${asset.filename}`} />}</div>)}</details>}
      {draft.questions.slice(reviewPage * 10, reviewPage * 10 + 10).map((q, localIndex) => {
        const index = reviewPage * 10 + localIndex;
        return <fieldset key={q.id} className={styles.panel} disabled={busy || !!completed}><legend>Question {index + 1}</legend>
          {q.source_filename && <p>Source: {q.source_filename}{q.source_page ? ` · page / row ${q.source_page}` : ""}{q.source_number ? ` · number ${q.source_number}` : ""}</p>}
          {q.warnings.length > 0 && <ul className={styles.warnings}>{q.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>}
          <label>Question text<textarea value={q.question_text} maxLength={12000} onChange={e => editQuestion(q.id, { question_text: e.target.value })} /></label>
          <label>Question type<select value={q.question_type} onChange={e => { const kind = e.target.value as Candidate["question_type"]; editQuestion(q.id, { question_type: kind, correct_key: "", options: kind === "mcq" ? blank().options : [] }); }}><option value="mcq">Single correct MCQ</option><option value="numeric">Numeric answer</option><option value="descriptive">Descriptive / ungraded</option></select></label>
          {q.question_type === "mcq" && <div className={styles.grid}>{q.options.map((option, i) => <label key={option.key}>Option {option.key}<input value={option.text} maxLength={6000} onChange={e => editQuestion(q.id, { options: q.options.map((o, j) => j === i ? { ...o, text: e.target.value } : o) })} /></label>)}</div>}
          {q.question_type === "mcq" ? <label>Correct answer<select aria-label="Correct answer" value={q.correct_key} onChange={e => editQuestion(q.id, { correct_key: e.target.value })}><option value="">Choose verified answer</option>{Array.from("ABCD", key => <option key={key}>{key}</option>)}</select></label> : q.question_type === "numeric" ? <label>Verified numeric answer<input value={q.correct_key} maxLength={64} onChange={e => editQuestion(q.id, { correct_key: e.target.value })} /></label> : <p>Ungraded: save as a learning resource or keep as a draft.</p>}
          {(!q.question_text.trim() || (q.question_type !== "descriptive" && !q.correct_key)) && <p className={styles.warnings}>This question needs text and a verified answer for graded practice.</p>}
          <label>Explanation<textarea value={q.explanation} maxLength={12000} onChange={e => editQuestion(q.id, { explanation: e.target.value })} /></label>
          <label>Attach image to this question (resource only)<input type="file" accept=".png,.jpg,.jpeg,.webp" onChange={e => {
            const file = e.target.files?.[0]; if (!file) return;
            void action(async () => {
              const saved = dirty ? await save() : job;
              const form = new FormData(); form.append("file", file);
              const response = await fetch(`${base}/${saved.id}/questions/${q.id}/image`, { method: "POST", body: form });
              const data = await response.json();
              if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Unable to attach image.");
              accept(data);
            });
          }} /></label>
          {q.media_ids.length > 0 && <p>Attached images are retained for resources. Graded Pi image imports require a media bundle and are not supported yet.</p>}
          <details><summary>Question classification</summary><div className={styles.grid}>{(["subject", "chapter", "topic"] as const).map(field => <label key={field}>{field}<input value={q[field]} maxLength={field === "subject" ? 64 : 200} onChange={e => editQuestion(q.id, { [field]: e.target.value })} /></label>)}<label>Difficulty<select value={q.difficulty} onChange={e => editQuestion(q.id, { difficulty: Number(e.target.value) })}>{[1, 2, 3, 4, 5].map(d => <option key={d}>{d}</option>)}</select></label></div></details>
          <label className={styles.check}><input type="checkbox" checked={q.reviewed} onChange={e => editQuestion(q.id, { reviewed: e.target.checked })} />I checked this question, any diagrams, and its answer against the source.</label>
          <div className={styles.actions}>
            <button className="button secondary" type="button" onClick={() => updateQuestions([...draft.questions.slice(0, index + 1), { ...q, id: blank().id, reviewed: false }, ...draft.questions.slice(index + 1)])}>Duplicate question</button>
            <button className="button secondary" type="button" disabled={index === 0} onClick={() => { const changed = [...draft.questions]; [changed[index - 1], changed[index]] = [changed[index], changed[index - 1]]; updateQuestions(changed); }}>Move up</button>
            <button className="button secondary" type="button" disabled={index === total - 1} onClick={() => { const changed = [...draft.questions]; [changed[index], changed[index + 1]] = [changed[index + 1], changed[index]]; updateQuestions(changed); }}>Move down</button>
            <button className="button secondary" type="button" onClick={() => updateQuestions(draft.questions.filter(item => item.id !== q.id))}>Delete question</button>
          </div>
        </fieldset>;
      })}
      {total > 10 && <nav aria-label="Question pages" className={styles.actions}><button className="button secondary" disabled={reviewPage === 0} onClick={() => setPage(reviewPage - 1)}>Previous questions</button><span>Page {reviewPage + 1} of {Math.ceil(total / 10)}</span><button className="button secondary" disabled={(reviewPage + 1) * 10 >= total} onClick={() => setPage(reviewPage + 1)}>Next questions</button></nav>}
      {ready && <div className={styles.panel}><div className={styles.actions}>
        <button className="button secondary" disabled={busy || total >= 500} onClick={() => { updateQuestions([...draft.questions, blank()]); setPage(Math.floor(total / 10)); }}>Add missed question</button>
        <button className="button secondary" disabled={busy} onClick={() => void action(async () => { await save(); })}>Save draft</button>
      </div><p role="status">{dirty ? "Unsaved changes. Save your draft before leaving." : "Draft saved."}</p>
        <details><summary>Preview and save</summary><h3>{draft.metadata.title || "Untitled"}</h3><p>{total} questions · Private · {invalid ? `${invalid} questions need review` : "All questions reviewed"}</p>
          <button className="button" disabled={busy || !total || !!invalid} onClick={() => void action(() => publish(false))}>Publish private question set</button>
          <p>Missing answers or descriptive material can be kept as an ungraded resource.</p><button className="button secondary" disabled={busy} onClick={() => void action(() => publish(true))}>Save as learning resource</button>
        </details>
      </div>}
      {completed && <div className={styles.panel} role="status"><h3>{job.status === "published" ? "Saved to My Library" : "Learning resource saved"}</h3>
        {job.status === "resource" ? <p>Ungraded material. It is available in your Library resources and is not a Raspberry Pi test.</p> : <p>Your immutable question set is ready. Add it to Practice for your study profile when you choose.</p>}
        {!token && <Link className="button" href={`/library/${job.profile_id}`}>Open in My Library</Link>}
        {job.result_set_id && !inPractice && <button className="button secondary" disabled={busy} onClick={() => void action(async () => {
          if (token) await api(`/api/mobile-upload/${token}/imports/${job.id}/practice`, "POST");
          else await studentApi(`profiles/${job.profile_id}/library`, "POST", { set_id: job.result_set_id });
          setInPractice(true); setMessage("Added to Practice. Choose Web practice or an authorized Raspberry Pi there.");
        })}>Add to Practice</button>}
        {inPractice && !token && <Link className="button secondary" href={`/practice/${job.profile_id}`}>Practice on Web or send to Pi</Link>}
        {inPractice && token && !deliveryQueued && <button className="button secondary" disabled={busy} onClick={() => void action(async () => {
          await api(`/api/mobile-upload/${token}/imports/${job.id}/deliver`, "POST"); setDeliveryQueued(true); setMessage("Waiting for device. Check installation progress on your Raspberry Pi.");
        })}>Send to linked Pi</button>}
        {deliveryQueued && <p>Waiting for device. Installation has not been acknowledged yet.</p>}
        {published && token && <p>You can also open My Library when signed into your account.</p>}
      </div>}
    </>}
    {job?.status === "cancelled" && <p role="status">Import cancelled. Your saved drafts remain in your account. Choose another file to start again.</p>}
    {job && <button className="button secondary" disabled={busy || dirty} onClick={() => { setJob(null); setDraft(null); setMode(""); uploadKey.current = ""; setPublished(false); setInPractice(false); setDeliveryQueued(false); setMessage(""); setError(""); setLoading(true); setListRefresh(value => value + 1); }}>Back to import choices</button>}
  </section>;
}
