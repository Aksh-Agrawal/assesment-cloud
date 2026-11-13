"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import type { HistoryAttempt } from "@/lib/practice";
import styles from "./institute-analytics.module.css";
type Institute = { id: string; name: string; role: string };
type Member = { id: string; profile_name: string; exam_context: string; status: string };
type Group = { id: string; name: string; members: string[] };
type Assignment = { id: string; title: string; status: string };
type Result = { profile_name: string; status: string; attempts: HistoryAttempt[] };
type ConfidenceCounts = Record<string, { correct: number; incorrect: number }>;
type AssignmentMetrics = {
  id: string;
  title: string;
  due_at: string | null;
  assigned_students: number;
  completed_students: number;
  completion_rate: number | null;
  attempts: number;
  web_attempts: number;
  device_attempts: number;
  answered: number;
  correct: number;
  incorrect: number;
  skipped: number;
  accuracy: number | null;
  practice_time_ms: number;
  response_time_ms: number;
  average_response_time_ms: number | null;
  confidence: ConfidenceCounts;
};
type InstituteAnalytics = {
  schema_version: number;
  status: "available";
  institute_id: string;
  scope: "assigned_work_only";
  period: "all_time";
  totals: {
    active_students: number;
    assignments: number;
    assigned_work: number;
    completed_work: number;
    completion_rate: number | null;
    attempts: number;
    web_attempts: number;
    device_attempts: number;
    answered: number;
    correct: number;
    incorrect: number;
    skipped: number;
    accuracy: number | null;
    practice_time_ms: number;
    response_time_ms: number;
    average_response_time_ms: number | null;
    confidence: ConfidenceCounts;
  };
  assignments: AssignmentMetrics[];
};

const formatPercent = (value: number | null) => value === null ? "—" : `${Math.round(value * 100)}%`;
const formatDuration = (milliseconds: number) => {
  const minutes = Math.floor(milliseconds / 60_000);
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  return hours ? `${hours}h ${remainingMinutes}m` : `${minutes}m`;
};
const formatAnswerTime = (milliseconds: number | null) => milliseconds === null ? "-" :
  milliseconds < 60_000 ? `${Math.round(milliseconds / 1000)} sec` : formatDuration(milliseconds);

export default function InstitutePortal() {
  const [institutes, setInstitutes] = useState<Institute[]>([]);
  const [id, setId] = useState("");
  const [analytics, setAnalytics] = useState<InstituteAnalytics | null>(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(false);
  const [tab, setTab] = useState("Dashboard");
  const [members, setMembers] = useState<Member[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [packs, setPacks] = useState<{ id: number; title: string; version: number }[]>([]);
  const [results, setResults] = useState<Result[]>([]);
  const [assignmentId, setAssignmentId] = useState("");
  const [detail, setDetail] = useState<HistoryAttempt | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const [platformAdmin, setPlatformAdmin] = useState(false);
  const [revision, setRevision] = useState(0);
  const base = "institutes/" + id;
  useEffect(() => {
    let active = true;
    api<{ role: string }>("auth/me").then(me => {
      if (active) { setSignedIn(true); setPlatformAdmin(me.role === "admin"); }
      return api<Institute[]>("institutes");
    }).then(rows => { if (active) { setInstitutes(rows); setId(old => old || rows[0]?.id || ""); } }).catch(() => {});
    return () => { active = false; };
  }, [revision]);
  useEffect(() => {
    let active = true;
    if (id) Promise.all([api<Member[]>(base + "/members"), api<Group[]>(base + "/groups"),
      api<Assignment[]>(base + "/assignments"), api<typeof packs>(base + "/content")]).then(([m,g,a,p]) => {
      if (active) { setMembers(m); setGroups(g); setAssignments(a); setPacks(p); }
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [id, base, revision]);
  useEffect(() => {
    let active = true;
    if (tab === "Analytics" && id) {
      api<InstituteAnalytics>(base + "/analytics").then(value => {
        if (active) setAnalytics(value);
      }).catch(e => {
        if (active) setError(e.message);
      }).finally(() => { if (active) setAnalyticsLoading(false); });
    }
    return () => { active = false; };
  }, [tab, id, base, revision]);
  async function perform(action: () => Promise<void>) {
    setBusy(true); setError("");
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : "Please retry."); }
    finally { setBusy(false); }
  }
  function form(action: (data: FormData) => Promise<void>) {
    return (e: React.FormEvent<HTMLFormElement>) => { e.preventDefault(); const data = new FormData(e.currentTarget); void perform(() => action(data)); };
  }
  const field = (data: FormData, key: string) => String(data.get(key) || "");
  return <div className="student-site"><header className="student-header"><Link href="/">Assessment</Link><span>Institute teaching</span>
    {signedIn && <button onClick={() => void perform(async () => { await api("auth/logout", "POST"); window.location.reload(); })}>Sign out</button>}</header>
    <main className="student-main"><h1>Institute Workspace</h1>{error && <p role="alert">{error}</p>}
    {!signedIn ? <form onSubmit={form(async data => {
      await api("auth/login", "POST", { email: field(data,"email"), password: field(data,"password") }); setRevision(v => v + 1);
    })}><label>Staff email<input name="email" type="email" required /></label><label>Staff password<input name="password" type="password" required /></label><button disabled={busy}>Staff sign in</button></form> : <>
    <label>Institute<select value={id} onChange={e => { setId(e.target.value); setAnalytics(null); setAnalyticsLoading(Boolean(e.target.value && tab === "Analytics")); setAssignmentId(""); setMembers([]); setGroups([]); setAssignments([]); setResults([]); setDetail(null); setCode(""); }}>
      <option value="">Choose institute</option>{institutes.map(i => <option key={i.id} value={i.id}>{i.name}</option>)}</select></label>
    <nav className="student-nav" aria-label="Institute workspace">{["Dashboard","Students","Groups","Assignments","Results","Analytics","Settings"].map(t => <button key={t} aria-current={tab === t ? "page" : undefined} onClick={() => { setTab(t); setError(""); if (t === "Analytics") { setAnalytics(null); setAnalyticsLoading(Boolean(id)); } }}>{t}</button>)}</nav>
    {tab === "Analytics" && <section aria-labelledby="institute-analytics-title" aria-busy={analyticsLoading}>
      <h2 id="institute-analytics-title">Institute Analytics</h2>
      {!id ? <p>Choose an institute to view assigned assessment progress.</p> : analyticsLoading ?
        <p role="status" className={styles.loading}>Loading institute analytics…</p> :
        analytics?.institute_id !== id ? <div className={styles.panel}>
          <p>Analytics could not be loaded for this institute.</p>
            <button type="button" className="secondary" onClick={() => { setError(""); setAnalyticsLoading(true); setRevision(value => value + 1); }}>Retry Analytics</button>
        </div> : <>
          <p className={styles.scopeNote}>Summary of assigned institute work only. Students’ personal practice remains private.</p>
          <div className={styles.metricGrid} aria-label="Institute overview">
            <article className={styles.metricCard}><h3>Active students</h3><strong>{analytics.totals.active_students}</strong></article>
            <article className={styles.metricCard}><h3>Assigned work</h3><strong>{analytics.totals.completed_work} / {analytics.totals.assigned_work}</strong><span>completed</span></article>
            <article className={styles.metricCard}><h3>Completion</h3><strong>{formatPercent(analytics.totals.completion_rate)}</strong><span>of assigned work</span></article>
            <article className={styles.metricCard}><h3>Overall accuracy</h3><strong>{formatPercent(analytics.totals.accuracy)}</strong><span>{analytics.totals.correct} correct · {analytics.totals.incorrect} incorrect · {analytics.totals.skipped} skipped</span></article>
            <article className={styles.metricCard}><h3>Completed attempts</h3><strong>{analytics.totals.attempts}</strong><span>Web {analytics.totals.web_attempts} · Raspberry Pi {analytics.totals.device_attempts}</span></article>
            <article className={styles.metricCard}><h3>Practice time</h3><strong>{formatDuration(analytics.totals.practice_time_ms)}</strong><span>across assigned attempts</span></article>
            <article className={styles.metricCard}><h3>Average answer time</h3><strong>{formatAnswerTime(analytics.totals.average_response_time_ms)}</strong><span>for answered questions</span></article>
          </div>
          <section className={styles.panel} aria-labelledby="institute-confidence-title">
            <h3 id="institute-confidence-title">Confidence and answers</h3>
            <div className={styles.confidenceGrid}>
              {(["sure", "not_sure", "guessing", "unrated"] as const).map(level => {
                const value = analytics.totals.confidence[level] || { correct: 0, incorrect: 0 };
                const label = { sure: "Sure", not_sure: "Not sure", guessing: "Guessing", unrated: "Unrated" }[level];
                return <div className={styles.confidenceItem} key={level}><strong>{label}</strong><span>{value.correct} correct · {value.incorrect} incorrect</span></div>;
              })}
            </div>
          </section>
          <section aria-labelledby="assignment-progress-title">
            <h3 id="assignment-progress-title">Assignment progress</h3>
            {analytics.assignments.length ? <div className={styles.assignmentList}>
              {analytics.assignments.map(item => <article className={styles.assignmentCard} key={item.id}>
                <h4>{item.title}</h4>
                <p>{item.completed_students} of {item.assigned_students} students completed · {formatPercent(item.completion_rate)}</p>
                <p>Accuracy {formatPercent(item.accuracy)} · {item.attempts} attempts · Web {item.web_attempts} / Pi {item.device_attempts} · Avg answer {formatAnswerTime(item.average_response_time_ms)}</p>
                {item.assigned_students > 0 && <button type="button" className="secondary" onClick={() => { setAssignmentId(item.id); setTab("Results"); }}>View assignment results</button>}
              </article>)}
            </div> : <div className={styles.panel}>
              <p>No active assignments to summarize yet.</p>
              <button type="button" onClick={() => setTab("Assignments")}>Create an assignment</button>
            </div>}
          </section>
        </>}
    </section>}
    {tab === "Dashboard" && <><h2>Institute Dashboard</h2><p>Manage consenting members and assigned work. Personal student practice is private.</p>
      {!institutes.length && <p>No active institute staff membership.</p>}</>}
    {tab === "Settings" && <><h2>Settings</h2>{platformAdmin && <form onSubmit={form(async data => {
      const row = await api<Institute>("institutes", "POST", { name: field(data,"name") }); setId(row.id); setRevision(v => v + 1);
    })}><label>New institute name<input name="name" required /></label><button disabled={busy}>Create institute</button></form>}
      {id && ["owner","admin"].includes(institutes.find(i => i.id === id)?.role || "") && <form onSubmit={form(async data => {
        await api(base + "/staff", "POST", { email: field(data,"email"), role: field(data,"role") }); setError("Staff membership saved.");
      })}><h3>Add existing staff account</h3><label>Staff account email<input name="email" type="email" required /></label><label>Institute role<select name="role"><option value="teacher">Teacher</option><option value="admin">Admin</option></select></label><button disabled={busy}>Add staff membership</button></form>}</>}
    {id && tab === "Students" && <><h2>Students</h2><form onSubmit={form(async data => {
      const value = await api<{code:string}>(base + "/invitations", "POST", {email:field(data,"email"),profile_name:field(data,"profile")}); setCode(value.code);
    })}><label>Student email<input type="email" name="email" required /></label><label>Target profile name<input name="profile" required /></label><button disabled={busy}>Create invitation</button></form>
      {code && <p role="status">Enrollment code: <strong>{code}</strong> — share with the intended student; expires in 24 hours.</p>}
      {members.map(m => <article key={m.id} className="student-link"><h3>{m.profile_name}</h3><p>{m.exam_context} / {m.status}</p><button disabled={busy} onClick={() => {
        if (window.confirm("Remove membership? Personal data and completed evidence are retained.")) void perform(async () => { await api(base + "/members/" + m.id,"DELETE"); setRevision(v => v + 1); });
      }}>Remove membership</button></article>)}</>}
    {id && tab === "Groups" && <><h2>Groups</h2><form onSubmit={form(async data => { await api(base + "/groups","POST",{name:field(data,"name")}); setRevision(v => v + 1); })}>
      <label>Group name<input name="name" required /></label><button disabled={busy}>Create group</button></form>
      <form onSubmit={form(async data => { await api(base + "/groups/" + field(data,"group") + "/members","POST",{membership_id:field(data,"member")}); setRevision(v => v + 1); })}>
        <label>Group<select aria-label="Group" name="group" required>{groups.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
        <label>Student membership<select aria-label="Student membership" name="member" required>{members.map(m => <option key={m.id} value={m.id}>{m.profile_name}</option>)}</select></label><button disabled={busy}>Add to group</button></form>
      {groups.map(g => <p key={g.id}>{g.name} / {g.members.length} members</p>)}</>}
    {id && tab === "Assignments" && <><h2>Assignments</h2><form onSubmit={form(async data => {
      await api(base + "/assignments","POST",{title:field(data,"title"),instructions:field(data,"instructions"),pack_id:Number(field(data,"pack")),
        membership_ids:data.getAll("member"),group_ids:data.getAll("group"),due_at:field(data,"due") ? new Date(field(data,"due")).toISOString() : null}); setRevision(v => v + 1);
    })}><label>Assignment title<input name="title" required /></label><label>Instructions<textarea name="instructions" /></label>
      <label>Published content version<select name="pack" required>{packs.map(p => <option key={p.id} value={p.id}>{p.title} / v{p.version}</option>)}</select></label>
      <fieldset><legend>Students</legend>{members.map(m => <label key={m.id}><input type="checkbox" name="member" value={m.id} />{m.profile_name}</label>)}</fieldset>
      <fieldset><legend>Groups</legend>{groups.map(g => <label key={g.id}><input type="checkbox" name="group" value={g.id} />{g.name}</label>)}</fieldset>
      <label>Due date (optional)<input name="due" type="datetime-local" /></label><button disabled={busy}>Create assignment</button></form>
      {assignments.map(a => <p key={a.id}>{a.title} / {a.status}</p>)}</>}
    {id && tab === "Results" && <><h2>Assignment Results</h2><label>Assignment<select aria-label="Assignment" value={assignmentId} onChange={e => { setAssignmentId(e.target.value); setResults([]); setDetail(null); }}>
      <option value="">Choose assignment</option>{assignments.map(a => <option key={a.id} value={a.id}>{a.title}</option>)}</select></label>
      <button disabled={busy || !assignmentId} onClick={() => void perform(async () => { setResults(await api<Result[]>(base + "/assignments/" + assignmentId + "/results")); setDetail(null); })}>Load assignment results</button>
      {results.map((r,i) => <article className="student-link" key={i}><h3>{r.profile_name}</h3><p>{r.status}</p>{r.attempts.map(a => <p key={a.attempt_id}>{a.source} / {a.result.score} / {a.result.maximum_score} <button onClick={() => void perform(async () => {
        setDetail(await api<HistoryAttempt>(base + "/assignments/" + assignmentId + "/results/" + a.attempt_id));
      })}>View assigned result</button></p>)}</article>)}
      {detail && <article aria-label="Assigned result"><h3>{detail.title}</h3><p>Score: {detail.result.score} / {detail.result.maximum_score}</p>
        {detail.review?.map(q => <div key={q.question_id}><p>{q.question_text}</p><p>Selected: {q.selected_key || "Skipped"} / Correct: {q.correct_key} / Confidence: {q.confidence || "None"}</p>{q.explanation && <p>{q.explanation}</p>}</div>)}</article>}</>}
    </>}
    </main></div>;
}
