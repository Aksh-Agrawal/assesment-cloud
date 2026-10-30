"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ContinuePractice } from "@/components/student-history";
import { studentApi, type StudentAccount, type StudyProfile } from "@/lib/student-api";
export default function StudentHome({account, onProfileChange}: {account: StudentAccount; onProfileChange?: (id: string) => void}) {
  const [profiles,setProfiles] = useState<StudyProfile[]>([]);
  const [selected,setSelected] = useState("");
  const [error,setError] = useState("");
  useEffect(() => {let active=true;studentApi<StudyProfile[]>("profiles").then(rows => {if(active){const p=rows.filter(p => p.status === "active");setProfiles(p);const saved=localStorage.getItem("study-profile");setSelected(p.find(p => p.id === saved)?.id || p[0]?.id || "");}}).catch(e => {if(active)setError(e.message);});return () => {active=false;};}, []);
  const profile=profiles.find(p => p.id === selected);
  return <section><h1>{profile ? "Home — " + profile.name : "Welcome, " + account.display_name}</h1>
    {error && <p role="alert">{error}</p>}
    <label>Study Profile<select value={selected} onChange={e => {setSelected(e.target.value);localStorage.setItem("study-profile",e.target.value);onProfileChange?.(e.target.value);}}><option value="">Choose Study Profile</option>{profiles.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    <Link href="/profiles">Your Study Profiles</Link>
    {profile && <><ContinuePractice key={profile.id} profileId={profile.id}/><nav>{[["library","Library"],["practice","Practice & Downloads"],["history/profile","History"],["institute","Institute Work"],["analytics","Analytics"]].map(([path,label]) => <p key={path}><Link href={"/"+path+"/"+profile.id}>{label}</Link></p>)}</nav></>}
  </section>;
}
