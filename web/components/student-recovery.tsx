"use client";

import Link from "next/link";
import { useState } from "react";
import type { CheckTarget } from "./recovery-actions";
import { RecoveryActions } from "./recovery-actions";
import styles from "./student-analytics.module.css";

type ConfidenceAnswer = {
  attempt_id: string;
  question_id: string;
  completed_at: string;
  confidence: "sure" | "not_sure" | "guessing" | "unrated" | null;
  is_correct: boolean;
  source?: "device" | "web";
};

const confidenceLabels = {
  sure: "Sure",
  not_sure: "Not Sure",
  guessing: "Guess",
  unrated: "Unrated",
};

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

export const recoveryReasonLabels: Record<string, string> = {
  repeated_confident_mistakes: "Confident mistakes recurred on different questions across multiple attempts.",
  possible_understanding_gap: "A confident mistake suggests a possible understanding gap. Review the explanation.",
  foundational_practice: "Recent uncertain answers were mostly incorrect.",
  missed_topic: "You missed a question on this topic.",
  unsuccessful_check: "A fresh question can come up again in practice.",
};

export type RecoveryConcept = CheckTarget & {
  subject: string;
  chapter: string;
  topic: string;
  status: "waiting" | "ready" | "in_progress" | "no_questions" | "recovered" | "dismissed";
  due_at: string;
  mistake_attempt_id: string;
  last_check_attempt_id: string | null;
  verified_attempt_id: string | null;
  confidence_history: ConfidenceAnswer[];
  recommendation?: {
    id: string; reason: string; priority: number; observations: number;
    available_questions: number; suggested_quantity: number; last_check_passed: boolean | null;
    priority_factors?: { distinct_confident_mistakes: number };
  };
};

export default function StudentRecovery({
  profileId, concepts, recentIds, onRefresh = () => {},
}: {
  profileId: string;
  concepts: RecoveryConcept[];
  recentIds: Set<string>;
  onRefresh?: () => void;
}) {
  const [page, setPage] = useState(0);
  const [pendingPage, setPendingPage] = useState(0);
  const pageSize = 10;
  const recovered = concepts.filter(concept => concept.verified_attempt_id);
  const pending = concepts.filter(concept => !concept.verified_attempt_id && concept.status !== "dismissed");
  const attentionPage = Math.min(pendingPage, Math.max(0, Math.ceil(pending.length / pageSize) - 1));
  const currentPage = Math.min(page, Math.max(0, Math.ceil(recovered.length / pageSize) - 1));

  return (
    <section className={styles.recovery} aria-labelledby="recovery-heading">
      <div className={styles.sectionHeader}>
        <div>
          <h2 id="recovery-heading">Verified recovery</h2>
          <p>Fresh questions on missed topics can appear in practice. A correct answer rated Sure or Not Sure verifies recovery.</p>
        </div>
      </div>
      <div className={styles.panel}>
        <h3>Needs attention</h3>
        {!pending.length && <p>Follow-up recommendations appear after a graded mistake.</p>}
        {pending.slice(attentionPage * pageSize, (attentionPage + 1) * pageSize).map(concept => <article key={concept.id} className={styles.knowledgeDetail}>
          <h4>{concept.topic}</h4><p>{concept.subject} · {concept.chapter}</p>
          <p>{concept.last_check_attempt_id && concept.recommendation?.last_check_passed === false ? "Needs reinforcement" :
            concept.draft_id ? "Check in progress" : concept.can_start ? "Ready to check" : concept.status === "waiting" ? "Scheduled" : "Recommended practice"}.
            {" "}{recoveryReasonLabels[concept.recommendation?.reason ?? "missed_topic"]}</p>
          <p>{concept.recommendation?.observations ?? 0} rated observations; {concept.recommendation?.available_questions ?? 0} fresh questions available.</p>
          <Link className="button secondary" href={`/history/${concept.mistake_attempt_id}`}>Review prior mistake</Link>
          {concept.can_start || concept.draft_id ? <RecoveryActions profileId={profileId} target={concept} kind="recovery" onRefresh={onRefresh} /> :
            <p>Add suitable questions to Practice when a fresh check is unavailable.</p>}
        </article>)}
        {pending.length > pageSize && <div className={styles.actions}>
          <button type="button" className="button secondary" disabled={!attentionPage} onClick={() => setPendingPage(attentionPage - 1)}>Previous recommendations</button>
          <span aria-live="polite">Page {attentionPage + 1} of {Math.ceil(pending.length / pageSize)}</span>
          <button type="button" className="button secondary" disabled={(attentionPage + 1) * pageSize >= pending.length} onClick={() => setPendingPage(attentionPage + 1)}>Next recommendations</button>
        </div>}
      </div>
      {recovered.length === 0 ? (
        <div className={styles.panel}>
          <p className={styles.quiet}>No verified recoveries yet.</p>
          <Link className="button secondary" href={"/practice/" + profileId}>Open Practice</Link>
        </div>
      ) : (
        <ul className={styles.recoveryCards}>
          {recovered.slice(currentPage * pageSize, (currentPage + 1) * pageSize).map((concept) => (
            <li key={concept.id} className={styles.panel}>
              <div className={styles.conceptHeader}>
                <div><h3>{concept.topic}</h3><p>{concept.subject} · {concept.chapter}</p></div>
                <span className={styles.badge} data-status="recovered">Recovered</span>
              </div>
              <div className={styles.actions}>
                <Link href={"/history/" + concept.verified_attempt_id}>View recovery result</Link>
              </div>
              {concept.confidence_history.some(answer => recentIds.has(answer.attempt_id)) && <details className={styles.timeline}>
                <summary>Confidence history <span>{concept.confidence_history.filter(answer => recentIds.has(answer.attempt_id)).length}</span></summary>
                <ol>
                  {concept.confidence_history.filter(answer => recentIds.has(answer.attempt_id)).map((answer) => (
                    <li key={answer.attempt_id + ":" + answer.question_id}>
                      <span data-outcome={answer.is_correct ? "correct" : "wrong"} aria-hidden="true" />
                      <div>
                        <Link href={`/history/${answer.attempt_id}/question/${encodeURIComponent(answer.question_id)}`}>
                          {confidenceLabels[answer.confidence ?? "unrated"]} · {answer.is_correct ? "Correct" : "Wrong"}
                        </Link>
                        <time dateTime={answer.completed_at}>{dateFormat.format(new Date(answer.completed_at))}</time>
                        {answer.source === "device" && <small>Raspberry Pi</small>}
                      </div>
                    </li>
                  ))}
                </ol>
              </details>}
            </li>
          ))}
        </ul>
      )}
      {recovered.length > pageSize && <div className={styles.actions}>
        <button type="button" className="button secondary" disabled={currentPage === 0}
          onClick={() => setPage(currentPage - 1)}>Previous recoveries</button>
        <button type="button" className="button secondary" disabled={(currentPage + 1) * pageSize >= recovered.length}
          onClick={() => setPage(currentPage + 1)}>Next recoveries</button>
      </div>}
    </section>
  );
}
