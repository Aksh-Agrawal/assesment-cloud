"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { formatRelativeTime } from "@/lib/format";
import type { HistoryAttempt } from "@/lib/practice";
import { deviceConnectionLabel, studentApi, type Pack, type Selection, type StudentAccount, type StudentDevice, type StudyProfile } from "@/lib/student-api";
import StudentProfileForm from "@/components/student-profile-form";
import styles from "./student-home.module.css";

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
  practiceAvailable: boolean;
  historyAvailable: boolean;
};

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
        studentApi<{ items: HistoryAttempt[] }>(path + "/history?limit=3"),
        studentApi<StudentDevice[]>("devices"),
      ]);
      if (!active) return;

      const draft = drafts.status === "fulfilled" ? drafts.value[0] : undefined;
      const pack = selections.status === "fulfilled"
        ? selections.value.find((selection) => selection.status !== "removed" && selection.pack)?.pack ?? undefined
        : undefined;
      const recent = history.status === "fulfilled" ? history.value.items ?? [] : [];
      const practiceAvailable = drafts.status === "fulfilled" && selections.status === "fulfilled";
      const historyAvailable = history.status === "fulfilled";
      let suggestion: Pack | undefined;
      if (!draft && !pack && !recent.length && practiceAvailable && historyAvailable) {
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
        profileId: id, revision, draft, pack, recent, suggestion, practiceAvailable, historyAvailable,
        device: devices.status === "fulfilled" ? devices.value[0] : undefined,
        deviceAvailable: devices.status === "fulfilled",
      });
    }
    void loadWorkspace();
    return () => { active = false; };
  }, [profileId, exam, revision]);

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
  const libraryPath = `/library/${profile.id}`;
  const analyticsPath = `/analytics/${profile.id}`;
  const historyPath = `/history/profile/${profile.id}`;
  return (
    <div className={styles.dashboard}>
      <div className={styles.intro}>
        <h1 ref={welcomeHeading} tabIndex={-1}>Welcome, {account.display_name}.</h1>
        <p><strong>{profile.name}</strong> <span aria-hidden="true">·</span> {profile.exam_context}</p>
      </div>
      {data && (!data.practiceAvailable || !data.historyAvailable || !data.deviceAvailable) && <div className={styles.notice}>
        <p role="alert">Some of your study information could not be loaded.</p>
        <button type="button" className="button secondary" onClick={() => setRevision((value) => value + 1)}>Refresh Home</button>
      </div>}
      <div className={styles.overview}>
        <section className={styles.next} aria-labelledby="next-title" aria-busy={!data}>
          {!data ? <>
            <h2 id="next-title">Getting your study space ready</h2>
            <p role="status" className="visually-hidden">Loading practice and recent results…</p>
            <div className={styles.skeleton} aria-hidden="true"><span /><span /></div>
          </> : data.draft ? <>
            <h2 id="next-title">Pick up where you left off</h2>
            <p><strong>{data.draft.title}</strong> · Question {data.draft.current_index + 1} of {data.draft.question_count}</p>
            <Link className={`button secondary ${styles.heroAction}`} href={`/web-practice/${data.draft.attempt_id}`}>Resume practice <Arrow /></Link>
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
          {actionError?.profileId === profile.id && <p role="alert" className={styles.heroError}>{actionError.message}</p>}
        </section>
        <section className={styles.progress} aria-labelledby="progress-title">
          <h2 id="progress-title">{latest ? "Latest practice score" : "Get to know your confidence"}</h2>
          {latest ? <><div className={styles.score}>{scoreLabel(latest)}</div><p>{latest.title}</p></> :
            <p>After a practice set, Analytics shows where confidence matched accuracy and which concepts to revisit.</p>}
          {latest && <Link className={styles.textLink} href={analyticsPath}>Open Analytics <Arrow /></Link>}
        </section>
      </div>
      {data?.practiceAvailable && data.historyAvailable && !latest && <StudySteps profileReady practiceReady={Boolean(data.draft || data.pack)} complete={false} />}
      <div className={styles.support}>
        <section className={styles.panel} aria-labelledby="recent-title">
          <div className={styles.sectionHeading}>
            <h2 id="recent-title">Recent practice</h2>
            {latest && <Link className={styles.textLink} href={historyPath}>View history <Arrow /></Link>}
          </div>
          {latest ? <ul className={styles.activity}>
            {data.recent.map((attempt) => <li key={attempt.attempt_id}>
              <div><strong>{attempt.title}</strong><p>{attempt.source === "device" ? "Raspberry Pi" : "Web practice"} · {formatRelativeTime(attempt.completed_at)}</p></div>
              <span className={styles.result}>{scoreLabel(attempt)}</span>
              <Link className={styles.textLink} href={`/history/${attempt.attempt_id}`} aria-label={`Review ${attempt.title}`}>Review <Arrow /></Link>
            </li>)}
          </ul> : <p>{!data ? "Loading recent practice…" : data.historyAvailable
            ? "Your results will appear here after your first completed set."
            : "Recent results could not be loaded."}</p>}
          {data && !data.historyAvailable && <Link className={styles.textLink} href={historyPath}>Open History <Arrow /></Link>}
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
