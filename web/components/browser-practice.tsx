"use client";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import RichText from "@/components/jee-rich-text";
import PracticeSetup from "@/components/practice-setup";
import { ApiError } from "@/lib/api";
import { studentApi } from "@/lib/student-api";
import { practiceClock, progressCounts, displayDuration, type Practice, type Progress } from "@/lib/practice";

type SaveBody = { revision: number; mutation_id: string; progress: Progress };
type Pending = { kind: "save"; body: SaveBody } | { kind: "submit"; body: { revision: number } };
export default function BrowserPractice({ route }: { route: string[] }) {
  return route[0] === "setup"
    ? <PracticeSetup key={JSON.stringify(route)} profileId={route[1]} setId={route[2]} assignmentId={route[3]} />
    : <PracticeRunner key={route[0]} attemptId={route[0]} />;
}

function PracticeRunner({ attemptId }: { attemptId: string }) {
  const router = useRouter();
  const [draft, setDraft] = useState<Practice | null>(null);
  const [numberAnswer, setNumberAnswer] = useState<{ questionId: string; value: string }>();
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
        const value = await studentApi<Practice>("practice/" + attemptId);
        if (!active) return;
        if (value.status === "completed") { router.replace("/history/" + value.attempt_id); return; }
        setDraft(value); draftRef.current = value; clock.current = practiceClock();
        pending.current = null; setRetryAvailable(false);
      } catch (e) {
        if (active) setError(e instanceof ApiError && e.status < 500 ? e.message :
          "Connection interrupted. Your last confirmed progress is saved. Retry when connected.");
      }
    }
    void load();
    return () => { active = false; };
  }, [attemptId, loadVersion, router]);
  useEffect(() => {
    const timer = setInterval(() => saveClock.current(), 15000);
    return () => clearInterval(timer);
  }, []);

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

  if (!draft) return <section><h1>Browser Practice</h1>{error ? <p role="alert">{error}</p> : <p>Loading saved practice...</p>}
    <button onClick={() => setLoadVersion(v => v + 1)}>Retry loading practice</button></section>;
  const index = draft.progress.current_index;
  const answer = draft.progress.responses[index];
  const question = draft.questions[index];
  const counts = progressCounts(draft.progress);
  const locked = busy || retryAvailable;
  const confidence = draft.progress.phase === "confidence";
  return <section className="practice-runner">
    <p>{draft.subject} · {draft.chapter}</p>
    <h1>{draft.title}</h1>
    <p>Question {index + 1} of {draft.questions.length} / {counts.answered} answered</p>
    <progress value={counts.answered} max={draft.questions.length} aria-label="Answered progress" />
    <p role="status">{busy ? "Saving..." : retryAvailable ? "Changes not confirmed" : "Progress saved"} / Practice time: {displayDuration(draft.progress.responses.reduce((n, a) => n + a.response_time_ms, 0))}</p>
    {error && <p role="alert">{error}</p>}
    {retryAvailable && <><button disabled={busy} onClick={() => { if (pending.current) void execute(pending.current); }}>Retry {pendingKind === "submit" ? "submission" : "save"}</button>
      <button disabled={busy} onClick={() => { if (window.confirm("Reload the last confirmed server progress? Unconfirmed changes will be discarded.")) setLoadVersion(v => v + 1); }}>Reload confirmed progress</button></>}
    {draft.progress.phase === "submit_confirm" ? <>
      <h2>Submit confirmation</h2><p>Answered: {counts.answered}</p><p>Unanswered: {counts.unanswered}</p><p>Marked for Review: {counts.marked}</p>
      <button className="button secondary" disabled={locked} onClick={() => change(p => { p.phase = "question"; })}>Continue Practice</button>
      <button disabled={locked} onClick={() => void execute({ kind: "submit", body: { revision: draft.revision } })}>Submit Assessment</button>
    </> : <>
      {draft.rich_text ? <><h2>Question {index + 1}</h2><RichText text={question.question_text} /></> : <h2 className="practice-question">{question.question_text}</h2>}
      {question.figure_url ? (
        <Image src={question.figure_url} alt="Figures and notation for this question" width={720}
          height={480} unoptimized className="question-figure" />
      ) : question.has_media && <p>Media is not available in this browser view.</p>}
      {question.options.length === 0 ? <fieldset disabled={locked || confidence}>
        <legend>Enter your answer</legend>
        <input aria-label="Numerical answer" inputMode="decimal" maxLength={64}
          value={numberAnswer?.questionId === question.id ? numberAnswer.value : answer.selected_key ?? ""}
          onChange={event => setNumberAnswer({ questionId: question.id, value: event.target.value })} />
        <button type="button" disabled={!/^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$/.test(
          (numberAnswer?.questionId === question.id ? numberAnswer.value : answer.selected_key ?? "").trim()
        )} onClick={() => {
          const value = (numberAnswer?.questionId === question.id ? numberAnswer.value : answer.selected_key ?? "").trim();
          setNumberAnswer(undefined);
          change(p => { p.responses[index].selected_key = value; p.responses[index].confidence = "unrated"; p.phase = "confidence"; });
        }}>Save answer</button>
      </fieldset> : <fieldset disabled={locked || confidence}><legend>Choose one answer</legend>
        {question.options.map(option => <button key={option.key} className="button secondary" aria-pressed={answer.selected_key === option.key}
          onClick={() => change(p => { p.responses[index].selected_key = option.key; p.responses[index].confidence = "unrated"; p.phase = "confidence"; })}>
          {option.key}. {draft.rich_text ? <RichText text={option.text} /> : option.text}</button>)}
      </fieldset>}
      {confidence && <fieldset disabled={locked}><legend>How confident are you?</legend>
        {[["sure", "Sure"], ["not_sure", "Not Sure"], ["guessing", "Guessing"], ["unrated", "Continue unrated"]].map(([value, label]) =>
          <button key={value} className="button secondary" onClick={() => change(p => { p.responses[index].confidence = value; p.phase = "question"; })}>{label}</button>)}
      </fieldset>}
      {!confidence && <p>Confidence: {answer.confidence?.replace("_", " ") || "No answer"}</p>}
      <div className="practice-answer-actions">
        <button className="button secondary" disabled={locked} aria-pressed={answer.marked_review} onClick={() => change(p => { p.responses[index].marked_review = !p.responses[index].marked_review; })}>
          {answer.marked_review ? "Unmark review" : "Mark for review"}</button>
        <button className="button secondary" disabled={locked || confidence || !answer.selected_key} onClick={() => change(p => { p.responses[index].selected_key = null; p.responses[index].confidence = null; })}>Clear answer</button>
      </div>
      <div className="paging-actions" role="group" aria-label="Practice controls">
        <button type="button" className="button secondary" data-paging-icon="previous" aria-label="Previous"
          disabled={locked || confidence || index === 0} onClick={() => change(p => { p.current_index--; })}>
          <span className="paging-label">Previous</span>
        </button>
        <button type="button" className="button primary" data-paging-icon="next" aria-label="Next"
          disabled={locked || confidence || index === draft.questions.length - 1} onClick={() => change(p => { p.current_index++; })}>
          <span className="paging-label">Next</span>
        </button>
        <button type="button" className="button secondary" data-paging-icon="review" aria-label="Review and submit"
          disabled={locked || confidence} onClick={() => change(p => { p.phase = "submit_confirm"; })}>
          <span className="paging-label">Review and submit</span>
        </button>
      </div>
      <nav className="question-navigator" aria-label="Question navigator">{draft.questions.map((q, i) =>
        <button key={q.id} className="button secondary" disabled={locked || confidence} aria-current={i === index ? "step" : undefined}
          aria-label={"Question " + (i + 1)} onClick={() => change(p => { p.current_index = i; })}>
          {i + 1}{draft.progress.responses[i].marked_review ? " *" : ""}{draft.progress.responses[i].selected_key ? " answered" : ""}</button>)}</nav>
    </>}
    <p><button className="button secondary" disabled={locked} onClick={async () => {
      if (!draftRef.current) return;
      await persist(structuredClone(draftRef.current.progress));
      if (!pending.current) router.push("/practice/" + draft.study_profile_id);
    }}>Save and return to Practice</button></p>
  </section>;
}
