"use client";

import { useState } from "react";
import type { HistoryAttempt } from "@/lib/practice";
import StudentExamStrategy from "./student-exam-strategy";
import StudentKnowledge from "./student-knowledge";
import StudentConcepts from "./student-concepts";
import StudentPerformance, { RECENT_ATTEMPT_LIMIT } from "./student-performance";
import StudentRecovery, { type RecoveryConcept } from "./student-recovery";
import StudentRetention, { type RetentionTopic } from "./student-retention";
import styles from "./student-analytics.module.css";

const views = ["Overview", "Knowledge Map", "Recovery", "Retention", "Exam Strategy"] as const;

export default function StudentAnalytics({ profileId, attempts, recovery, retention, search, onRefresh }: {
  profileId: string; attempts: HistoryAttempt[]; recovery: RecoveryConcept[]; retention: RetentionTopic[];
  search: string; onRefresh: () => void;
}) {
  const [view, setView] = useState<(typeof views)[number]>("Overview");
  const [windowSize, setWindowSize] = useState(RECENT_ATTEMPT_LIMIT);
  const [mapKind, setMapKind] = useState("topics");
  const recentIds = new Set(attempts.slice(0, windowSize).map(attempt => attempt.attempt_id));
  return <div className={styles.content}>
    <div className={styles.rangeControl}>
      <h1>{view === "Overview" ? "Analytics overview" : view}</h1>
      <label><span className="visually-hidden">Attempt range</span>
        <select value={windowSize} onChange={event => setWindowSize(Number(event.target.value))}>
          {[5, 10, RECENT_ATTEMPT_LIMIT].map(value => <option key={value} value={value}>Last {value} attempts</option>)}
        </select>
      </label>
    </div>
    <nav aria-label="Analytics sections" className={styles.analyticsNav}>
      {views.map(label => <button key={label} type="button" aria-current={view === label ? "page" : undefined}
        onClick={() => setView(label)}>{label}</button>)}
    </nav>
    {view === "Overview" && <>
      <StudentPerformance profileId={profileId} attempts={attempts} search={search} windowSize={windowSize} />
      <section className={styles.panel}>
        <h2>What should I revise next?</h2>
        <p>{recovery.filter(concept => concept.verified_attempt_id).length} verified recoveries
          {" · "}{retention.filter(topic => topic.status === "due").length} retention checks due</p>
        {recovery.filter(concept => !concept.verified_attempt_id && concept.status !== "dismissed").slice(0, 3).map(concept =>
          <p key={concept.id}>{concept.topic} — {concept.recommendation?.observations ?? 0} rated observations.
            {" "}{concept.recommendation?.available_questions ?? 0} fresh questions available.</p>)}
        <div className={styles.actions}>
          <button type="button" className="button secondary" onClick={() => setView("Recovery")}>Open Recovery</button>
        </div>
      </section>
    </>}
    {view === "Knowledge Map" && <>
      <label>Knowledge view<select aria-label="Knowledge view" value={mapKind} onChange={event => setMapKind(event.target.value)}>
        <option value="topics">Recorded topics</option><option value="concepts">Reviewed concepts</option>
      </select></label>
      {mapKind === "concepts" ? <StudentConcepts key={profileId + windowSize} profileId={profileId} windowSize={windowSize}
        recovery={recovery} onRefresh={onRefresh} onTopics={() => setMapKind("topics")} /> :
        <StudentKnowledge key={profileId + windowSize} profileId={profileId} windowSize={windowSize}
          recovery={recovery} retention={retention} onRefresh={onRefresh} />}
    </>}
    {view === "Recovery" && <StudentRecovery profileId={profileId} concepts={recovery} recentIds={recentIds} onRefresh={onRefresh} />}
    {view === "Retention" && <StudentRetention profileId={profileId} topics={retention} onRefresh={onRefresh} recentIds={recentIds} />}
    {view === "Exam Strategy" && <StudentExamStrategy key={windowSize} profileId={profileId} windowSize={windowSize} />}
  </div>;
}
