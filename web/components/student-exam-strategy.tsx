"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { displayDuration } from "@/lib/practice";
import { studentApi } from "@/lib/student-api";
import styles from "./student-analytics.module.css";

type Marks = { correct: number; wrong: number; skip: number };
type BreakEven = { threshold: number | null; rule: string };
type Strategy = {
  available_attempts: { attempt_id: string; title: string; completed_at: string; marking: Marks }[];
  selected_attempt_id: string;
  marking: Marks;
  break_even: BreakEven;
  type_rules: Record<string, { marking: Marks; break_even: BreakEven }>;
  exception_count: number;
  recorded_questions: number;
  modelled_questions: number;
  excluded: Record<string, number>;
  minimum_sample: number;
  calibration: Record<string, { probability: number | null; observations: number; correct: number }>;
  comparisons: { strategy: string; attempted: number; skipped: number; expected_marks: number | null;
    known_time_ms: number; missing_time: number }[];
  difficulty_timing: { difficulty: number; observations: number; average_ms: number }[];
  questions: { id: string; type: string | null }[];
  assumptions?: string[];
  evidence_coverage?: number | null;
};

const names: Record<string, string> = {
  sure: "Sure", not_sure: "Not sure", guessing: "Guessing",
  multiple_choice: "Multiple choice", numerical: "Numerical",
  attempt_all: "Attempt all", above_break_even: "Attempt above break-even",
  skip_uncertain: "Skip uncertain questions", revisit: "Revisit flagged or harder questions",
  stronger_subjects: "Prioritize stronger subjects",
};
function asPercent(value: number) {
  return new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 }).format(value);
}
function breakEvenLabel(rule: BreakEven) {
  if (rule.threshold !== null) return (rule.rule === "below_threshold" ? "Attempt below " : "Attempt above ") + asPercent(rule.threshold) + " break-even probability";
  if (rule.rule === "always_attempt") return "Attempting has higher expected marks";
  if (rule.rule === "always_skip") return "Skipping has higher expected marks";
  return "Equal expected marks";
}
function MarksFields({ name, marks }: { name: string; marks: Marks }) {
  return <div className={styles.formFields}>
    {(["correct", "wrong", "skip"] as const).map(key => <label key={key}>
      {key === "correct" ? "Correct marks" : key === "wrong" ? "Wrong marks" : "Skip marks"}
      <input name={name + key} type="number" required min={-1000}
        max={1000} step="any" defaultValue={marks[key]} />
    </label>)}
  </div>;
}
function marksFrom(form: FormData, prefix: string): Marks {
  return { correct: Number(form.get(prefix + "correct")), wrong: Number(form.get(prefix + "wrong")),
    skip: Number(form.get(prefix + "skip")) };
}

export default function StudentExamStrategy({ profileId, windowSize }: { profileId: string; windowSize: number }) {
  const [attempt, setAttempt] = useState("");
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<Strategy>();
  const [initial, setInitial] = useState<{ attempt: string; revision: number }>();
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const endpoint = `profiles/${profileId}/analytics/exam-strategy`;
  useEffect(() => {
    let active = true;
    studentApi<Strategy>(endpoint, "POST", { window: windowSize, ...(attempt ? { attempt_id: attempt } : {}) })
      .then(data => {
        if (active) { setResult(data); setError(""); setInitial({ attempt, revision }); }
      }).catch(problem => {
        if (active) {
          setResult(undefined);
          setError(problem instanceof Error ? problem.message : "The simulator is unavailable.");
          setInitial({ attempt, revision });
        }
      });
    return () => { active = false; };
  }, [attempt, endpoint, revision, windowSize]);

  async function calculate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!result) return;
    const form = new FormData(event.currentTarget);
    const questionType = String(form.get("type") ?? "");
    const exception = String(form.get("exception") ?? "");
    const budget = Number(form.get("minutes"));
    setRunning(true);
    setError("");
    try {
      setResult(await studentApi<Strategy>(endpoint, "POST", {
        window: windowSize, attempt_id: result.selected_attempt_id, marking: marksFrom(form, "base_"),
        ...(questionType && { question_types: { [questionType]: marksFrom(form, "type_") } }),
        ...(exception && { exceptions: { [exception]: marksFrom(form, "exception_") } }),
        ...(budget > 0 && { revisit_budget_minutes: budget }),
      }));
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Unable to recalculate the comparison.");
    } finally {
      setRunning(false);
    }
  }

  if (initial?.attempt !== attempt || initial.revision !== revision)
    return <div role="status" className={styles.loading}><span className="visually-hidden">Loading exam strategy.</span><div /><div /></div>;
  if (!result) return <div className={styles.panel}><p role="alert">{error}</p>
    <button className="button secondary" type="button" onClick={() => setRevision(revision + 1)}>Retry exam strategy</button>
  </div>;
  if (result.available_attempts.length === 0) return <div className={styles.panel}>
    <p>Complete an assessment to use its marking scheme and recorded answers.</p>
    <Link href={"/practice/" + profileId}>Open Practice</Link>
  </div>;
  const selected = result.available_attempts.find(item => item.attempt_id === result.selected_attempt_id)!;

  return <>
    <section className={styles.panel}>
      <h2>Attempt or skip</h2>
      <p>Compare expected marks using confidence ratings from earlier graded answers in this range.</p>
      {result.evidence_coverage !== undefined && <p>{result.evidence_coverage === null ? "No recorded question evidence." :
        asPercent(result.evidence_coverage) + " of recorded questions have enough evidence for this simulation."}</p>}
      {result.assumptions && <details className={styles.inspectPanel}><summary>Simulation assumptions</summary>
        <ul>{result.assumptions.map(assumption => <li key={assumption}>{assumption}</li>)}</ul>
      </details>}
      <label>Completed assessment
        <select value={selected.attempt_id} disabled={running} onChange={event => setAttempt(event.target.value)}>
          {result.available_attempts.map(item => <option key={item.attempt_id} value={item.attempt_id}>
            {item.title} · {new Date(item.completed_at).toLocaleDateString()}
          </option>)}
        </select>
      </label>
      <p>Recorded scheme · {selected.marking.correct} correct · {selected.marking.wrong} wrong · {selected.marking.skip} skip</p>
      <form onSubmit={event => void calculate(event)} key={selected.attempt_id}>
        <MarksFields name="base_" marks={selected.marking} />
        <details className={styles.inspectPanel}>
          <summary>Question-type marks, exceptions and revisit time</summary>
          <div className={styles.knowledgeDetail}>
            <label>Question type override<select name="type" defaultValue=""><option value="">Use base marks</option>
              <option value="multiple_choice">Multiple choice</option><option value="numerical">Numerical</option>
            </select></label>
            <MarksFields name="type_" marks={selected.marking} />
            <label>Question exception<select name="exception" defaultValue=""><option value="">No exception</option>
              {result.questions.map((question, index) => <option key={question.id} value={question.id}>
                Recorded question {index + 1}{question.type ? " · " + names[question.type] : ""}
              </option>)}
            </select></label>
            <MarksFields name="exception_" marks={selected.marking} />
            <label>Revisit time budget in minutes<input name="minutes" type="number" min={1} max={720} /></label>
          </div>
        </details>
        <button className="button primary" type="submit" disabled={running}>{running ? "Calculating…" : "Compare strategies"}</button>
      </form>
      {error && <p role="alert">{error}</p>}
      <p role="status">Simulated base scheme · {result.marking.correct} correct · {result.marking.wrong} wrong · {result.marking.skip} skip · {breakEvenLabel(result.break_even)}.</p>
      {Object.entries(result.type_rules).map(([type, info]) => <p key={type}>{names[type]} · {breakEvenLabel(info.break_even)}</p>)}
      {result.exception_count > 0 && <p>{result.exception_count} question exception applied.</p>}
    </section>
    <section className={styles.panel}>
      <h2>Your confidence calibration</h2>
      <p>A personal estimate needs at least {result.minimum_sample} comparable graded answers. Estimates use a one-correct, one-incorrect prior to reduce extreme values on small samples.</p>
      <ul className={styles.evidenceList}>{Object.entries(result.calibration).map(([level, item]) => <li key={level}>
        <strong>{names[level]}</strong>
        <span>{item.correct} correct of {item.observations} earlier graded · {item.probability === null
          ? "Insufficient evidence" : asPercent(item.probability) + " estimated correct"}</span>
      </li>)}</ul>
    </section>
    <section className={styles.panel}>
      <h2>Strategy comparison</h2>
      <p>Expected marks use {result.modelled_questions} of {result.recorded_questions} recorded questions. Missing ratings, sparse calibration, skips and ungraded answers are excluded from the comparison.</p>
      <p>The model uses similar topics and difficulty where evidence allows. Revisit uses recorded response times and starts with easier, unflagged questions. Expected marks are estimates.</p>
      {!result.modelled_questions ? <p role="status">More earlier graded answers with confidence ratings are needed for a comparison.</p> :
        <ul className={styles.evidenceList}>{result.comparisons.map(item => <li key={item.strategy}>
          <strong>{names[item.strategy]}</strong>
          <span>{item.expected_marks} expected marks · {item.attempted} attempted · {item.skipped} skipped · {displayDuration(item.known_time_ms)} recorded
            {item.missing_time > 0 && ` · ${item.missing_time} without timing`}</span>
        </li>)}</ul>}
      <details className={styles.inspectPanel}>
        <summary>Recorded time by difficulty</summary>
        {result.difficulty_timing.length === 0 ? <p>No question timing with recorded difficulty.</p> :
          <ul className={styles.evidenceList}>{result.difficulty_timing.map(item => <li key={item.difficulty}>
            <strong>Difficulty {item.difficulty} of 5</strong><span>{displayDuration(item.average_ms)} average · {item.observations} timed</span>
          </li>)}</ul>}
      </details>
    </section>
  </>;
}
