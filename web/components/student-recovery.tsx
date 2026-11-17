"use client";

import Link from "next/link";
import { useState } from "react";
import { studentApi } from "@/lib/student-api";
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
  foundational_practice: "Recent uncertain answers were mostly incorrect. Try a foundational question.",
  reinforcement: "Recent uncertain answers were mostly correct. Try a fresh question to reinforce the topic.",
  unsuccessful_check: "The last check did not verify recovery. Practice before trying another fresh question.",
};

export type RecoveryConcept = {
  id: string;
  subject: string;
  chapter: string;
  topic: string;
  status: "waiting" | "ready" | "in_progress" | "no_questions" | "recovered" | "dismissed";
  due_at: string;
  mistake_attempt_id: string;
  last_check_attempt_id: string | null;
  verified_attempt_id: string | null;
  draft_id: string | null;
  can_start: boolean;
  can_send_to_pi?: boolean;
  pi_status?: string | null;
  confidence_history: ConfidenceAnswer[];
  recommendation?: {
    id: string; reason: string; priority: number; observations: number;
    available_questions: number; suggested_quantity: number; last_check_passed: boolean | null;
  };
};

export default function StudentRecovery({
  profileId, concepts, onRefresh, recentIds,
}: {
  profileId: string;
  concepts: RecoveryConcept[];
  onRefresh: () => void;
  recentIds: Set<string>;
}) {
  const [updating, setUpdating] = useState<string | null>(null);
  const [error, setError] = useState<{ id: string; message: string } | null>(null);
  const [page, setPage] = useState(0);
  const recovered = concepts.filter(concept => concept.status === "recovered").length;

  async function dismiss(concept: RecoveryConcept) {
    if (!concept.recommendation) return;
    setUpdating(concept.id);
    setError(null);
    try {
      await studentApi(
        `profiles/${profileId}/analytics/recovery/${concept.id}/dismiss`,
        "POST",
        { recommendation_id: concept.recommendation.id, dismissed: concept.status !== "dismissed" },
      );
      onRefresh();
    } catch (problem) {
      setError({ id: concept.id, message: problem instanceof Error ? problem.message : "Unable to update this recommendation." });
    } finally {
      setUpdating(null);
    }
  }

  const statusLabels = {
    ready: "Ready to check",
    in_progress: "In progress",
    waiting: "Scheduled",
    no_questions: "Awaiting a question",
    recovered: "Recovered",
    dismissed: "Dismissed",
  };
  const statusOrder = Object.keys(statusLabels);
  const pageSize = 10;
  const ordered = [...concepts].sort((a, b) => statusOrder.indexOf(a.status) - statusOrder.indexOf(b.status)
    || (b.recommendation?.priority ?? 0) - (a.recommendation?.priority ?? 0));

  return (
    <section className={styles.recovery} aria-labelledby="recovery-heading">
      <div className={styles.sectionHeader}>
        <div>
          <h2 id="recovery-heading">Verified recovery</h2>
          <p>Use fresh questions to review understanding gaps. Check schedules use your full history.</p>
        </div>
        {concepts.length > 0 && <div className={styles.recoveryProgress}>
          <span><strong>{recovered} of {concepts.length}</strong> concepts recovered</span>
          <progress aria-label="Concepts recovered" value={recovered} max={concepts.length} />
        </div>}
      </div>
      {concepts.length === 0 ? (
        <div className={styles.panel}><p className={styles.quiet}>No recovery recommendations yet.</p></div>
      ) : (
        <ul className={styles.recoveryCards}>
          {ordered.slice(page * pageSize, (page + 1) * pageSize).map((concept) => (
            <li key={concept.id} className={styles.panel}>
              <div className={styles.conceptHeader}>
                <div><h3>{concept.topic}</h3><p>{concept.subject} · {concept.chapter}</p></div>
                <span className={styles.badge} data-status={concept.status}>{
                  concept.recommendation?.last_check_passed === false && concept.status !== "recovered" &&
                    concept.status !== "in_progress" && concept.status !== "dismissed" ? "Needs more practice" :
                  concept.status === "ready" && ["foundational_practice", "reinforcement"].includes(concept.recommendation?.reason ?? "")
                    ? "Recommended practice" : statusLabels[concept.status]
                }</span>
              </div>
              <p className={styles.conceptStatus}>
                {concept.status === "recovered" && "Correct on a fresh question"}
                {concept.status === "waiting" && `Check opens ${dateFormat.format(new Date(concept.due_at))}`}
                {concept.status === "ready" && "A fresh question is ready."}
                {concept.status === "no_questions" && "Waiting for a fresh question on this concept."}
                {concept.status === "in_progress" && "Pick up where you left off."}
              </p>
              {concept.last_check_attempt_id && concept.status !== "recovered" && <p>
                Recovery requires a correct answer rated Sure or Not Sure.
              </p>}
              {concept.recommendation && <>
                <p>{recoveryReasonLabels[concept.recommendation.reason]}</p>
                <p>{concept.recommendation.observations} rated observations
                  {(concept.status === "ready" || concept.status === "no_questions") &&
                    ` · ${concept.recommendation.available_questions} fresh questions available`}
                  {concept.status === "ready" && ` · Try ${concept.recommendation.suggested_quantity} question to check`}</p>
              </>}
              <RecoveryActions profileId={profileId} target={concept} onRefresh={onRefresh} />
              <div className={styles.actions}>
                {concept.verified_attempt_id ? (
                  <Link href={"/history/" + concept.verified_attempt_id}>View recovery result</Link>
                ) : (
                  <Link href={"/history/" + concept.mistake_attempt_id +
                    (concept.recommendation?.reason?.includes("practice") || concept.recommendation?.reason === "reinforcement"
                      ? "" : "/confident-mistakes")}>Review supporting attempt</Link>
                )}
                {concept.last_check_attempt_id && !concept.verified_attempt_id &&
                  <Link href={"/history/" + concept.last_check_attempt_id}>View last check</Link>}
                {concept.recommendation && !concept.verified_attempt_id && !concept.draft_id &&
                  <button type="button" className="button secondary" disabled={updating !== null}
                    onClick={() => void dismiss(concept)}>{concept.status === "dismissed" ? "Restore recommendation" : "Dismiss recommendation"}</button>}
              </div>
              {error?.id === concept.id && <p role="alert">{error.message}</p>}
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
      {ordered.length > pageSize && <div className={styles.actions}>
        <button type="button" className="button secondary" disabled={page === 0}
          onClick={() => setPage(page - 1)}>Previous recommendations</button>
        <button type="button" className="button secondary" disabled={(page + 1) * pageSize >= ordered.length}
          onClick={() => setPage(page + 1)}>Next recommendations</button>
      </div>}
    </section>
  );
}
