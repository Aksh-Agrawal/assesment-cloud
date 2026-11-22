"use client";

import Link from "next/link";
import { ApiError } from "@/lib/api";
import RichText from "@/components/jee-rich-text";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { studentApi, type Pack, type StudyProfile } from "@/lib/student-api";

export type JeeMainChapter = {
  id: string;
  subject: string;
  title: string;
  count: number | null;
  years: number[];
  available?: boolean;
  branch?: string | null;
  library_packs?: Pack[];
};
export type JeeMainCatalog = { chapters: JeeMainChapter[]; total: number | null; min_year?: number; available_total?: number | null; available_chapters?: number };
type QuestionPage = {
  total: number;
  question: {
    difficulty?: number; subtopic?: string; annotation_status?: string;
    id: string; paper: string; kind: "choice" | "numeric"; prompt: string;
    options: { key: string; text: string }[];
  };
};
type Check = { correct: boolean; answer: string; solution: string; attempt_id: string; study_profile_id: string };

export default function JeeMain({ initialChapterId, initialProfileId, onProfileChange, libraryHref = "/library" }: {
  initialProfileId?: string;
  onProfileChange?: (id: string) => void;
  initialChapterId?: string;
  libraryHref?: string;
}) {
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [profileId, setProfileId] = useState(initialProfileId || "");
  const [profileError, setProfileError] = useState("");
  const [profileRetry, setProfileRetry] = useState(0);
  const [confidence, setConfidence] = useState("");
  const [answerLocked, setAnswerLocked] = useState(false);
  const startedAt = useRef(0);
  const pendingAnswer = useRef<Record<string, unknown> | null>(null);
  const [catalog, setCatalog] = useState<JeeMainCatalog | null>(null);
  const [location, setLocation] = useState({ chapterId: "", year: "", index: 0 });
  const [page, setPage] = useState<QuestionPage | null>(null);
  const [loadError, setLoadError] = useState("");
  const [retry, setRetry] = useState(0);
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<Check | null>(null);
  const [checkError, setCheckError] = useState("");
  const [checking, setChecking] = useState(false);
  const [savingPacks, setSavingPacks] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");
  const { chapterId, year, index } = location;
  const chapter = catalog?.chapters.find(item => item.id === chapterId);
  const subjects = [...new Set(catalog?.chapters.map(item => item.subject))];
  const path = "jee-main/chapters/" + chapterId;

  useEffect(() => {
    let active = true;
    studentApi<StudyProfile[]>("profiles").then(rows => {
      if (!active) return;
      const choices = rows.filter(item => item.status === "active");
      setProfiles(choices);
      setProfileError("");
      const preferred = initialProfileId || localStorage.getItem("study-profile");
      setProfileId(choices.find(item => item.id === preferred)?.id || choices[0]?.id || "");
    }).catch(error => { if (active) setProfileError(error.message); });
    return () => { active = false; };
  }, [initialProfileId, profileRetry]);

  useEffect(() => {
    let active = true;
    studentApi<JeeMainCatalog>("jee-main").then(data => {
      if (active) {
        setCatalog(data);
        const first = data.chapters.find((chapter) => chapter.id === initialChapterId && chapter.available) ?? data.chapters.find(chapter => chapter.available);
        setLocation(previous => previous.chapterId || !first
          ? previous : { chapterId: first.id, year: "", index: 0 });
      }
    }).catch(error => { if (active) setLoadError(error.message); });
    return () => { active = false; };
  }, [initialChapterId, retry]);

  useEffect(() => {
    if (!chapterId) return;
    let active = true;
    const query = new URLSearchParams({ index: String(index) });
    if (year) query.set("year", year);
    studentApi<QuestionPage>(path + "/question?" + query).then(data => {
      if (active) { setPage(data); startedAt.current = performance.now(); }
    }).catch(error => { if (active) setLoadError(error.message); });
    return () => { active = false; };
  }, [chapterId, index, path, retry, year]);

  function move(next: typeof location) {
    setPage(null);
    setAnswer("");
    setResult(null);
    setConfidence("");
    pendingAnswer.current = null;
    setAnswerLocked(false);
    setCheckError("");
    setLoadError("");
    setSaveMessage("");
    setLocation(next);
  }

  async function saveChapterPacks() {
    if (!chapter?.library_packs?.length || savingPacks) return;
    setSavingPacks(true);
    setSaveMessage("");
    let completed = 0;
    try {
      for (const pack of chapter.library_packs) {
        await studentApi("collection/" + encodeURIComponent(pack.set_id), "PUT");
        completed += 1;
      }
      setSaveMessage(completed + " JEE pack(s) saved to My Library. Open Library to add them to Practice and send to Pi.");
    } catch (error) {
      setSaveMessage(completed + " pack(s) saved. " +
        (error instanceof Error ? error.message : "Try saving the remaining packs again."));
    } finally {
      setSavingPacks(false);
    }
  }

  async function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!page || checking || !answer.trim() || !profileId || !confidence) return;
    if (page.question.kind === "numeric" && !/^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$/.test(answer.trim())) {
      setCheckError("Enter a number, such as 12 or 0.5."); return;
    }
    setChecking(true);
    setAnswerLocked(true);
    setCheckError("");
    try {
      pendingAnswer.current ??= {
        question_id: page.question.id, answer: answer.trim(), profile_id: profileId,
        confidence, attempt_id: crypto.randomUUID(),
        response_time_ms: Math.min(604800000, Math.max(0, Math.round(performance.now() - startedAt.current))),
      };
      setResult(await studentApi<Check>(path + "/check", "POST", pendingAnswer.current));
    } catch (error) {
      if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
        pendingAnswer.current = null; setAnswerLocked(false);
      }
      setCheckError(error instanceof Error ? error.message : "Unable to check this answer.");
    } finally {
      setChecking(false);
    }
  }

  return (
    <section className="jee-main-page" aria-labelledby="jee-main-title">
      <Link href={libraryHref}>Back to Library</Link>
      <h1 id="jee-main-title">JEE Main</h1>
      <p>Now available: JEE Main organic and inorganic chemistry. Other subjects and physical chemistry are coming later.</p>
      <label>Study profile<select aria-label="Study profile" value={profileId}
        disabled={checking || Boolean(result) || answerLocked} onChange={event => {
          setProfileId(event.target.value); localStorage.setItem("study-profile", event.target.value);
          onProfileChange?.(event.target.value);
        }}>
        <option value="">Choose a study profile</option>
        {profiles.map(profile => <option key={profile.id} value={profile.id}>{profile.name}</option>)}
      </select></label>
      {profileError && <div><p role="alert">{profileError}</p><button type="button" className="button secondary" onClick={() => setProfileRetry(value => value + 1)}>Retry study profiles</button></div>}
      {!profileId && <p>Choose or <Link href="/profiles">create a study profile</Link> to save your answers and learning progress.</p>}
      {catalog && <p>{catalog.available_total == null
        ? `Question total unavailable across ${catalog.available_chapters ?? 0} available chapters`
        : `${catalog.available_total.toLocaleString()} questions across ${catalog.available_chapters ?? 0} available chapters`}</p>}
      {loadError && <div>
        <p role="alert">{loadError}</p>
        <button className="button" type="button" onClick={() => { setLoadError(""); setRetry(retry + 1); }}>Try again</button>
      </div>}
      {!catalog && !loadError && <p role="status">Loading the JEE Main question bank…</p>}
      {catalog?.chapters.length === 0 && <p>The JEE Main question bank is empty.</p>}
      {chapter && Boolean(chapter.library_packs?.length) && <div className="jee-library-actions">
        <p>{chapter.library_packs?.length} downloadable pack(s) for this chapter</p>
        <button type="button" className="button secondary" disabled={savingPacks}
          onClick={() => void saveChapterPacks()}>
          {savingPacks ? "Saving…" : "Save chapter packs to My Library"}
        </button>
        {saveMessage && <p role="status">{saveMessage}</p>}
      </div>}
      {chapter && <div className="jee-filters">
        <label>Subject<select value={chapter.subject} disabled={checking} onChange={event => {
          const next = catalog?.chapters.find(item => item.subject === event.target.value && item.available);
          if (next) move({ chapterId: next.id, year: "", index: 0 });
        }}>
          {subjects.map(subject => <option key={subject} disabled={!catalog?.chapters.some(item => item.subject === subject && item.available)}>{subject}{catalog?.chapters.some(item => item.subject === subject && item.available) ? "" : " · Coming later"}</option>)}
        </select></label>
        <label>Chapter<select value={chapterId} disabled={checking} onChange={event =>
          move({ chapterId: event.target.value, year: "", index: 0 })}>
          {catalog?.chapters.filter(item => item.subject === chapter.subject).map(item =>
            <option key={item.id} value={item.id} disabled={!item.available}>{item.title}{item.available ? "" : " · Coming later"}</option>)}
        </select></label>
        <label>Year<select value={year} disabled={checking} onChange={event =>
          move({ chapterId, year: event.target.value, index: 0 })}>
          <option value="">All years</option>
          {chapter.years.map(value => <option key={value}>{value}</option>)}
        </select></label>
      </div>}
      {catalog && !chapter && !loadError && <p>No chemistry chapters are available yet.</p>}
      {chapter && !page && !loadError && <p role="status">Loading question…</p>}
      {page && <article className="jee-question">
        <h2>Question {index + 1} of {page.total}</h2>
        <p>{page.question.paper}</p>
        {page.question.difficulty && <p>Difficulty: {({1: "Easy", 3: "Standard", 5: "Hard"} as Record<number, string>)[page.question.difficulty] ?? page.question.difficulty}</p>}
        {page.question.subtopic && <p>{page.question.subtopic}{page.question.annotation_status === "provisional" ? " · Suggested topic" : ""}</p>}
        <RichText text={page.question.prompt} />
        <form onSubmit={event => void check(event)}>
          <fieldset disabled={checking || Boolean(result) || answerLocked}>
            <legend>{page.question.kind === "numeric" ? "Enter your answer" : "Choose one answer"}</legend>
            {page.question.kind === "numeric" ? (
              <input aria-label="Numerical answer" inputMode="decimal" autoComplete="off"
                value={answer} onChange={event => setAnswer(event.target.value)} />
            ) : page.question.options.map(option => (
              <div className="jee-choice" key={option.key}>
                <input id={"jee-option-" + option.key} type="radio" name="jee-answer" value={option.key}
                  checked={answer === option.key} onChange={() => setAnswer(option.key)}
                  aria-labelledby={"jee-option-label-" + option.key + " jee-option-text-" + option.key} />
                <label id={"jee-option-label-" + option.key} htmlFor={"jee-option-" + option.key}>
                  {option.key}.
                </label>
                <div id={"jee-option-text-" + option.key}><RichText text={option.text} /></div>
              </div>
            ))}
          </fieldset>
          {!result && <label>How confident are you?<select aria-label="Answer confidence" value={confidence}
            disabled={checking || answerLocked} onChange={event => setConfidence(event.target.value)}>
            <option value="">Choose confidence</option><option value="sure">Sure</option>
            <option value="not_sure">Not sure</option><option value="guessing">Guessing</option>
          </select></label>}
          {!result && <button type="submit" className="button primary" disabled={checking || !answer.trim() || !profileId || !confidence}>
            {checking ? "Checking…" : "Check answer"}
          </button>}
          {checkError && <p role="alert">{checkError}</p>}
        </form>
        {result && <div role="status">
          <p><strong>{result.correct ? "Correct" : "Incorrect"}</strong> · Answer: {result.answer}</p>
          {result.solution && <RichText text={result.solution} />}
          <p>Saved to {profiles.find(profile => profile.id === result.study_profile_id)?.name || "your study profile"}. <Link href={"/history/" + result.attempt_id}>View in History</Link></p>
        </div>}
        <div className="paging-actions" role="group" aria-label="Question navigation">
          <button type="button" className="button secondary" data-paging-icon="previous" aria-label="Previous question"
            disabled={checking || index === 0} onClick={() => move({ chapterId, year, index: index - 1 })}>
            <span className="paging-label">Previous question</span>
          </button>
          <button type="button" className={result ? "button primary" : "button secondary"} data-paging-icon="next"
            aria-label="Next question" disabled={checking || index + 1 >= page.total}
            onClick={() => move({ chapterId, year, index: index + 1 })}>
            <span className="paging-label">Next question</span>
          </button>
        </div>
      </article>}
    </section>
  );
}
