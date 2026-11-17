"use client";

import { useState } from "react";
import type { HistoryAttempt } from "@/lib/practice";
import StudentExamStrategy from "./student-exam-strategy";
import StudentKnowledge from "./student-knowledge";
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
        <h2>Practice follow-up</h2>
        <p>{recovery.filter(concept => ["ready", "in_progress"].includes(concept.status)).length} recovery checks ready or in progress
          {" · "}{retention.filter(topic => topic.status === "due").length} retention checks due</p>
        <div className={styles.actions}>
          <button type="button" className="button secondary" onClick={() => setView("Recovery")}>Open Recovery</button>
        </div>
      </section>
    </>}
    {view === "Knowledge Map" && <StudentKnowledge key={windowSize} profileId={profileId} windowSize={windowSize}
      recovery={recovery} retention={retention} onRefresh={onRefresh} />}
    {view === "Recovery" && <StudentRecovery profileId={profileId} concepts={recovery} onRefresh={onRefresh} recentIds={recentIds} />}
    {view === "Retention" && <StudentRetention profileId={profileId} topics={retention} onRefresh={onRefresh} recentIds={recentIds}
      onRecovery={() => setView("Recovery")} />}
    {view === "Exam Strategy" && <StudentExamStrategy key={windowSize} profileId={profileId} windowSize={windowSize} />}
  </div>;
}
