"use client";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { studentApi, type StudyProfile } from "@/lib/student-api";
import { displayDuration, type HistoryAttempt } from "@/lib/practice";

type Draft = { attempt_id: string; title: string; version: number; current_index: number; question_count: number };
export function ContinuePractice({ profileId }: { profileId: string }) {
  const [drafts, setDrafts] = useState<Draft[] | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    studentApi<Draft[]>("profiles/" + profileId + "/practice").then(rows => {
      if (active) setDrafts(rows);
    }).catch(() => { if (active) setError("Unable to load saved practice."); });
    return () => { active = false; };
  }, [profileId, revision]);
  return <section aria-label="Continue Practice"><h2>Continue Practice</h2>
    {error && <>
      <p role="alert" className="error-banner">{error}</p>
      <button type="button" className="button secondary" onClick={() => {
        setError("");
        setRevision((value) => value + 1);
      }}>Retry saved practice</button>
    </>}
    {!error && !drafts && <HistorySkeleton label="Loading saved practice…" />}
    {drafts?.length === 0 && <p>No unfinished browser practice.</p>}
    {drafts?.map(d => <article key={d.attempt_id} className="student-link"><h3>{d.title}</h3>
      <p>Question {d.current_index + 1} of {d.question_count}</p>
      <Link href={"/web-practice/" + d.attempt_id}>Resume</Link></article>)}
  </section>;
}

function HistorySkeleton({ label }: { label: string }) {
  return <div role="status" className="student-link history-skeleton">
    <span className="visually-hidden">{label}</span>
    <div aria-hidden="true"><span /><span /><span /></div>
  </div>;
}

export default function StudentHistory({ route, profiles, activeProfileId }: {
  route: string[]; profiles: StudyProfile[]; activeProfileId: string;
}) {
  const router = useRouter();
  const attemptId = route[0] && route[0] !== "profile" ? route[0] : "";
  const initialProfileId = route[0] === "profile" ? route[1] : "";
  const profileId = initialProfileId || activeProfileId || profiles[0]?.id || "";
  const [items, setItems] = useState<HistoryAttempt[]>([]);
  const [detail, setDetail] = useState<HistoryAttempt | null>(null);
  const [review, setReview] = useState<"none" | "all" | "wrong" | "confident">(
    route[1] === "confident-mistakes" ? "confident" : "none",
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [offset, setOffset] = useState(0);
  const [next, setNext] = useState<number | null>(null);
  const [source, setSource] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    async function load() {
      setBusy(true); setError("");
      try {
        if (attemptId) {
          const result = await studentApi<HistoryAttempt>("history/" + attemptId);
          if (active) setDetail(result);
        } else if (profileId) {
          const query = new URLSearchParams({ offset: String(offset), limit: "50" });
          if (source) query.set("source", source);
          const result = await studentApi<{ items: HistoryAttempt[]; next_offset: number | null }>("profiles/" + profileId + "/history?" + query);
          if (active) { setItems(result.items); setNext(result.next_offset); }
        }
      } catch (e) { if (active) { setDetail(null); setItems([]); setNext(null); setError(e instanceof Error ? e.message : "Unable to load history."); } }
      finally { if (active) setBusy(false); }
    }
    void load();
    return () => { active = false; };
  }, [attemptId, profileId, offset, source, revision]);
  const reviewed = detail?.review?.filter(q =>
    (review !== "wrong" && review !== "confident") ||
    (q.is_correct === false && (review !== "confident" || q.confidence === "sure")),
  );
  if (attemptId) return <section className="practice-result">
    <h1>Attempt Result</h1>{error && <p role="alert" className="error-banner">{error}</p>}{busy && <HistorySkeleton label="Loading result…" />}
    {detail && <><h2>{detail.title}</h2><p>{detail.study_profile_name || "Study profile name unavailable"} · {detail.content_origin === "student_created" ? "Student-created content" : "Published content"}</p><p>{detail.institute_assignment_id ? "Institute Assignment / " + detail.institute_name + " / " + detail.assignment_title : "Personal Practice"}</p>
      <p>{detail.source === "web" ? "Web" : "Raspberry Pi"} · {new Date(detail.completed_at).toLocaleString()}</p>
      <dl className="result-grid">
        <div><dt>Score</dt><dd>{detail.result.score}</dd></div>
        <div><dt>Maximum score</dt><dd>{detail.result.maximum_score ?? "Not available"}</dd></div>
        <div><dt>Correct</dt><dd>{detail.result.correct}</dd></div>
        <div><dt>Wrong</dt><dd>{detail.result.wrong}</dd></div>
        <div><dt>Skipped</dt><dd>{detail.result.skipped}</dd></div>
        <div><dt>Accuracy</dt><dd>{(detail.result.accuracy * 100).toFixed(1)}%</dd></div>
        <div><dt>Duration</dt><dd>{displayDuration(detail.result.duration_ms)}</dd></div>
      </dl>
      <h3>Confidence breakdown</h3><table><thead><tr><th>Confidence</th><th>Answered</th><th>Correct</th><th>Wrong</th></tr></thead>
        <tbody>{Object.entries(detail.result.confidence).map(([label, count]) => <tr key={label}>
          <td>{label.replace("_", " ")}</td><td>{count.total}</td><td>{count.correct}</td><td>{count.wrong}</td></tr>)}</tbody></table>
      <div className="practice-actions"><button type="button" className="button primary" onClick={() => setReview("all")}>Review All</button>
        <button type="button" className="button secondary" onClick={() => setReview("wrong")}>Review Wrong</button>
        <Link href={"/history/profile/" + detail.study_profile_id}>Done / History</Link>
        <Link href={"/analytics/" + detail.study_profile_id}>View Analytics</Link></div>
      {review !== "none" && <section aria-label="Answer review"><h2>{review === "confident" ? "Confident mistakes" : review === "wrong" ? "Review Wrong" : "Review All"}</h2>
        {reviewed?.map((q, i) => <article key={q.question_id} className="student-link">
          <h3 className="practice-question">{i + 1}. {q.question_text || "Question text unavailable for this retained device result."}</h3>
          {q.figure_url && <Image src={q.figure_url} alt="Figures and notation for this question"
            width={720} height={480} unoptimized className="question-figure" />}
          {q.options.map(option => <p key={option.key}>{option.key}. {option.text}</p>)}
          <p>Selected answer: {q.selected_key || "Skipped"}</p><p>Correct answer: {q.correct_key || "Not available"}</p>
          <p>Confidence: {q.confidence?.replace("_", " ") || "No answer"}</p>
          <p>{q.is_correct === true ? "Correct" : q.is_correct === false ? "Wrong" : "Skipped"}</p>
          {q.marked_review && <p>Marked for review</p>}{q.explanation && <p>Explanation: {q.explanation}</p>}
          {q.solution_figure_url && <Image src={q.solution_figure_url} alt="Figures and notation for the solution"
            width={720} height={480} unoptimized className="question-figure" />}
        </article>)}
        {review === "wrong" && !reviewed?.length && <p>No wrong answers.</p>}
        {review === "confident" && !reviewed?.length && <p>No confident mistakes.</p>}
      </section>}
    </>}
    {error && <button type="button" className="button secondary" onClick={() => setRevision(v => v + 1)}>Retry history</button>}
  </section>;
  return <section className="student-history"><h1>History</h1>
    {profileId ? <>
    <div className="history-filters">
    <label>History study profile<select value={profileId} onChange={e => router.push("/history/profile/" + e.target.value)}>
      {profiles.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    <label>Source<select value={source} onChange={e => { setSource(e.target.value); setOffset(0); }}><option value="">All sources</option><option value="web">Web</option><option value="device">Raspberry Pi</option></select></label>
    <button type="button" className="button secondary" disabled={busy} onClick={() => setRevision(v => v + 1)}>{error ? "Retry history" : "Refresh History"}</button>
    <Link className="button secondary" href={"/analytics/" + profileId}>Analytics</Link>
    </div>
    {error && <p role="alert" className="error-banner">{error}</p>}{busy && <HistorySkeleton label="Loading history…" />}
    {profileId && !error && <ContinuePractice key={profileId + revision} profileId={profileId} />}
    {!busy && !error && !items.length && <div className="empty-state">
      <p>{source ? "No attempts from this source." : "No completed attempts for this profile."}</p>
      {source ? <button type="button" className="button secondary" onClick={() => { setSource(""); setOffset(0); }}>Show all sources</button>
        : profiles.some((profile) => profile.id === profileId && profile.status === "active") && <Link className="button primary" href={"/practice/" + profileId}>Open Practice</Link>}
    </div>}
    {!busy && <div className="student-profiles">{items.map(item => <article key={item.attempt_id} className="history-card">
      <div className="history-card-header">
        <h2>{item.title}</h2>
        <span className="badge badge-meta">{item.source === "web" ? "Web" : "Raspberry Pi"} / {item.source === "web" ? "Completed" : "Synced"}</span>
      </div>
      <p>{item.institute_assignment_id ? "Institute Assignment / " + item.institute_name + " / " + item.assignment_title : "Personal Practice"}</p>
      <div className="history-card-result">
        <div><p>Score</p><strong>{item.result.score}{item.result.maximum_score !== null ? " / " + item.result.maximum_score : ""}</strong></div>
        <Link className="button secondary" href={"/history/" + item.attempt_id}>View result</Link>
      </div>
      <time dateTime={item.completed_at}>{new Date(item.completed_at).toLocaleString()}</time>
    </article>)}</div>}
    {!error && (offset > 0 || next !== null) && <div className="paging-actions" role="group" aria-label="History pages">
      <button type="button" className="button secondary" data-paging-icon="previous" aria-label="Previous history page"
        disabled={busy || offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>
        <span className="paging-label">Previous history page</span>
      </button>
      <button type="button" className="button secondary" data-paging-icon="next" aria-label="Next history page"
        disabled={busy || next === null} onClick={() => setOffset(next || 0)}>
        <span className="paging-label">Next history page</span>
      </button>
    </div>}
    </> : <div className="empty-state">
      <p>Create a study profile to keep track of your practice results.</p>
      <Link href="/profiles" className="button primary">Create a study profile</Link>
    </div>}
  </section>;
}
