"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import { studentApi } from "@/lib/student-api";
import { practiceClock, progressCounts, displayDuration, type Practice, type Progress } from "@/lib/practice";

type SaveBody = { revision: number; mutation_id: string; progress: Progress };
type Pending = { kind: "save"; body: SaveBody } | { kind: "submit"; body: { revision: number } };
type Setup = { title: string; version: number; question_count: number; profileName: string };
export default function BrowserPractice({ route }: { route: string[] }) {
  const router = useRouter();
  const setup = route[0] === "setup";
  const profileId = setup ? route[1] : "";
  const setId = setup ? route[2] : "";
  const assignmentId = setup ? route[3] : undefined;
  const attemptId = setup ? "" : route[0];
  const [pack, setPack] = useState<Setup | null>(null);
  const [draft, setDraft] = useState<Practice | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [retryAvailable, setRetryAvailable] = useState(false);
  const [pendingKind, setPendingKind] = useState<"save" | "submit">("save");
  const [loadVersion, setLoadVersion] = useState(0);
  const draftRef = useRef<Practice | null>(null);
  const busyRef = useRef(false);
  const clock = useRef(0);
  const pending = useRef<Pending | null>(null);
  const saveClock = useRef<() => void>(() => {});
  useEffect(() => {
    let active = true;
    async function load() {
      setError("");
      try {
        if (setup) {
          const [content, profile] = await Promise.all([
            assignmentId ? studentApi<(Setup & {assignment_id:string})[]>("profiles/" + profileId + "/institute-work").then(rows => {
              const item = rows.find(w => w.assignment_id === assignmentId); if (!item) throw new Error("Assignment unavailable"); return item;
            }) : studentApi<Setup>("library/" + encodeURIComponent(setId || "")),
            studentApi<{ name: string }>("profiles/" + profileId),
          ]);
          if (active) setPack({ ...content, profileName: profile.name });
        } else {
          const value = await studentApi<Practice>("practice/" + attemptId);
          if (!active) return;
          if (value.status === "completed") { router.replace("/history/" + value.attempt_id); return; }
          setDraft(value); draftRef.current = value; clock.current = practiceClock();
          pending.current = null; setRetryAvailable(false);
        }
      } catch (e) {
        if (active) setError(e instanceof ApiError && e.status < 500 ? e.message :
          "Connection interrupted. Your last confirmed progress is saved. Retry when connected.");
      }
    }
    void load();
    return () => { active = false; };
  }, [setup, profileId, setId, attemptId, loadVersion, router, assignmentId]);
  useEffect(() => {
    const timer = setInterval(() => saveClock.current(), 15000);
    return () => clearInterval(timer);
  }, []);

  async function start() {
    if (busyRef.current || !pack) return;
    busyRef.current = true; setBusy(true); setError("");
    const key = "practice-start:" + profileId + ":" + setId + ":" + (assignmentId || "personal");
    try {
      let id = sessionStorage.getItem(key);
      if (!id) { id = crypto.randomUUID(); sessionStorage.setItem(key, id); }
      const value = await studentApi<Practice>("profiles/" + profileId + "/practice/start", "POST",
        { attempt_id: id, set_id: setId, ...(assignmentId ? { institute_assignment_id: assignmentId } : {}) });
      sessionStorage.removeItem(key);
      router.push("/web-practice/" + value.attempt_id);
    } catch (e) {
      setError(e instanceof ApiError && e.status < 500 ? e.message :
        "Connection interrupted. Retry Start Practice when connected.");
    } finally { busyRef.current = false; setBusy(false); }
  }
  async function execute(operation: Pending) {
    if (busyRef.current) return;
    busyRef.current = true; setBusy(true); setError("");
    pending.current = operation; setPendingKind(operation.kind);
    try {
      if (operation.kind === "save") {
        const saved = await studentApi<Practice>("practice/" + attemptId, "PATCH", operation.body);
        draftRef.current = saved; setDraft(saved);
        if (saved.status === "completed") router.replace("/history/" + saved.attempt_id);
      } else {
        await studentApi("practice/" + attemptId + "/submit", "POST", operation.body);
        router.push("/history/" + attemptId);
      }
      pending.current = null; setRetryAvailable(false); clock.current = practiceClock();
    } catch (e) {
      setRetryAvailable(true);
      setError(e instanceof ApiError && e.status === 409 ? e.message :
        e instanceof ApiError && e.status < 500 ? e.message :
        "Connection interrupted. Your last confirmed progress is saved. Retry when connected.");
    } finally { busyRef.current = false; setBusy(false); }
  }
  function persist(progress: Progress) {
    const current = draftRef.current;
    if (!current || busyRef.current || pending.current) return;
    const elapsed = Math.max(0, Math.min(15000, Math.round(practiceClock() - clock.current)));
    progress.responses[current.progress.current_index].response_time_ms += elapsed;
    clock.current = practiceClock();
    const operation: Pending = { kind: "save", body: {
      revision: current.revision, mutation_id: crypto.randomUUID(), progress,
    }};
    // Pending changes stay visible, but are never labelled as confirmed before acknowledgement.
    setDraft({ ...current, progress });
    return execute(operation);
  }
  function change(update: (p: Progress) => void) {
    if (!draftRef.current) return;
    const progress = structuredClone(draftRef.current.progress);
    update(progress); persist(progress);
  }
  useEffect(() => {
    saveClock.current = () => {
      if (draftRef.current && !busyRef.current && !pending.current &&
          draftRef.current.progress.phase !== "submit_confirm" && document.visibilityState === "visible")
        persist(structuredClone(draftRef.current.progress));
    };
  });

  if (setup) return <section className="practice-runner"><h1>Test Setup</h1>
    {error && <p role="alert">{error}</p>}
    {pack && <><h2>{pack.title}</h2><p>Study profile: {pack.profileName}</p>
      <p>{pack.question_count} questions / Version {pack.version}</p>
      <p>Choose an answer, then record your confidence. You can mark questions for review and return before submitting.</p>
      <p>Practice is saved online. A connection is required to save and submit.</p>
      <button disabled={busy} onClick={() => void start()}>{busy ? "Starting..." : "Start Practice"}</button></>}
    <p><Link href={"/practice/" + profileId}>Back to My Library</Link></p></section>;

  if (!draft) return <section><h1>Browser Practice</h1>{error ? <p role="alert">{error}</p> : <p>Loading saved practice...</p>}
    <button onClick={() => setLoadVersion(v => v + 1)}>Retry loading practice</button></section>;
  const index = draft.progress.current_index;
  const answer = draft.progress.responses[index];
  const question = draft.questions[index];
  const counts = progressCounts(draft.progress);
  const locked = busy || retryAvailable;
  const confidence = draft.progress.phase === "confidence";
  return <section className="practice-runner">
    <p>{draft.subject} / {draft.chapter} / Version {draft.version}</p>
    <h1>{draft.title}</h1>
    <p>Question {index + 1} of {draft.questions.length} / {counts.answered} answered</p>
    <progress value={counts.answered} max={draft.questions.length} aria-label="Answered progress" />
    <p role="status">{busy ? "Saving..." : retryAvailable ? "Changes not confirmed" : "Progress saved"} / Practice time: {displayDuration(draft.progress.responses.reduce((n, a) => n + a.response_time_ms, 0))}</p>
    {error && <p role="alert">{error}</p>}
    {retryAvailable && <><button disabled={busy} onClick={() => { if (pending.current) void execute(pending.current); }}>Retry {pendingKind === "submit" ? "submission" : "save"}</button>
      <button disabled={busy} onClick={() => { if (window.confirm("Reload the last confirmed server progress? Unconfirmed changes will be discarded.")) setLoadVersion(v => v + 1); }}>Reload confirmed progress</button></>}
    {draft.progress.phase === "submit_confirm" ? <>
      <h2>Submit confirmation</h2><p>Answered: {counts.answered}</p><p>Unanswered: {counts.unanswered}</p><p>Marked for Review: {counts.marked}</p>
      <button disabled={locked} onClick={() => change(p => { p.phase = "question"; })}>Continue Practice</button>
      <button disabled={locked} onClick={() => void execute({ kind: "submit", body: { revision: draft.revision } })}>Submit Assessment</button>
    </> : <>
      <h2 className="practice-question">{question.question_text}</h2>
      {question.has_media && <p>Media is not available in this browser view.</p>}
      <fieldset disabled={locked || confidence}><legend>Choose one answer</legend>
        {question.options.map(option => <button key={option.key} aria-pressed={answer.selected_key === option.key}
          onClick={() => change(p => { p.responses[index].selected_key = option.key; p.responses[index].confidence = "unrated"; p.phase = "confidence"; })}>
          {option.key}. {option.text}</button>)}
      </fieldset>
      {confidence && <fieldset disabled={locked}><legend>How confident are you?</legend>
        {[["sure", "Sure"], ["not_sure", "Not Sure"], ["guessing", "Guessing"], ["unrated", "Continue unrated"]].map(([value, label]) =>
          <button key={value} onClick={() => change(p => { p.responses[index].confidence = value; p.phase = "question"; })}>{label}</button>)}
      </fieldset>}
      {!confidence && <p>Confidence: {answer.confidence?.replace("_", " ") || "No answer"}</p>}
      <button disabled={locked} aria-pressed={answer.marked_review} onClick={() => change(p => { p.responses[index].marked_review = !p.responses[index].marked_review; })}>
        {answer.marked_review ? "Unmark review" : "Mark for review"}</button>
      <button disabled={locked || confidence || !answer.selected_key} onClick={() => change(p => { p.responses[index].selected_key = null; p.responses[index].confidence = null; })}>Clear answer</button>
      <div className="practice-actions">
        <button disabled={locked || confidence || index === 0} onClick={() => change(p => { p.current_index--; })}>Previous</button>
        <button disabled={locked || confidence || index === draft.questions.length - 1} onClick={() => change(p => { p.current_index++; })}>Next</button>
        <button disabled={locked || confidence} onClick={() => change(p => { p.phase = "submit_confirm"; })}>Review and submit</button>
      </div>
      <nav className="question-navigator" aria-label="Question navigator">{draft.questions.map((q, i) =>
        <button key={q.id} disabled={locked || confidence} aria-current={i === index ? "step" : undefined}
          aria-label={"Question " + (i + 1)} onClick={() => change(p => { p.current_index = i; })}>
          {i + 1}{draft.progress.responses[i].marked_review ? " *" : ""}{draft.progress.responses[i].selected_key ? " answered" : ""}</button>)}</nav>
    </>}
    <p><button disabled={locked} onClick={async () => {
      if (!draftRef.current) return;
      await persist(structuredClone(draftRef.current.progress));
      if (!pending.current) router.push("/practice/" + draft.study_profile_id);
    }}>Save and return to My Library</button></p>
  </section>;
}
