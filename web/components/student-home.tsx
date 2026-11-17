"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { formatRelativeTime } from "@/lib/format";
import type { HistoryAttempt } from "@/lib/practice";
import { deviceConnectionLabel, studentApi, type Pack, type Selection, type StudentAccount, type StudentDevice, type StudyProfile } from "@/lib/student-api";
import StudentProfileForm from "@/components/student-profile-form";
import { RecoveryActions, type CheckTarget } from "./recovery-actions";
import type { RecoveryConcept } from "./student-recovery";
import type { RetentionTopic } from "./student-retention";
import styles from "./student-home.module.css";

const HISTORY_LIMIT = 10;

type Draft = { attempt_id: string; title: string; current_index: number; question_count: number };
type Workspace = {
  profileId: string;
  revision: number;
  draft?: Draft;
  pack?: Pack;
  suggestion?: Pack;
  recent: HistoryAttempt[];
  device?: StudentDevice;
  deviceAvailable: boolean;
  error?: string;
};
type Reviews = { recovery: RecoveryConcept[]; retention?: RetentionTopic[] };

function canOpenCheck(target: CheckTarget) {
  return Boolean(target.stage && (target.can_start || target.draft_id || target.pi_status));
}

function recoveryReason(concept: RecoveryConcept) {
  const count = concept.recommendation?.priority_factors?.distinct_confident_mistakes ?? 0;
  if (count > 0) return `You marked ${count} ${count === 1 ? "answer" : "answers"} Sure and missed ${count === 1 ? "it" : "them"}.`;
  return "You missed a question on this topic.";
}

function examKeyword(context: string) {
  if (/\b(IAT|IISER)\b/i.test(context)) return "IAT";
  if (/\bJEE\b/i.test(context)) return "JEE Main";
  if (/\bNEET\b/i.test(context)) return "NEET";
  return context.trim();
}

function scoreLabel(attempt: HistoryAttempt) {
  const { score, maximum_score } = attempt.result;
  return maximum_score == null ? String(score) : `${score} / ${maximum_score}`;
}

function Arrow() {
  return <span aria-hidden="true">→</span>;
}

function PracticeBreakdown({ attempts }: { attempts: HistoryAttempt[] }) {
  const [showRecent, setShowRecent] = useState(false);
  const results = showRecent ? attempts : attempts.slice(0, 1);
  const counts = results.reduce((totals, { result }) => ({
    correct: totals.correct + result.correct,
    wrong: totals.wrong + result.wrong,
    skipped: totals.skipped + result.skipped,
  }), { correct: 0, wrong: 0, skipped: 0 });
  const total = counts.correct + counts.wrong + counts.skipped;
  const correctEnd = total ? 100 * counts.correct / total : 0;
  const wrongEnd = total ? 100 * (counts.correct + counts.wrong) / total : 0;

  return <>
    {attempts.length > 1 && <div className={styles.switcher} role="group" aria-label="Answer breakdown range">
      <button type="button" className="tab-chip" aria-pressed={!showRecent} onClick={() => setShowRecent(false)}>Latest attempt</button>
      <button type="button" className="tab-chip" aria-pressed={showRecent} onClick={() => setShowRecent(true)}>Last {attempts.length} attempts</button>
    </div>}
    <div className={styles.breakdown} aria-live="polite" aria-atomic="true">
      <div className={styles.chart} style={{
        backgroundImage: total ? `conic-gradient(var(--correct) 0% ${correctEnd}%, var(--wrong) ${correctEnd}% ${wrongEnd}%, var(--skipped) ${wrongEnd}% 100%)` : undefined,
      }}>
        <span><strong>{total}</strong>Questions</span>
      </div>
      <dl className={styles.legend}>
        <div data-outcome="correct"><dt>Correct</dt><dd>{counts.correct}</dd></div>
        <div data-outcome="wrong"><dt>Incorrect</dt><dd>{counts.wrong}</dd></div>
        <div data-outcome="skipped"><dt>Skipped</dt><dd>{counts.skipped}</dd></div>
      </dl>
    </div>
    {!showRecent && <p className={styles.latestScore}><strong>{scoreLabel(attempts[0])}</strong> · {attempts[0].title}</p>}
  </>;
}

function PracticeActivity({ attempts, historyPath }: { attempts: HistoryAttempt[]; historyPath: string }) {
  const [showBests, setShowBests] = useState(false);
  const rows = (showBests
    ? [...attempts].sort((a, b) => b.result.accuracy - a.result.accuracy)
    : attempts).slice(0, 3);

  return <>
    <div className={styles.switcher} role="group" aria-label="Practice history view">
      <button type="button" className="tab-chip" aria-pressed={!showBests} onClick={() => setShowBests(false)}>Latest</button>
      <button type="button" className="tab-chip" aria-pressed={showBests} onClick={() => setShowBests(true)}>Personal bests</button>
    </div>
    <div aria-live="polite">
      {showBests && <p className={styles.rankingHint}>Highest accuracy across your last {attempts.length} {attempts.length === 1 ? "attempt" : "attempts"}.</p>}
      <ol className={styles.activity}>
        {rows.map((attempt, index) => <li key={attempt.attempt_id}>
          <div className={styles.attempt}>
            {showBests && <span className={styles.rank} aria-label={`Rank ${index + 1}`}>{index + 1}</span>}
            <div>
              <strong>{attempt.title}</strong>
              <p>{attempt.source === "device" ? "Raspberry Pi" : "Web practice"} · {formatRelativeTime(attempt.completed_at)}</p>
            </div>
          </div>
          <span className={styles.result}>{showBests ? `${(attempt.result.accuracy * 100).toFixed(1)}%` : scoreLabel(attempt)}</span>
          <Link className={styles.textLink} href={`/history/${attempt.attempt_id}`} aria-label={`Review ${attempt.title}`}>Review <Arrow /></Link>
        </li>)}
      </ol>
    </div>
    <Link className={styles.textLink} href={historyPath}>View history <Arrow /></Link>
  </>;
}

function StudySteps({ profileReady, practiceReady, complete }: {
  profileReady: boolean; practiceReady: boolean; complete: boolean;
}) {
  const steps = [
    { title: "Set up a study profile", text: "Keep practice and results together for the exam you’re preparing for.", done: profileReady },
    { title: "Choose a practice set", text: "As you answer, mark your confidence as Sure, Not Sure, or Guess.", done: practiceReady },
    { title: "Review your progress", text: "See your score, what you got right, and where your confidence matched your results.", done: complete },
  ];
  const current = steps.findIndex((step) => !step.done);
  return (
    <section className={styles.guide} aria-labelledby="study-steps">
      <div className={styles.sectionHeading}>
        <h2 id="study-steps">Your first study session</h2>
        <span>{steps.filter((step) => step.done).length} of 3 steps done</span>
      </div>
      <ol className={styles.steps}>
        {steps.map((step, index) => (
          <li key={step.title} aria-current={index === current ? "step" : undefined}>
            <span className={styles.stepNumber} data-done={step.done} aria-hidden="true">{step.done ? "✓" : `0${index + 1}`}</span>
            <div>
              <h3>{step.title}{step.done && <span className="visually-hidden"> (completed)</span>}</h3>
              <p>{step.text}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

export default function StudentHome({ account, profile, hasArchivedProfiles, onProfileCreated }: {
  account: StudentAccount;
  profile?: StudyProfile;
  hasArchivedProfiles: boolean;
  onProfileCreated: (profile: StudyProfile) => void;
}) {
  const router = useRouter();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [revision, setRevision] = useState(0);
  const [reviewRevision, setReviewRevision] = useState(0);
  const [review, setReview] = useState<{ profileId: string; revision: number; data?: Reviews }>();
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<{ message: string; profileId?: string }>();
  const welcomeHeading = useRef<HTMLHeadingElement>(null);
  const justCreated = useRef(false);
  const currentProfileId = useRef(profile?.id);
  const profileId = profile?.id;
  const exam = profile?.exam_context;

  useEffect(() => {
    currentProfileId.current = profileId;
    if (!profileId) return;
    const id = profileId;
    if (justCreated.current) {
      welcomeHeading.current?.focus();
      justCreated.current = false;
    }
    let active = true;
    async function loadWorkspace() {
      const path = "profiles/" + id;
      const [drafts, selections, history, devices] = await Promise.allSettled([
        studentApi<Draft[]>(path + "/practice"),
        studentApi<Selection[]>(path + "/library"),
        studentApi<{ items: HistoryAttempt[] }>(path + "/history?limit=" + HISTORY_LIMIT),
        studentApi<StudentDevice[]>("devices"),
      ]);
      if (!active) return;

      const draft = drafts.status === "fulfilled" ? drafts.value[0] : undefined;
      const pack = selections.status === "fulfilled"
        ? selections.value.find((selection) => selection.status !== "removed" &&
          !selection.set_id.startsWith("recovery-pi-") && selection.pack)?.pack ?? undefined
        : undefined;
      const recent = history.status === "fulfilled" ? history.value.items ?? [] : [];
      const error = [drafts, selections, history].some((result) => result.status === "rejected")
        ? "Some of your study information could not be loaded." : undefined;
      let suggestion: Pack | undefined;
      if (!draft && !pack && !recent.length && !error) {
        const search = examKeyword(exam ?? "");
        const params = new URLSearchParams({ profile_id: id, limit: "5" });
        try {
          if (search) params.set("search", search);
          let { items } = await studentApi<{ items: Pack[] }>("library?" + params);
          if (!items.length && search) {
            params.delete("search");
            ({ items } = await studentApi<{ items: Pack[] }>("library?" + params));
          }
          suggestion = items.find((item) => !item.is_sample) ?? items[0];
        } catch {
          // The Library link remains available when a suggestion cannot be loaded.
        }
      }
      if (active) setWorkspace({
        profileId: id, revision, draft, pack, recent, suggestion, error,
        device: devices.status === "fulfilled" ? devices.value[0] : undefined,
        deviceAvailable: devices.status === "fulfilled",
      });
    }
    void loadWorkspace();
    return () => { active = false; };
  }, [profileId, exam, revision]);

  useEffect(() => {
    if (!profileId) return;
    const id = profileId;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function loadReviews() {
      try {
        const data = await studentApi<Reviews>(`profiles/${id}/analytics`);
        if (!active) return;
        setReview({ profileId: id, revision: reviewRevision, data });
        if ([...data.recovery, ...(data.retention ?? [])].some(({ pi_status }) =>
          pi_status && pi_status !== "installed" && pi_status !== "failed")) {
          timer = setTimeout(loadReviews, 10000);
        }
      } catch {
        if (active) setReview({ profileId: id, revision: reviewRevision });
      }
    }
    void loadReviews();
    return () => { active = false; clearTimeout(timer); };
  }, [profileId, reviewRevision]);

  async function createProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    const name = String(data.get("name") ?? "").trim();
    const examContext = String(data.get("exam_context") ?? "").trim();
    if (!name || !examContext) {
      setActionError({ message: "Enter a profile name and choose an available study stream." });
      return;
    }
    setBusy(true);
    setActionError(undefined);
    try {
      const saved = await studentApi<StudyProfile>("profiles", "POST", {
        name, exam_context: examContext,
      });
      justCreated.current = true;
      onProfileCreated(saved);
    } catch (error) {
      setActionError({ message: error instanceof Error ? error.message : "Could not create your profile. Try again." });
    } finally {
      setBusy(false);
    }
  }

  async function startSuggested(pack: Pack, id: string) {
    if (busy) return;
    setBusy(true);
    setActionError(undefined);
    try {
      await studentApi("profiles/" + id + "/library", "POST", { set_id: pack.set_id });
      if (currentProfileId.current === id) router.push(`/web-practice/setup/${id}/${encodeURIComponent(pack.set_id)}`);
    } catch (error) {
      setActionError({ profileId: id, message: error instanceof Error ? error.message : "Could not open this set. Try again." });
    } finally {
      setBusy(false);
    }
  }

  if (!profile) return (
    <div className={styles.dashboard}>
      <div className={styles.onboarding}>
        <section className={styles.welcome} aria-labelledby="welcome-title">
          <h1 id="welcome-title">Welcome, {account.display_name}.</h1>
          <p>Build a practice routine that shows what you know and where you’re still guessing.</p>
          <div className={styles.confidencePreview}>
            <span>HOW SURE ARE YOU?</span>
            <ul aria-label="Confidence choices">
              <li>Sure</li><li>Not sure</li><li>Guess</li>
            </ul>
          </div>
        </section>
        <section className={styles.setup} aria-labelledby="setup-title">
          <h2 id="setup-title">Create your study profile</h2>
          <p>Choose an available stream to keep your practice and results together.</p>
          <StudentProfileForm className={styles.form} busy={busy} onSubmit={createProfile}
            error={actionError?.message} arrow />
          {hasArchivedProfiles && <Link className={styles.textLink} href="/profiles">View archived profiles <Arrow /></Link>}
        </section>
      </div>
      <StudySteps profileReady={false} practiceReady={false} complete={false} />
    </div>
  );

  const data = workspace?.profileId === profile.id && workspace.revision === revision ? workspace : null;
  const latest = data?.recent[0];
  const nextPack = data?.pack ?? data?.suggestion;
  const device = data?.device;
  const draft = data?.draft;
  const reviews = review?.profileId === profile.id && review.revision === reviewRevision ? review : null;
  const dueReview = reviews?.data?.retention?.filter(topic => topic.status === "due" && canOpenCheck(topic))
    .sort((a, b) => Date.parse(a.due_at ?? "") - Date.parse(b.due_at ?? ""))[0];
  const recovery = reviews?.data?.recovery.filter(concept => !concept.verified_attempt_id && concept.status !== "dismissed") ?? [];
  const followUp = recovery.find(canOpenCheck);
  const missed = recovery[0];
  const missedQuestion = missed?.confidence_history.find(answer =>
    answer.attempt_id === missed.mistake_attempt_id && answer.is_correct === false);
  const refreshReviews = () => setReviewRevision(current => current + 1);
  const libraryPath = `/library/${profile.id}`;
  const analyticsPath = `/analytics/${profile.id}`;
  const historyPath = `/history/profile/${profile.id}`;
  return (
    <div className={styles.dashboard}>
      <div className={styles.intro}>
        <h1 ref={welcomeHeading} tabIndex={-1}>Welcome, {account.display_name}.</h1>
        <p><strong>{profile.name}</strong> <span aria-hidden="true">·</span> {profile.exam_context}</p>
      </div>
      {data?.error && <div className={styles.notice}>
        <p role="alert">{data.error}</p>
        <button type="button" className="button secondary" onClick={() => setRevision(revision + 1)}>Refresh Home</button>
      </div>}
      <div className={styles.overview}>
        <section className={styles.next} aria-labelledby="next-title" aria-busy={!data || !reviews}>
          {!data || !reviews ? <>
            <h2 id="next-title">Getting your study space ready</h2>
            <p role="status">Loading your next study action…</p>
          </> : dueReview ? <>
            <h2 id="next-title">Review due · {dueReview.topic}</h2>
            <p>Try a fresh question to see what you remember from your recovery check.</p>
            <RecoveryActions key={dueReview.stage} profileId={profile.id} target={dueReview}
              onRefresh={refreshReviews} refreshLabel="Refresh next action" />
          </> : followUp ? <>
            <h2 id="next-title">Revisit {followUp.topic}</h2>
            <p>{recoveryReason(followUp)} Try a fresh question to check your understanding.</p>
            <RecoveryActions key={followUp.stage} profileId={profile.id} target={followUp}
              onRefresh={refreshReviews} kind="recovery" refreshLabel="Refresh next action" />
          </> : draft ? <>
            <h2 id="next-title">Pick up where you left off</h2>
            <p><strong>{draft.title}</strong> · Question {draft.current_index + 1} of {draft.question_count}</p>
            {draft.question_count > 0 && <progress className={styles.draftProgress} value={draft.current_index + 1}
              max={draft.question_count} aria-label="Current question in practice" />}
            <Link className={`button secondary ${styles.heroAction}`} href={`/web-practice/${draft.attempt_id}`}>Resume practice <Arrow /></Link>
          </> : missed ? <>
            <h2 id="next-title">Review your {missed.topic} mistake</h2>
            <p>{recoveryReason(missed)} Revisit the explanation before your next check.</p>
            <Link className={`button secondary ${styles.heroAction}`} href={`/history/${missed.mistake_attempt_id}${
              missedQuestion ? `/question/${encodeURIComponent(missedQuestion.question_id)}` : ""}`}>
              {missedQuestion ? "Review answer" : "Review attempt"} <Arrow />
            </Link>
          </> : nextPack ? <>
            <h2 id="next-title">{data.pack ? "Ready for practice" : "Try your first practice set"}</h2>
            <p><strong>{nextPack.title}</strong> · {nextPack.question_count} questions</p>
            <div className={styles.actions}>
              {data.pack ? <Link className={`button secondary ${styles.heroAction}`} href={`/web-practice/setup/${profile.id}/${encodeURIComponent(nextPack.set_id)}`}>
                Start practice <Arrow />
              </Link> : <button className={`button secondary ${styles.heroAction}`} type="button" disabled={busy} onClick={() => void startSuggested(nextPack, profile.id)}>
                {busy ? "Opening practice…" : "Start practice"} <Arrow />
              </button>}
              <Link className={styles.heroLink} href={libraryPath}>Browse other sets</Link>
            </div>
          </> : <>
            <h2 id="next-title">Choose a practice set</h2>
            <p>Find a subject in the Library, then add a set to Practice when you’re ready.</p>
            <Link className={`button secondary ${styles.heroAction}`} href={libraryPath}>Browse Library <Arrow /></Link>
          </>}
          {reviews && !reviews.data && <div className={styles.reviewError}>
            <p role="alert">Couldn’t load recommended checks.</p>
            <button className={`button secondary ${styles.heroLink}`} type="button" onClick={refreshReviews}>Retry checks</button>
          </div>}
          {actionError?.profileId === profile.id && <p role="alert" className={styles.heroError}>{actionError.message}</p>}
        </section>
        <section className={styles.progress} aria-labelledby="progress-title" aria-busy={!data}>
          <h2 id="progress-title">{latest ? "Answer breakdown" : "Practice progress"}</h2>
          {latest ? <PracticeBreakdown key={profile.id} attempts={data.recent} /> : !data
            ? <div className={styles.chartPlaceholder} aria-hidden="true" />
            : <p>{data.error ? "Refresh Home to load your recent results." : "Finish a practice set to see how many questions you got right, missed, or skipped."}</p>}
          {latest && <Link className={styles.textLink} href={analyticsPath}>Open Analytics <Arrow /></Link>}
        </section>
      </div>
      {data && !data.error && !latest && <StudySteps profileReady practiceReady={Boolean(data.draft || data.pack)} complete={false} />}
      <div className={styles.support}>
        <section className={styles.panel} aria-labelledby="recent-title">
          <h2 id="recent-title">Recent practice</h2>
          {latest ? <PracticeActivity key={profile.id} attempts={data.recent} historyPath={historyPath} />
            : <p>{data?.error ? "Open History to check your saved results." : data ? "Your results will appear here after your first completed set." : "Loading recent practice…"}</p>}
          {data?.error && !latest && <Link className={styles.textLink} href={historyPath}>Open History <Arrow /></Link>}
        </section>
        <section className={styles.panel} aria-labelledby="device-title">
          <h2 id="device-title">Raspberry Pi</h2>
          {device ? <>
            <span className={styles.deviceStatus} data-online={device.connection_state === "connected" && device.online}>
              {deviceConnectionLabel(device)}
            </span>
            <p><strong>{device.name}</strong>{device.last_seen_at && ` · Last seen ${formatRelativeTime(device.last_seen_at).toLowerCase()}`}</p>
          </> : <p>{!data ? "Checking for a connected Raspberry Pi." : !data.deviceAvailable
            ? "Device status is temporarily unavailable."
            : "Pair a Raspberry Pi to download sets and practice offline. You can start in your browser right away."}</p>}
          <Link className={styles.textLink} href="/account">{device ? "Manage device" : "Account & Devices"} <Arrow /></Link>
        </section>
      </div>
    </div>
  );
}
