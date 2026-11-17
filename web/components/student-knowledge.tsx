"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { studentApi } from "@/lib/student-api";
import styles from "./student-analytics.module.css";

const quadrants = [
  ["confident_correct", "Confident and correct"],
  ["confident_wrong", "Confident but wrong"],
  ["uncertain_correct", "Uncertain but correct"],
  ["uncertain_wrong", "Uncertain and wrong"],
] as const;
const percent = (value: number | null) => value === null ? "—" :
  new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 }).format(value);
const date = (value: string) => new Date(value).toLocaleDateString();
const confidenceLabels: Record<string, string> = {
  sure: "Sure", not_sure: "Not sure", guessing: "Guessing", unrated: "Unrated",
};
type Counts = Record<(typeof quadrants)[number][0], number>;
type Breakdown = {
  quadrants: Counts;
  percentages: Record<(typeof quadrants)[number][0], number | null>;
  graded: number;
  rated: number;
  unrated: number;
  skipped: number;
  ungraded: number;
  accuracy: number | null;
  coverage: number | null;
  high_confidence_error_rate: number | null;
  gap: "possible" | "repeated" | null;
};
type Trend = Breakdown & { attempt_id: string; completed_at: string };
type Evidence = {
  attempt_id: string; question_id: string; completed_at: string;
  confidence: string | null; outcome: string; source: "web" | "device";
};
type Topic = Breakdown & { subject: string; chapter: string; topic: string; evidence: Evidence[]; trend: Trend[] };
type Knowledge = {
  overall: Breakdown; trend: Trend[]; topics: Topic[];
  missing_metadata: number; next_offset: number | null;
};

function TrendHistory({ trend }: { trend: Trend[] }) {
  return <ol className={styles.evidenceList}>
    {trend.map(item => <li key={item.attempt_id}>
      <Link href={"/history/" + item.attempt_id}>{date(item.completed_at)} attempt</Link>
      <span>{item.rated} rated · {item.graded} graded</span>
      {item.rated > 0 && <>
        <span className={styles.reliabilityBar} aria-hidden="true">
          {quadrants.map(([key, label]) => <i key={key} data-quadrant={key}
            title={label + " · " + item.quadrants[key]}
            style={{ flexGrow: item.quadrants[key] }} />)}
        </span>
        <span className="visually-hidden">{quadrants.map(([key, label]) => label + " " + item.quadrants[key]).join(", ")}</span>
      </>}
    </li>)}
  </ol>;
}

export default function StudentKnowledge({ profileId, windowSize }: { profileId: string; windowSize: number }) {
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<{ offset: number; revision: number; data?: Knowledge; failed?: boolean }>();
  useEffect(() => {
    let active = true;
    studentApi<Knowledge>(`profiles/${profileId}/analytics/knowledge?window=${windowSize}&offset=${offset}`)
      .then(data => { if (active) setResult({ data, offset, revision }); })
      .catch(() => { if (active) setResult({ failed: true, offset, revision }); });
    return () => { active = false; };
  }, [profileId, windowSize, offset, revision]);

  if (result?.offset !== offset || result.revision !== revision) {
    return <div className={styles.loading} role="status"><span className="visually-hidden">Loading knowledge map.</span><div /><div /></div>;
  }
  if (!result.data) return <div className={styles.panel}>
    <p role="alert">The knowledge map is unavailable.</p>
    <button type="button" className="button secondary" onClick={() => setRevision(revision + 1)}>Retry knowledge map</button>
  </div>;
  const { overall, topics, trend, missing_metadata: missing, next_offset: next } = result.data;
  return <>
    <section className={styles.panel} aria-labelledby="reliability-overview">
      <h2 id="reliability-overview">How confidence matches your answers</h2>
      <div className={styles.metrics}>
        {quadrants.map(([key, label]) => <div className={styles.reliabilityMetric} key={key}>
          <span>{label}</span>
          <strong>{overall.quadrants[key]}</strong>
          <span>{percent(overall.percentages[key])}</span>
        </div>)}
      </div>
      <p>{overall.rated} of {overall.graded} graded answers had a confidence rating ({percent(overall.coverage)}).
        {" "}{overall.unrated} unrated, {overall.skipped} recorded skips, and {overall.ungraded} ungraded answers sit outside the four percentages.</p>
      {overall.high_confidence_error_rate !== null &&
        <p>{percent(overall.high_confidence_error_rate)} of graded Sure answers were incorrect.</p>}
      {!overall.rated && <Link href={"/practice/" + profileId}>Practice and rate your confidence</Link>}
    </section>
    <section className={styles.panel} aria-labelledby="topic-reliability">
      <h2 id="topic-reliability">Topic reliability</h2>
      <p>Each topic uses its recorded subject and chapter. A confident mistake can indicate a possible understanding gap.</p>
      {missing > 0 && <p>{missing} observations have incomplete topic information and appear only in the overall totals.</p>}
      {!topics.length && <p role="status">No topic-level evidence in this range.</p>}
      {topics.map(topic => <details className={styles.inspectPanel} key={JSON.stringify([topic.subject, topic.chapter, topic.topic])}>
        <summary><strong>{topic.topic}</strong> · {topic.subject} · {topic.chapter}
          {" · "}{percent(topic.accuracy)} accuracy across {topic.graded} graded
          {topic.gap && (topic.gap === "repeated" ? " · Repeated confident mistakes" : " · Possible understanding gap")}
        </summary>
        <div className={styles.knowledgeDetail}>
          <p>{topic.rated} rated · {topic.unrated} unrated · {topic.skipped} skipped · {percent(topic.high_confidence_error_rate)} Sure answers incorrect</p>
          <h3>Recent topic attempts</h3>
          <TrendHistory trend={topic.trend} />
          <h3>Answer evidence</h3>
          <ul className={styles.evidenceList}>{topic.evidence.map(answer => <li key={JSON.stringify([answer.attempt_id, answer.question_id])}>
            <Link href={`/history/${answer.attempt_id}/question/${encodeURIComponent(answer.question_id)}`}>
              Review {answer.source === "device" ? "Pi" : "web"} answer
            </Link>
            <span>{date(answer.completed_at)} · {confidenceLabels[answer.confidence ?? "unrated"]} · {answer.outcome === "wrong" ? "Incorrect" : answer.outcome}</span>
          </li>)}</ul>
          <p>{topic.gap ? "Review the explanation before your next practice." : "Keep practicing to build more evidence."}</p>
        </div>
      </details>)}
      {(offset > 0 || next !== null) && <div className={styles.actions}>
        <button type="button" className="button secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 12))}>Previous topics</button>
        <button type="button" className="button secondary" disabled={next === null} onClick={() => { if (next !== null) setOffset(next); }}>Next topics</button>
      </div>}
    </section>
    {trend.length > 0 && <section className={styles.panel}>
      <h2>Reliability over recent attempts</h2>
      <p>The bars show the four-way breakdown for each attempt. Compare the number of rated answers before comparing attempts.</p>
      <ul className={styles.legend}>{quadrants.map(([key, label]) => <li key={key}>
        <span className={styles.reliabilitySwatch} data-quadrant={key} aria-hidden="true" />{label}
      </li>)}</ul>
      <TrendHistory trend={trend} />
    </section>}
  </>;
}
