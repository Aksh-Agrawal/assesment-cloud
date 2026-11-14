"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "@/lib/api";
import type { Practice } from "@/lib/practice";
import { studentApi } from "@/lib/student-api";
import styles from "./practice-setup.module.css";

const difficulties = [
  { value: "", label: "Any difficulty" },
  { value: "foundation", label: "Foundation" },
  { value: "standard", label: "Standard" },
  { value: "challenge", label: "Challenge" },
] as const;
const questionTypes = [
  { value: "multiple_choice", label: "Multiple choice" },
  { value: "numerical", label: "Numerical answer" },
] as const;

type Difficulty = Exclude<(typeof difficulties)[number]["value"], "">;
type QuestionType = (typeof questionTypes)[number]["value"];
type Setup = {
  title: string;
  subject: string;
  chapter: string;
  profile_name: string;
  version: number;
  question_count: number;
  instructions: string | null;
  facets: { topic: string; difficulty: Difficulty; question_type: QuestionType; count: number }[];
};
type Props = { profileId: string; setId: string; assignmentId?: string };

const questionLabel = (count: number) => `${count} ${count === 1 ? "question" : "questions"}`;

export default function PracticeSetup({ profileId, setId, assignmentId }: Props) {
  const router = useRouter();
  const [pack, setPack] = useState<Setup | null>(null);
  const [loadError, setLoadError] = useState("");
  const [startError, setStartError] = useState<{ message: string; reload: boolean }>();
  const [loadVersion, setLoadVersion] = useState(0);
  const [countChoice, setCountChoice] = useState("");
  const [customCount, setCustomCount] = useState("");
  const [difficulty, setDifficulty] = useState<Difficulty | "">("");
  const [topic, setTopic] = useState("");
  const [questionType, setQuestionType] = useState<QuestionType | "">("");
  const [shuffle, setShuffle] = useState(false);
  const [busy, setBusy] = useState(false);
  const starting = useRef(false);
  const backHref = (assignmentId ? "/institutes/" : "/practice/") + profileId;

  useEffect(() => {
    let active = true;
    const query = new URLSearchParams({ set_id: setId || "" });
    if (assignmentId) query.set("institute_assignment_id", assignmentId);
    studentApi<Setup>(`profiles/${profileId}/practice/setup?${query}`)
      .then(result => { if (active) setPack(result); })
      .catch(error => {
        if (active) setLoadError(error instanceof ApiError && error.status < 500
          ? error.message : "We couldn’t load this question set. Check your connection and try again.");
      });
    return () => { active = false; };
  }, [profileId, setId, assignmentId, loadVersion]);

  function reload() {
    setPack(null);
    setLoadError("");
    setStartError(undefined);
    setCountChoice("");
    setCustomCount("");
    setDifficulty("");
    setTopic("");
    setQuestionType("");
    setShuffle(false);
    setLoadVersion(version => version + 1);
  }

  const facets = pack?.facets ?? [];
  const matching = facets.filter(row => (!topic || row.topic === topic) && (!questionType || row.question_type === questionType));
  const available = matching.reduce((sum, row) => sum + (!difficulty || row.difficulty === difficulty ? row.count : 0), 0);
  const total = pack?.question_count ?? 0;
  const limit = Math.min(available, 10_000);
  const presets = [5, 10, 20].filter(count => count < total);
  const choice = countChoice || (presets.includes(10) ? "10" : "all");
  const requested = assignmentId ? total : choice === "all" ? available : Number(choice === "custom" ? customCount : choice);
  const validCount = Number.isInteger(requested) && requested >= 1 && requested <= limit;
  const topics = [...new Set(facets.map(row => row.topic))].sort((a, b) => a.localeCompare(b));
  const formats = questionTypes.filter(type => facets.some(row => row.question_type === type.value));

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!pack || starting.current || (!assignmentId && !validCount)) return;
    starting.current = true;
    setBusy(true);
    setStartError(undefined);
    const configuration = assignmentId ? undefined : {
      pack_version: pack.version,
      question_count: choice === "all" ? null : requested,
      difficulty: difficulty || null,
      topic: topic || null,
      question_type: questionType || null,
      shuffle,
    };
    const key = "practice-start:" + JSON.stringify([profileId, setId, assignmentId, configuration]);
    try {
      let id = sessionStorage.getItem(key);
      if (!id) {
        id = crypto.randomUUID();
        sessionStorage.setItem(key, id);
      }
      const value = await studentApi<Practice>(`profiles/${profileId}/practice/start`, "POST", {
        attempt_id: id, set_id: setId, institute_assignment_id: assignmentId, configuration,
      });
      sessionStorage.removeItem(key);
      router.push("/web-practice/" + value.attempt_id);
    } catch (error) {
      setStartError({
        message: error instanceof ApiError && error.status < 500 ? error.message
          : "We couldn’t confirm that practice started. Check your connection and try again.",
        reload: error instanceof ApiError && error.status === 409,
      });
      starting.current = false;
      setBusy(false);
    }
  }

  return <section className={styles.page} aria-labelledby="practice-setup-heading">
    <Link className={styles.back} href={backHref}>
      <span aria-hidden="true">←</span> {assignmentId ? "Back to institute" : "Back to practice"}
    </Link>
    <header className={styles.header}>
      <p className={styles.eyebrow}>{assignmentId ? "Institute assignment" : "Browser practice"}</p>
      <h1 id="practice-setup-heading">{assignmentId ? "Assignment setup" : "Set up your practice"}</h1>
      <p>{assignmentId ? "Review the assignment before you start." : "Choose how many questions to try, then pick what to focus on."}</p>
    </header>

    {!pack ? loadError ? <div className={styles.card}>
      <p role="alert">{loadError}</p>
      <button className="button primary" type="button" onClick={reload}>Retry loading</button>
    </div> : <div className={styles.layout} role="status">
      <span className="visually-hidden">Loading practice setup…</span>
      <div className={`${styles.card} ${styles.skeleton}`} aria-hidden="true" />
      <div className={`${styles.summary} ${styles.skeleton}`} aria-hidden="true" />
    </div> : <form className={styles.layout} onSubmit={start} onChange={() => setStartError(undefined)}>
      <div className={styles.settings}>
        <div className={styles.card}>
          <p className={styles.eyebrow}>Question set</p>
          <h2>{pack.title}</h2>
          <p className={styles.metadata}>{pack.subject} <span aria-hidden="true">·</span> {pack.chapter}</p>
          {pack.instructions && <p className={styles.instructions}>{pack.instructions}</p>}
          {assignmentId && <p>This assignment uses the full question set in the assigned order.</p>}
          {!assignmentId && <>
            <fieldset className={styles.step} disabled={busy} aria-describedby="count-help">
              <legend><span aria-hidden="true">1</span> Number of questions</legend>
              <p id="count-help">This set has {questionLabel(total)}.</p>
              <div className={styles.choices}>
                {[...presets.map(count => [String(count), String(count)]), ["all", "All"], ["custom", "Custom"]]
                  .map(([value, label]) => <label key={value} className={styles.choice}>
                    <input type="radio" name="question-count" value={value} checked={choice === value}
                      onChange={() => setCountChoice(value)} />
                    <span>{label}</span>
                  </label>)}
              </div>
              {choice === "custom" && <label className={styles.custom}>
                Custom question count
                <input type="number" min={1} max={Math.max(1, limit)} step={1} inputMode="numeric" required
                  value={customCount} onChange={event => setCustomCount(event.target.value)}
                  aria-describedby="practice-availability" />
              </label>}
            </fieldset>

            <fieldset className={styles.step} disabled={busy}>
              <legend><span aria-hidden="true">2</span> Difficulty</legend>
              <p>Pick a level or practice across all available levels.</p>
              <div className={`${styles.choices} ${styles.levels}`}>
                {difficulties.map(({ value, label }) => {
                  const count = matching.reduce((sum, row) => sum + (!value || row.difficulty === value ? row.count : 0), 0);
                  return <label key={value} className={styles.choice}>
                    <input type="radio" name="difficulty" value={value} checked={difficulty === value}
                      disabled={count === 0 && value !== "" && difficulty !== value} onChange={() => setDifficulty(value)} />
                    <span>{label}<small>{questionLabel(count)}</small></span>
                  </label>;
                })}
              </div>
            </fieldset>
          </>}
        </div>

        {!assignmentId && <details className={styles.card}>
          <summary>More options</summary>
          <fieldset className={styles.options} disabled={busy}>
            {topics.length > 1 && <label>
              Topic
              <select value={topic} onChange={event => setTopic(event.target.value)}>
                <option value="">All topics</option>
                {topics.map(value => <option key={value}>{value}</option>)}
              </select>
            </label>}
            {formats.length > 1 && <label>
              Question type
              <select value={questionType} onChange={event => setQuestionType(event.target.value as QuestionType | "")}>
                <option value="">All types</option>
                {formats.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>}
            <label>
              Question order
              <select value={shuffle ? "shuffle" : "original"} onChange={event => setShuffle(event.target.value === "shuffle")}>
                <option value="original">Original order</option>
                <option value="shuffle">Shuffle questions</option>
              </select>
            </label>
          </fieldset>
        </details>}
      </div>

      <div className={styles.summary}>
        <h2>Your session</h2>
        <p className={styles.profile}>{pack.profile_name}</p>
        <p className={styles.sessionCount}>{assignmentId || requested > 0 ? questionLabel(requested) : "Choose a question count"}</p>
        {!assignmentId && <p>{[
          difficulties.find(level => level.value === difficulty)?.label,
          topic,
          questionTypes.find(type => type.value === questionType)?.label,
          shuffle ? "Shuffled" : "",
        ].filter(Boolean).join(" · ")}</p>}
        {!assignmentId && <p id="practice-availability" role="status" className={styles.availability}>
          {available === 0 ? "No questions match. Try a different difficulty, topic, or question type."
            : requested > limit ? `Choose ${limit} questions or fewer for these settings.`
            : `${questionLabel(available)} available with these settings.`}
        </p>}
        {!assignmentId && requested > limit && limit > 0 && <button className="button secondary" type="button" disabled={busy}
          onClick={() => { setCountChoice("custom"); setCustomCount(String(limit)); setStartError(undefined); }}>
          Use {questionLabel(limit)}
        </button>}
        {startError && <p role="alert">{startError.message}</p>}
        {startError?.reload
          ? <button className="button primary" type="button" onClick={reload}>Reload setup</button>
          : <button className="button primary" type="submit" disabled={busy || (!assignmentId && !validCount)}>
            {busy ? "Starting…" : assignmentId ? "Start assignment" : "Start practice"}
          </button>}
        <p className={styles.note}>Your progress saves online so you can return later.</p>
      </div>
    </form>}
  </section>;
}
