"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import type { HistoryAttempt } from "@/lib/practice";
type Institute = { id: string; name: string; role: string };
type Member = { id: string; profile_name: string; exam_context: string; status: string };
type Group = { id: string; name: string; members: string[] };
type Assignment = { id: string; title: string; status: string };
type Result = { profile_name: string; status: string; attempts: HistoryAttempt[] };
export default function InstitutePortal() {
  const [institutes, setInstitutes] = useState<Institute[]>([]);
  const [id, setId] = useState("");
  const [analyticsScope, setAnalyticsScope] = useState("");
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
    if (tab === "Analytics" && id) api<{ institute_id: string }>(base + "/analytics").then(value => {
      if (active) setAnalyticsScope(value.institute_id);
    }).catch(e => { if (active) { setAnalyticsScope(""); setError(e.message); } });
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
    <label>Institute<select value={id} onChange={e => { setId(e.target.value); setAnalyticsScope(""); setAssignmentId(""); setMembers([]); setGroups([]); setAssignments([]); setResults([]); setDetail(null); setCode(""); }}>
      <option value="">Choose institute</option>{institutes.map(i => <option key={i.id} value={i.id}>{i.name}</option>)}</select></label>
    <nav className="student-nav">{["Dashboard","Students","Groups","Assignments","Results","Analytics","Settings"].map(t => <button key={t} onClick={() => { setTab(t); setError(""); }}>{t}</button>)}</nav>
    {tab === "Analytics" && <><h2>Institute Analytics</h2>
      {!id ? <p>Choose an institute.</p> : analyticsScope === id && <>
        <p>{institutes.find(i => i.id === id)?.name}</p><p>Analytics for authorized institute activity will appear here.</p>
        <p>Detailed metrics have not yet been enabled. Future visibility is restricted to authorized memberships, study profiles and assigned work. Personal practice remains private.</p>
        <button onClick={() => setTab("Assignments")}>View Assignments</button><button onClick={() => setTab("Results")}>View Results</button>
      </>}</>}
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
