"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { studentApi } from "@/lib/student-api";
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

export type RecoveryConcept = {
  id: string;
  subject: string;
  chapter: string;
  topic: string;
  status: "waiting" | "ready" | "in_progress" | "no_questions" | "recovered";
  due_at: string;
  mistake_attempt_id: string;
  last_check_attempt_id: string | null;
  verified_attempt_id: string | null;
  draft_id: string | null;
  can_start: boolean;
  can_send_to_pi?: boolean;
  pi_status?: string | null;
  confidence_history: ConfidenceAnswer[];
};

export default function StudentRecovery({
  profileId, concepts, onRefresh,
}: {
  profileId: string;
  concepts: RecoveryConcept[];
  onRefresh: () => void;
}) {
  const router = useRouter();
  const [starting, setStarting] = useState<string | null>(null);
  const [error, setError] = useState<{ id: string; message: string } | null>(null);
  const recovered = concepts.filter((concept) => concept.status === "recovered").length;

  async function start(concept: RecoveryConcept) {
    setStarting(concept.id);
    setError(null);
    try {
      const key = "recovery-start:" + profileId + ":" + concept.id;
      const attemptId = sessionStorage.getItem(key) || crypto.randomUUID();
      sessionStorage.setItem(key, attemptId);
      const draft = await studentApi<{ attempt_id: string }>(
        "profiles/" + profileId + "/analytics/recovery/" + concept.id + "/start",
        "POST",
        { attempt_id: attemptId },
      );
      sessionStorage.removeItem(key);
      router.push("/web-practice/" + draft.attempt_id);
    } catch (e) {
      setError({ id: concept.id, message: e instanceof Error ? e.message : "Unable to open the check." });
      setStarting(null);
    }
  }

  async function sendToPi(concept: RecoveryConcept) {
    setStarting(concept.id);
    setError(null);
    try {
      await studentApi("profiles/" + profileId + "/analytics/recovery/" + concept.id + "/send-to-pi", "POST");
      onRefresh();
    } catch (e) {
      setError({ id: concept.id, message: e instanceof Error ? e.message : "Unable to send the check." });
    } finally {
      setStarting(null);
    }
  }

  const statusLabels = {
    ready: "Ready to check",
    in_progress: "In progress",
    waiting: "Scheduled",
    no_questions: "Awaiting a question",
    recovered: "Recovered",
  };
  const statusOrder = Object.keys(statusLabels);
  const ordered = [...concepts].sort((a, b) => statusOrder.indexOf(a.status) - statusOrder.indexOf(b.status));

  return (
    <section className={styles.recovery} aria-labelledby="recovery-heading">
      <div className={styles.sectionHeader}>
        <div>
          <h2 id="recovery-heading">Verified recovery</h2>
          <p>Revisit confident mistakes with a fresh question after a week.</p>
        </div>
        {concepts.length > 0 && <div className={styles.recoveryProgress}>
          <span><strong>{recovered} of {concepts.length}</strong> concepts recovered</span>
          <progress aria-label="Concepts recovered" value={recovered} max={concepts.length} />
        </div>}
      </div>
      {concepts.length === 0 ? (
        <div className={styles.panel}><p className={styles.quiet}>No confident mistakes to review yet.</p></div>
      ) : (
        <ul className={styles.recoveryCards}>
          {ordered.map((concept) => (
            <li key={concept.id} className={styles.panel}>
              <div className={styles.conceptHeader}>
                <div><h3>{concept.topic}</h3><p>{concept.subject} · {concept.chapter}</p></div>
                <span className={styles.badge} data-status={concept.status}>{statusLabels[concept.status]}</span>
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
              <div className={styles.actions}>
                {concept.can_start && (
                  <button type="button" className="button primary" disabled={starting !== null}
                    onClick={() => void start(concept)}>
                    {starting === concept.id ? "Opening check…" : "Start recovery check"}
                  </button>
                )}
                {concept.can_send_to_pi && (!concept.pi_status || concept.pi_status === "failed") && (
                  <button type="button" className="button secondary" disabled={starting !== null}
                    onClick={() => void sendToPi(concept)}>Send check to Pi</button>
                )}
                {concept.draft_id && <Link className="button primary" href={"/web-practice/" + concept.draft_id}>Resume recovery check</Link>}
                {concept.verified_attempt_id ? (
                  <Link href={"/history/" + concept.verified_attempt_id}>View recovery result</Link>
                ) : (
                  <Link href={"/history/" + concept.mistake_attempt_id + "/confident-mistakes"}>Review confident mistakes</Link>
                )}
              </div>
              {concept.pi_status && concept.pi_status !== "failed" && <p role="status">
                {concept.pi_status === "installed" ? "Recovery check ready on Pi" : "Recovery check waiting for Pi sync"}
              </p>}
              {error?.id === concept.id && (
                <div>
                  <p role="alert">{error.message}</p>
                  <button className="button secondary" type="button" onClick={onRefresh}>Refresh Analytics</button>
                </div>
              )}
              {concept.confidence_history.length > 0 && <details className={styles.timeline}>
                <summary>Confidence history <span>{concept.confidence_history.length}</span></summary>
                <ol>
                  {concept.confidence_history.map((answer) => (
                    <li key={answer.attempt_id + ":" + answer.question_id}>
                      <span data-outcome={answer.is_correct ? "correct" : "wrong"} aria-hidden="true" />
                      <div>
                        <strong>{confidenceLabels[answer.confidence ?? "unrated"]} · {answer.is_correct ? "Correct" : "Wrong"}</strong>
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
    </section>
  );
}
