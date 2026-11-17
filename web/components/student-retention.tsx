"use client";

import Link from "next/link";
import { RecoveryActions, type CheckTarget } from "./recovery-actions";
import styles from "./student-analytics.module.css";

type Review = {
  id: string; day: number; due_at: string; completed_at: string; attempt_id: string;
  question_id: string; confidence: string | null; is_correct: boolean | null; passed: boolean;
};
export type RetentionTopic = CheckTarget & {
  subject: string; chapter: string; topic: string; day: number | null; due_at: string | null;
  status: "upcoming" | "due" | "retained" | "reinforcement";
  history: Review[]; available_questions: number; retry_at: string | null;
};

const formatDate = (date: string) => new Date(date).toLocaleDateString();
function displayState(topic: RetentionTopic) {
  if (!topic.due_at) return topic.status === "retained" ? "Retained" : "Needs reinforcement";
  const today = new Date();
  const due = new Date(topic.due_at);
  if (due.toDateString() === today.toDateString()) return "Due today";
  return due < today ? "Overdue" : "Upcoming";
}

export default function StudentRetention({ profileId, topics, onRefresh, onRecovery, recentIds }: {
  profileId: string; topics: RetentionTopic[]; onRefresh: () => void; onRecovery: () => void; recentIds: Set<string>;
}) {
  const states = ["Overdue", "Due today", "Upcoming", "Retained", "Needs reinforcement"];
  const history = topics.flatMap(topic => topic.history.filter(event => recentIds.has(event.attempt_id)).map(event => ({ ...event, topic: topic.topic })))
    .sort((a, b) => Date.parse(b.completed_at) - Date.parse(a.completed_at));

  return <>
    <section className={styles.panel}>
      <h2>Delayed practice checks</h2>
      <p>After a successful recovery check, fresh questions test what you remember around days 3, 7 and 21.</p>
      {!topics.length && <p>Retention checks appear here after you verify your recovery on a fresh question.</p>}
      <ul className={styles.evidenceList}>
        {states.map(state => <li key={state}><strong>{state}</strong><span>{topics.filter(topic => displayState(topic) === state).length}</span></li>)}
      </ul>
    </section>
    {states.map(state => {
      const group = topics.filter(topic => displayState(topic) === state)
        .sort((a, b) => (a.due_at ?? "").localeCompare(b.due_at ?? ""));
      if (!group.length) return null;
      return <section key={state} className={styles.panel}>
        <h2>{state}</h2>
        {group.map(topic => <article key={topic.id} className={styles.knowledgeDetail}>
          <h3>{topic.topic}</h3><p>{topic.subject} · {topic.chapter}</p>
          {topic.due_at && topic.day && <p>Day {topic.day} check · {formatDate(topic.due_at)}</p>}
          {topic.status === "upcoming" && state === "Due today" &&
            <p>Opens at {new Date(topic.due_at!).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}.</p>}
          {topic.status === "due" && !topic.available_questions && !topic.draft_id &&
            <p>A fresh published question is unavailable.</p>}
          {topic.status === "reinforcement" && <div className={styles.actions}>
            {topic.retry_at && <p>Recovery check scheduled from {formatDate(topic.retry_at)}.</p>}
            <button type="button" className="button secondary" onClick={onRecovery}>Open Recovery</button>
          </div>}
          <RecoveryActions key={topic.stage ?? topic.id} profileId={profileId} target={topic} onRefresh={onRefresh} />
        </article>)}
      </section>;
    })}
    {history.length > 0 && <section className={styles.panel}>
      <h2>Completed retention checks in this range</h2>
      <ul className={styles.evidenceList}>
        {[3, 7, 21].map(day => {
          const results = history.filter(event => event.day === day);
          const passed = results.filter(event => event.passed).length;
          return <li key={day}><strong>Day {day}</strong><span>{results.length
            ? `${passed} of ${results.length} passed · ${Math.round(100 * passed / results.length)}%`
            : "No completed checks"}</span></li>;
        })}
      </ul>
      <details className={styles.inspectPanel}>
        <summary>Review completion history</summary>
        <ol className={styles.evidenceList}>{history.map(event => <li key={event.id}>
          <Link href={`/history/${event.attempt_id}/question/${encodeURIComponent(event.question_id)}`}>{event.topic} · Day {event.day}</Link>
          <span>{formatDate(event.completed_at)} · {event.passed ? "Passed" : "Needs reinforcement"}</span>
        </li>)}</ol>
      </details>
    </section>}
  </>;
}
