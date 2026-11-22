"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { studentApi } from "@/lib/student-api";
import { RecoveryActions } from "./recovery-actions";
import type { RecoveryConcept } from "./student-recovery";
import analytics from "./student-analytics.module.css";
import styles from "./student-knowledge.module.css";

type Evidence = {
  attempt_id: string; question_id: string; source: string; completed_at: string;
  outcome: string; selected_key: string | null; confidence: string | null;
};
type Concept = {
  id: string; namespace: string; subject: string; chapter: string; name: string;
  graded: number; rated: number; skipped: number; ungraded: number;
  missing_confidence: number; explicit_unrated: number; accuracy: number | null;
  gap: "possible" | "repeated" | null; attempt_count: number; last_practiced_at: string;
  quadrants: Record<string, number>; evidence: Evidence[]; related_topics: string[];
  comparison: { status: string; previous_graded: number; recent_graded: number;
    previous_accuracy: number | null; recent_accuracy: number | null; rule: string };
  prerequisites: { id: string; name: string }[];
};
type Projection = {
  items: Concept[]; mapped_responses: number; unmapped_responses: number;
  concept_count: number; next_offset: number | null;
  facets: { namespace: string; subject: string; chapter: string }[];
};
const labels: Record<string, string> = {
  sure: "Sure", not_sure: "Not sure", guessing: "Guessing", unrated: "Unrated",
  confident_correct: "Sure and correct", confident_wrong: "Sure and incorrect",
  uncertain_correct: "Uncertain and correct", uncertain_wrong: "Uncertain and incorrect",
};
const percent = (value: number) => new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 }).format(value);
const date = (value: string) => new Date(value).toLocaleDateString(undefined, { dateStyle: "medium" });

export default function StudentConcepts({ profileId, windowSize, recovery, onRefresh, onTopics }: {
  profileId: string; windowSize: number; recovery: RecoveryConcept[]; onRefresh: () => void; onTopics: () => void;
}) {
  const [filters, setFilters] = useState({ namespace: "", subject: "", chapter: "" });
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const params = new URLSearchParams({ view: "concepts", window: String(windowSize), offset: String(offset), limit: "12" });
  for (const [name, value] of Object.entries(filters)) if (value) params.set(name, value);
  const path = `profiles/${profileId}/analytics/knowledge?${params}`;
  const key = path + "#" + revision;
  const [result, setResult] = useState<{ key: string; data?: Projection }>();
  useEffect(() => {
    let active = true;
    studentApi<Projection>(path).then(data => { if (active) setResult({ key, data }); })
      .catch(() => { if (active) setResult({ key }); });
    return () => { active = false; };
  }, [path, key]);
  const pending = result?.key !== key;
  const data = pending ? undefined : result?.data;
  const facets = data?.facets ?? [];
  const unique = (values: string[]) => [...new Set(values)].sort();
  return <div className={styles.knowledge}>
    <section className={analytics.panel} aria-labelledby="reviewed-concepts-title">
      <h2 id="reviewed-concepts-title">Reviewed concepts</h2>
      <p>Concepts use reviewed question mappings. Your recorded topic history remains available when a question has no mapping.</p>
      {pending ? <div className={styles.skeleton} role="status"><span className="visually-hidden">Loading reviewed concepts.</span></div> : !data ? <div>
        <p role="alert">Concept results are unavailable. Your assessment history is still saved.</p>
        <button type="button" className="button secondary" onClick={() => setRevision(value => value + 1)}>Retry concept results</button>
      </div> : <>
        <p role="status">{data.mapped_responses} recorded responses have reviewed mappings; {data.unmapped_responses} are unclassified.
          A question can cover several concepts. Concept counts cannot be added together.</p>
        <div className={styles.controls}>
          <label>Exam or curriculum<select value={filters.namespace} onChange={event => {
            setFilters({ namespace: event.target.value, subject: "", chapter: "" }); setOffset(0);
          }}><option value="">All curricula</option>{unique(facets.map(item => item.namespace)).map(value => <option key={value}>{value}</option>)}</select></label>
          <label>Concept subject<select value={filters.subject} onChange={event => {
            setFilters({ ...filters, subject: event.target.value, chapter: "" }); setOffset(0);
          }}><option value="">All subjects</option>{unique(facets.filter(item => !filters.namespace || item.namespace === filters.namespace)
            .map(item => item.subject)).map(value => <option key={value}>{value}</option>)}</select></label>
          <label>Concept chapter<select value={filters.chapter} disabled={!filters.subject} onChange={event => {
            setFilters({ ...filters, chapter: event.target.value }); setOffset(0);
          }}><option value="">All chapters</option>{unique(facets.filter(item => item.subject === filters.subject &&
            (!filters.namespace || item.namespace === filters.namespace)).map(item => item.chapter)).map(value => <option key={value}>{value}</option>)}</select></label>
        </div>
        {!data.items.length && <div><p>No assessed concepts match this view. Unmapped questions still count in your recorded assessment results.</p>
          <button type="button" className="button secondary" onClick={onTopics}>View recorded topics</button></div>}
        {data.items.map(concept => {
          const check = recovery.find(item => concept.related_topics.includes(item.id) && (item.can_start || item.draft_id));
          return <article key={concept.id} className={styles.detail}>
            <h3>{concept.name}</h3><p>{concept.namespace} / {concept.subject} / {concept.chapter}</p>
            <p>{concept.accuracy === null ? "No graded answers" : percent(concept.accuracy) + " observed accuracy"}
              {" · "}{concept.graded} graded answers across {concept.attempt_count} attempts.
              {" "}Last practiced {date(concept.last_practiced_at)}.</p>
            <p>{concept.gap === "repeated" ? "Repeated confident mistakes: a possible misconception to investigate." :
              concept.gap === "possible" ? "A confident mistake needs review; it does not establish a misconception." : ""}</p>
            <p>{concept.comparison.status}. {concept.comparison.previous_graded} earlier and {concept.comparison.recent_graded} recent graded answers.</p>
            <details className={styles.chartValues}>
              <summary>Review concept evidence</summary>
              <p>{concept.comparison.rule} Recent-question results do not measure delayed retention.</p>
              {concept.comparison.previous_accuracy !== null && <p>Earlier: {percent(concept.comparison.previous_accuracy)}.
                Recent: {percent(concept.comparison.recent_accuracy!)}.</p>}
              <ul className={analytics.evidenceList}>{Object.entries(concept.quadrants).map(([kind, count]) =>
                <li key={kind}><span>{labels[kind]}</span><strong>{count}</strong></li>)}</ul>
              <p>{concept.missing_confidence} confidence ratings not recorded; {concept.explicit_unrated} explicitly Unrated.
                {" "}{concept.skipped} skipped; {concept.ungraded} ungraded.</p>
              {concept.prerequisites.length > 0 && <p>For these repeated mistakes, consider reviewing a stored prerequisite:
                {" "}{concept.prerequisites.map(item => item.name).join(", ")}. This relationship was reviewed separately from your results.</p>}
              <p>Showing up to eight recorded answers, with confident mistakes first.</p>
              <ul className={analytics.evidenceList}>{concept.evidence.map(answer => <li key={answer.attempt_id + "/" + answer.question_id}>
                <Link href={`/history/${answer.attempt_id}/question/${encodeURIComponent(answer.question_id)}`}>
                  Review {answer.source === "device" ? "Pi" : "web"} answer</Link>
                <span>{date(answer.completed_at)} · {answer.confidence ? labels[answer.confidence] : "Confidence not recorded"}
                  {" · "}{answer.outcome === "wrong" ? "Incorrect" : answer.outcome}
                  {answer.selected_key !== null && " · Selected " + answer.selected_key}</span>
              </li>)}</ul>
              {check ? <RecoveryActions profileId={profileId} target={check} kind="recovery" onRefresh={onRefresh} /> :
                <Link className="button secondary" href={`/practice/${profileId}`}>Open Practice</Link>}
            </details>
          </article>;
        })}
        {(offset > 0 || data.next_offset !== null) && <div className={analytics.actions}>
          <button type="button" className="button secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 12))}>Previous concepts</button>
          <span aria-live="polite">{offset + 1}–{offset + data.items.length} of {data.concept_count}</span>
          <button type="button" className="button secondary" disabled={data.next_offset === null} onClick={() => setOffset(data.next_offset!)}>Next concepts</button>
        </div>}
      </>}
    </section>
  </div>;
}
