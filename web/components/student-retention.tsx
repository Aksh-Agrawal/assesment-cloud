"use client";

import Link from "next/link";
import { useState } from "react";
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

export default function StudentRetention({ profileId, topics, onRefresh, recentIds }: {
  profileId: string; topics: RetentionTopic[]; onRefresh: () => void; recentIds: Set<string>;
}) {
  const [allHistory, setAllHistory] = useState(false);
  const [historyPage, setHistoryPage] = useState(0);
  const [pages, setPages] = useState<Record<string, number>>({});
  const states = ["Overdue", "Due today", "Upcoming", "Retained", "Needs reinforcement"];
  const history = topics.flatMap(topic => topic.history.filter(event => allHistory || recentIds.has(event.attempt_id)).map(event => ({ ...event, topic: topic.topic })))
    .sort((a, b) => Date.parse(b.completed_at) - Date.parse(a.completed_at));
  const currentHistoryPage = Math.min(historyPage, Math.max(0, Math.ceil(history.length / 10) - 1));

  return <>
    <section className={styles.panel}>
      <h2>Delayed practice checks</h2>
      <p>After a successful recovery check, fresh questions test what you remember around days 3, 7 and 21.</p>
      <p>These are pilot review intervals. They do not estimate a forgetting curve.</p>
      <label>Completed review history<select value={allHistory ? "all" : "recent"} onChange={event => {
        setAllHistory(event.target.value === "all"); setHistoryPage(0);
      }}><option value="recent">Selected attempt range</option><option value="all">All completed reviews</option></select></label>
      {!topics.length && <p>Retention checks appear here after you verify your recovery on a fresh question.</p>}
      <ul className={styles.evidenceList}>
        {states.map(state => <li key={state}><strong>{state}</strong><span>{topics.filter(topic => displayState(topic) === state).length}</span></li>)}
      </ul>
    </section>
    {states.map(state => {
      const group = topics.filter(topic => displayState(topic) === state)
        .sort((a, b) => (a.due_at ?? "").localeCompare(b.due_at ?? ""));
      if (!group.length) return null;
      const page = Math.min(pages[state] ?? 0, Math.ceil(group.length / 10) - 1);
      return <section key={state} className={styles.panel}>
        <h2>{state}</h2>
        {group.slice(page * 10, (page + 1) * 10).map(topic => <article key={topic.id} className={styles.knowledgeDetail}>
          <h3>{topic.topic}</h3><p>{topic.subject} · {topic.chapter}</p>
          {topic.due_at && topic.day && <p>Day {topic.day} check · {formatDate(topic.due_at)}</p>}
          {topic.status === "upcoming" && state === "Due today" &&
            <p>Opens at {new Date(topic.due_at!).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}.</p>}
          {topic.status === "due" && !topic.available_questions && !topic.draft_id &&
            <p>A fresh published question is unavailable.</p>}
          {topic.status === "reinforcement" && <div className={styles.actions}>
            <Link className="button secondary" href={"/practice/" + profileId}>Open Practice</Link>
          </div>}
          <RecoveryActions key={topic.stage ?? topic.id} profileId={profileId} target={topic} onRefresh={onRefresh} />
        </article>)}
        {group.length > 10 && <div className={styles.actions}>
          <button className="button secondary" type="button" disabled={page === 0} onClick={() => setPages({ ...pages, [state]: page - 1 })}>Previous {state.toLowerCase()}</button>
          <span>Page {page + 1} of {Math.ceil(group.length / 10)}</span>
          <button className="button secondary" type="button" disabled={(page + 1) * 10 >= group.length} onClick={() => setPages({ ...pages, [state]: page + 1 })}>Next {state.toLowerCase()}</button>
        </div>}
      </section>;
    })}
    {history.length > 0 && <section className={styles.panel}>
      <h2>{allHistory ? "Completed retention checks" : "Completed retention checks in this range"}</h2>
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
        <ol className={styles.evidenceList}>{history.slice(currentHistoryPage * 10, (currentHistoryPage + 1) * 10).map(event => <li key={event.id}>
          <Link href={`/history/${event.attempt_id}/question/${encodeURIComponent(event.question_id)}`}>{event.topic} · Day {event.day}</Link>
          <span>{formatDate(event.completed_at)} · {event.passed ? "Passed" : "Needs reinforcement"}</span>
        </li>)}</ol>
        {history.length > 10 && <div className={styles.actions}>
          <button className="button secondary" type="button" disabled={!currentHistoryPage} onClick={() => setHistoryPage(currentHistoryPage - 1)}>Previous completed checks</button>
          <span>Page {currentHistoryPage + 1} of {Math.ceil(history.length / 10)}</span>
          <button className="button secondary" type="button" disabled={(currentHistoryPage + 1) * 10 >= history.length} onClick={() => setHistoryPage(currentHistoryPage + 1)}>Next completed checks</button>
        </div>}
      </details>
    </section>}
  </>;
}
