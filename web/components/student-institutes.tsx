"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { studentApi, type StudyProfile } from "@/lib/student-api";
type Membership = { id: string; institute_name: string; study_profile_id: string; status: string };
type Work = { assignment_id: string; institute_name: string; title: string; instructions: string; due_at: string | null; set_id: string; version: number; attempts: string[] };
type Preview = { institute_name: string; profile_name: string; request: string };
export default function StudentInstitutes({ initialProfileId }: { initialProfileId?: string } = {}) {
  const router = useRouter();
  const [members, setMembers] = useState<Membership[]>([]);
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [profileId, setProfileId] = useState(initialProfileId || "");
  const [work, setWork] = useState<Work[]>([]);
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    Promise.all([studentApi<Membership[]>("institutes"), studentApi<StudyProfile[]>("profiles")])
      .then(([m, p]) => { if (active) { setMembers(m); setProfiles(p); const saved = typeof localStorage === "undefined" ? null : localStorage.getItem("study-profile"); setProfileId(old => old || p.find(row => row.id === saved)?.id || p.find(row => row.status === "active")?.id || ""); } })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [revision]);
  useEffect(() => {
    let active = true;
    if (profileId) studentApi<Work[]>("profiles/" + profileId + "/institute-work").then(rows => {
      if (active) setWork(rows);
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [profileId, revision]);
  async function perform(action: () => Promise<void>) {
    setBusy(true); setError("");
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : "Please retry."); }
    finally { setBusy(false); }
  }
  return <section className="student-institute"><h1>Institute</h1>
    <p>Institute membership is optional. Your personal library, profiles and practice stay yours.</p>
    {error && <p role="alert">{error}</p>}
    {!members.some(m => m.status === "active") && <p>You’re not connected to an institute.</p>}
    <section className="institute-join" aria-labelledby="join-institute-heading">
    <h2 id="join-institute-heading">Join Institute</h2>
    <form onSubmit={e => { e.preventDefault(); void perform(async () => {
      setPreview(await studentApi<Preview>("institute-invitations/preview", "POST", { code }));
    }); }}><label>Enrollment code<input value={code} onChange={e => { setCode(e.target.value); setPreview(null); }} required /></label>
      <button disabled={busy}>Review invitation</button></form>
    {preview && <article className="student-link"><h3>{preview.institute_name}</h3><p>Profile: {preview.profile_name}</p>
      <p>{preview.request}. Teachers can see results for institute assignments; your unrelated personal practice remains private.</p>
      <button disabled={busy} onClick={() => void perform(async () => {
        await studentApi("institute-invitations/accept", "POST", { code }); setPreview(null); setCode(""); setRevision(v => v + 1);
      })}>Accept membership</button>{" "}
      <button disabled={busy} onClick={() => { setPreview(null); setCode(""); }}>Cancel</button>{" "}
      <button disabled={busy} onClick={() => void perform(async () => {
        await studentApi("institute-invitations/reject", "POST", { code }); setPreview(null); setCode(""); setRevision(v => v + 1);
      })}>Reject invitation</button></article>}
    </section>
    <h2>Memberships</h2>{members.map(m => <article key={m.id} className="student-link"><h3>{m.institute_name}</h3>
      <p>{profiles.find(p => p.id === m.study_profile_id)?.name} / {m.status}</p>
      {m.status === "active" && <button disabled={busy} onClick={() => {
        if (window.confirm("Leave this institute? New institute work and teacher access will stop. Your history is retained.")) void perform(async () => {
          await studentApi("institutes/" + m.id, "DELETE"); setRevision(v => v + 1);
        });
      }}>Leave institute</button>}</article>)}
    <h2>Institute Work</h2><label>Institute study profile<select value={profileId} onChange={e => { setProfileId(e.target.value); setWork([]); router.push(e.target.value ? "/institutes/" + e.target.value : "/institutes"); }}>
      <option value="">Choose profile</option>{profiles.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    {!work.length && <p>No available institute assignments for this profile.</p>}
    {work.map(w => <article key={w.assignment_id} className="student-link"><h3>{w.title}</h3><p>{w.institute_name}</p>
      <p>{w.instructions}</p><p>Due: {w.due_at ? new Date(w.due_at).toLocaleString() : "No due date"}</p>
      <p>{w.attempts.length ? "Completed" : "Not started"}</p>
      <Link className="button primary" href={"/web-practice/setup/" + profileId + "/" + w.set_id + "/" + w.assignment_id}>Start assignment</Link>
      {w.attempts.map(id => <p key={id}><Link href={"/history/" + id}>View assignment result</Link></p>)}
      <p>Linked Raspberry Pi profiles receive this work through Institute Work refresh.</p></article>)}
  </section>;
}
