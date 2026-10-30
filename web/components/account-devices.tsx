"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { studentApi, type StudentAccount, type StudyProfile } from "@/lib/student-api";
type Device = { id: string; name: string; status: string; connection_state: string; last_seen_at: string | null; software_version: string | null; downloaded_sets: number | null; pending_attempts: number | null; last_heartbeat_at: string | null; sync_health: string | null; online: boolean };
export default function AccountDevices({ account }: { account: StudentAccount }) {
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [devices, setDevices] = useState<Device[]>([]);
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function load() { const [p, d] = await Promise.all([studentApi<StudyProfile[]>("profiles"), studentApi<Device[]>("devices")]); setProfiles(p); setDevices(d); }
  useEffect(() => {
    let active = true;
    Promise.all([studentApi<StudyProfile[]>("profiles"), studentApi<Device[]>("devices")]).then(([p,d]) => { if(active) {setProfiles(p);setDevices(d);} }).catch(e => {if(active)setError(e.message);});
    const timer = setInterval(() => {
      if (document.hidden) return;
      Promise.all([studentApi<StudyProfile[]>("profiles"), studentApi<Device[]>("devices")])
        .then(([p,d]) => {if(active) {setProfiles(p);setDevices(d);}})
        .catch(() => {if(active) setError("Unable to refresh device status. Last displayed status may be out of date.");});
    }, 15000);
    return () => {active=false;clearInterval(timer);};
  }, []);
  async function act(action: () => Promise<void>) { setBusy(true); setError(""); try { await action(); } catch(e) { setError(e instanceof Error ? e.message : "Please try again."); } finally { setBusy(false); } }
  return <section><h1>Account &amp; Devices</h1><h2>Account</h2><p>{account.display_name}</p><p>{account.email}</p><p>Signed in</p>
    {error && <p role="alert">{error}</p>}
    <h2>Study Profiles — {profiles.filter(p => p.status === "active").length} / 3</h2>
    {profiles.map(p => <article key={p.id}><h3>{p.name}</h3><p>{p.exam_context} / {p.status}</p><Link href={"/profiles/" + p.id}>Open / Edit</Link></article>)}
    {profiles.filter(p => p.status === "active").length < 3 ? <Link href="/profiles">+ Create Profile</Link> : <p>Profile limit reached. Archive an active profile to create or restore another.</p>}
    <h2>Connected Raspberry Pi</h2><button disabled={busy} onClick={() => void act(load)}>Refresh device and sync status</button>
    {devices.length ? devices.map(d => <article key={d.id}><h3>{d.name}</h3>
      <p>{d.connection_state === "connected" ? "Connected" : d.connection_state === "pairing" ? "Waiting for Raspberry Pi to finish connecting" : "Reconnection required"} / {d.online ? "Online" : "Offline"}</p>
      <p>Last seen: {d.last_seen_at ? new Date(d.last_seen_at).toLocaleString() : "Awaiting first connection"}</p>
      <p>Software: {d.software_version || "Not reported"} / Downloaded sets: {d.downloaded_sets ?? "Not reported"}</p>
      <h3>Sync status</h3><p>Pending attempts: {d.pending_attempts ?? "Not reported"}</p><p>Last heartbeat: {d.last_heartbeat_at ? new Date(d.last_heartbeat_at).toLocaleString() : "Not reported"}</p><p>{d.sync_health === "OK" ? "Device reports healthy" : d.sync_health ? "Needs attention" : "Awaiting device report"}</p><h3>Device actions</h3>
      <button disabled={busy} onClick={() => { if(window.confirm("Disconnect Device? History and local assessments will be retained.")) void act(async () => { await studentApi("devices/disconnect", "POST"); await load(); }); }}>Disconnect Device</button>
    </article>) : null}
    {(!devices.length || devices.some(d => d.connection_state !== "connected")) && <><p>{devices.length ? "Reconnect your Raspberry Pi using a new code." : "No Raspberry Pi connected."}</p><h3>Connect Raspberry Pi</h3>
      <p>Enter the pairing code shown on your Raspberry Pi.</p>
      <form onSubmit={e => { e.preventDefault(); void act(async () => { const result = await studentApi<{device_name: string}>("devices/preview", "POST", {code}); setPreview(result.device_name); }); }}>
        <label>Pairing code<input value={code} required maxLength={32} onChange={e => { setCode(e.target.value); setPreview(""); }} /></label>
        <button disabled={busy}>Connect Raspberry Pi</button>
      </form>
      {preview && <div role="dialog" aria-label="Confirm device connection"><h3>Connect this Raspberry Pi?</h3><p>Device: {preview}</p>
        <button disabled={busy} onClick={() => void act(async () => { await studentApi("devices/connect", "POST", {code}); setPreview(""); setCode(""); await load(); })}>Connect</button>
        <button onClick={() => setPreview("")}>Cancel</button></div>}
    </>}
  </section>;
}
