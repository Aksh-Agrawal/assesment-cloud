"use client";
import Link from "next/link";
import StudentUploads from "@/components/student-uploads";
import { useRouter } from "next/navigation";
import { ContinuePractice } from "@/components/student-history";
import { useEffect, useState } from "react";
import { studentApi, type StudyProfile } from "@/lib/student-api";

type Pack = { set_id: string; version: number; title: string; subject: string; chapter: string; question_count: number; size_bytes: number; selection_id?: string | null };
type Delivery = { id: string; link_id: string; status: string; update_available?: boolean };
type Selection = { id: string; set_id: string; pack: Pack | null; deliveries: Delivery[] };
type DeviceLink = { link_id: string; status: string; device_name: string; local_profile_id: string };
const statusLabel: Record<string, string> = { queued: "Queued", device_seen: "Device received", downloading: "Downloading", downloaded: "Downloaded - awaiting installation", installed: "Ready on Pi",
  failed: "Failed - retry", removed: "Removed", revoked: "Link revoked", unavailable: "Unavailable" };

export default function StudentLibrary({ personal, initialProfileId }: { personal: boolean; initialProfileId?: string }) {
  const router = useRouter();
  const [tab, setTab] = useState("browse");
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [profileId, setProfileId] = useState(initialProfileId || "");
  const [items, setItems] = useState<Pack[]>([]);
  const [selections, setSelections] = useState<Selection[]>([]);
  const [links, setLinks] = useState<DeviceLink[]>([]);
  const [details, setDetails] = useState<Pack[] | null>(null);
  const [filter, setFilter] = useState({ search: "", subject: "", chapter: "" });
  const [next, setNext] = useState<number | null>(null);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [sendingTo, setSendingTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [deviceOnline, setDeviceOnline] = useState<boolean | null>(null);
  const [revision, setRevision] = useState(0);
  const base = "profiles/" + profileId;
  useEffect(() => {
    let active = true;
    studentApi<StudyProfile[]>("profiles").then(rows => {
      if (!active) return;
      const available = rows.filter(p => p.status === "active");
      setProfiles(available);
      const saved = typeof localStorage === "undefined" ? null : localStorage.getItem("study-profile");
      setProfileId(initialProfileId || available.find(p => p.id === saved)?.id || available[0]?.id || "");
    }).catch(e => { if (active) setError(e instanceof Error ? e.message : "Unable to load profiles."); });
    return () => { active = false; };
  }, [initialProfileId]);
  useEffect(() => {
    let active = true;
    async function load() {
      setBusy(true); setError("");
      try {
        const query = new URLSearchParams({ ...filter, offset: String(offset), limit: "50" });
        if (profileId) query.set("profile_id", profileId);
        const [catalog, chosen, devices] = await Promise.all([
          studentApi<{ items: Pack[]; next_offset: number | null }>("library?" + query),
          profileId ? studentApi<Selection[]>(base + "/library") : Promise.resolve([]),
          profileId ? studentApi<DeviceLink[]>(base + "/links") : Promise.resolve([]),
        ]);
        if (active) { setItems(catalog.items); setNext(catalog.next_offset);
          setSelections(chosen); setLinks(devices.filter(d => d.status === "linked")); }
      } catch (e) { if (active) { setItems([]); setSelections([]); setLinks([]);
        setError(e instanceof Error ? e.message : "Unable to load your library."); } }
      finally { if (active) setBusy(false); }
    }
    void load();
    return () => { active = false; };
  }, [profileId, base, filter, offset, revision]);
  useEffect(() => {
    if (!personal || !profileId || typeof window === "undefined") return;
    const timer = setInterval(() => { if (!document.hidden) setRevision(v => v + 1); }, 5000);
    return () => clearInterval(timer);
  }, [personal, profileId]);
  useEffect(() => {
    let active = true;
    if (personal) studentApi<{ online: boolean }[]>("devices").then(rows => {
      if (active) setDeviceOnline(rows.length ? rows.some(d => d.online) : false);
    }).catch(() => { if (active) setDeviceOnline(null); });
    return () => { active = false; };
  }, [personal, revision]);
  async function act(action: () => Promise<void>, success: string) {
    setBusy(true); setError(""); setMessage("");
    try { await action(); setMessage(success); setRevision(v => v + 1); }
    catch (e) { setError(e instanceof Error ? e.message : "Unable to update library."); }
    finally { setBusy(false); }
  }
  const rows = (personal || tab === "selected") ? selections.map(s => s.pack).filter((p): p is Pack => p !== null) : items;
  const chosen = new Map(selections.map(s => [s.set_id, s]));
  return <section>
    <h1>{personal ? "Practice & Downloads" : "Library"}</h1>
    <p>{personal ? "Your selected packs and Raspberry Pi deliveries." : "Discover available content, including published sets and your private uploads."}</p>
    <label>Study profile<select value={profileId} onChange={e => { const id = e.target.value; if (id) router.push("/" + (personal ? "practice" : "library") + "/" + id); setProfileId(id); if(id) localStorage.setItem("study-profile", id); setDetails(null); setOffset(0); setMessage(""); setItems([]); setSelections([]); setLinks([]); }}>
      <option value="">Choose a study profile</option>{profiles.map(p => <option value={p.id} key={p.id}>{p.name}</option>)}
    </select></label>
    {!profiles.length && <p><Link href="/profiles">Create a study profile</Link> to select content.</p>}
    {profileId && <p><Link href={"/" + (personal ? "library" : "practice") + "/" + profileId}>{personal ? "Browse Library" : "Open Practice & Downloads"}</Link></p>}
    {!personal && <nav aria-label="Library sections"><button onClick={() => setTab("browse")}>Browse</button><button onClick={() => { setTab("browse"); setFilter({ search: "Sample", subject: "", chapter: "" }); setOffset(0); }}>Sample Content</button><button onClick={() => setTab("selected")}>My Library</button><button onClick={() => setTab("uploads")}>My Uploads</button></nav>}
    {!personal && tab === "uploads" ? <StudentUploads profileId={profileId}/> : <>
    {!personal && <form onSubmit={e => {
      e.preventDefault(); const f = new FormData(e.currentTarget); setOffset(0);
      setFilter({ search: String(f.get("search") || ""), subject: String(f.get("subject") || ""), chapter: String(f.get("chapter") || "") });
    }}>
      <label>Search title<input name="search" maxLength={200} /></label>
      <label>Subject<input name="subject" placeholder="For example, Biology" /></label>
      <label>Chapter<input name="chapter" /></label>
      <button disabled={busy}>Filter library</button>
    </form>}
    {error && <p role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
    {personal && profileId && !error && <ContinuePractice key={profileId} profileId={profileId} />}
    {busy && <p role="status">Updating your library...</p>}
    {!busy && !rows.length && <p>{personal ? "No available packs in your personal library." : "No matching published content."}</p>}
    {personal && selections.some(s => !s.pack) && <p>Some selected content is currently unavailable. Your history is retained.</p>}
    {personal && selections.filter(s => !s.pack).map(s => <article className="student-link" key={s.id}><h2>{s.set_id}</h2><p>Unavailable</p>
      <button disabled={busy} onClick={() => void act(async () => { await studentApi(base + "/library/" + s.id, "DELETE"); }, "Selection removed.")}>Remove from My Library</button></article>)}
    <div className="student-profiles">{rows.map(pack => {
      const selection = chosen.get(pack.set_id);
      return <article key={pack.set_id}>
        <h2>{pack.title}</h2><p>{pack.subject} / {pack.chapter}</p>
        <p>{pack.question_count} questions / Version {pack.version}</p>
        {selection && <p>Selected / Latest available version</p>}
        <button disabled={busy} onClick={() => void act(async () => {
          setDetails(await studentApi<Pack[]>("library/" + encodeURIComponent(pack.set_id) + "/versions"));
        }, "")}>View details</button>
        {!selection && <button disabled={busy || !profileId} onClick={() => void act(async () => {
          await studentApi(base + "/library", "POST", { set_id: pack.set_id });
        }, "Added to Practice.")}>Add to Practice</button>}
        {selection && !personal && <p>Added <Link href={"/practice/" + profileId}>Open Practice &amp; Downloads</Link></p>}
        {selection && personal && <><button disabled={busy} onClick={() => void act(async () => {
          await studentApi(base + "/library/" + selection.id, "DELETE");
        }, "Selection removed. Historical attempts are retained.")}>Remove from My Library</button>
          <p><Link className="practice-start-link" href={"/web-practice/setup/" + profileId + "/" + encodeURIComponent(pack.set_id)}>Practice on Web</Link></p>
          <h3>Send to Raspberry Pi</h3>
          {!links.length && <p>Connect your Raspberry Pi in <Link href="/account">Account &amp; Devices</Link>, then Sync Profiles on the Pi.</p>}
          {links.map(link => {
            const delivery = selection.deliveries.find(d => d.link_id === link.link_id);
            return <div key={link.link_id}><p>{link.device_name}</p>
              <p>{delivery?.status === "queued" && deviceOnline === false ? "Queued - device is offline. It will download when the Pi reconnects." : delivery ? statusLabel[delivery.status] || delivery.status : "Ready to send"}{delivery?.update_available && " / Update available"}</p>
              <button disabled={busy} onClick={() => void act(async () => {
                setSendingTo(link.link_id);
                try { await studentApi(base + "/library/" + selection.id + "/deliveries", "POST", { link_id: link.link_id }); }
                finally { setSendingTo(""); }
              }, "Request saved. Delivery status below confirms receipt and installation.")}>{sendingTo === link.link_id ? "Sending..." : delivery?.status === "failed" ? "Retry" : "Send to Pi"}</button></div>;
          })}
          {selection.deliveries.filter(d => !links.some(l => l.link_id === d.link_id)).map(d => <p key={d.id}>{statusLabel[d.status] || d.status}</p>)}
        </>}
      </article>;
    })}</div>
    {!personal && <p><button disabled={busy || offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous page</button>{" "}
      <button disabled={busy || next === null} onClick={() => setOffset(next || 0)}>Next page</button></p>}
    {personal && <button disabled={busy} onClick={() => setRevision(v => v + 1)}>Refresh delivery status</button>}
    {details && <section className="student-link" aria-label="Pack details"><h2>Pack details</h2>
      {details.map(p => <p key={p.version}>{p.title} / {p.subject} / {p.chapter} / {p.question_count} questions / Version {p.version} / {(p.size_bytes / 1024).toFixed(1)} KB</p>)}
      <p>Start browser practice from your selected Study Profile in Practice &amp; Downloads.</p><button onClick={() => setDetails(null)}>Close details</button></section>}
    </>}
  </section>;
}
