"use client";
import { useEffect, useState } from "react";
import { studentApi } from "@/lib/student-api";

type Link = { link_id: string; status: string; device_name: string; local_profile_id: string; created_at: string };
type Intent = { id: string; status: string; expires_at: string; code?: string };
export default function ProfileLinks({ profileId, enabled }: { profileId: string; enabled: boolean }) {
  const [links, setLinks] = useState<Link[]>([]);
  const [intent, setIntent] = useState<Intent | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(0);
  const base = "profiles/" + profileId;
  const intentId = intent?.id;
  useEffect(() => {
    let active = true;
    async function refresh() {
      try {
        const rows = await studentApi<Link[]>(base + "/links");
        if (active) { setLinks(rows); setError(""); }
        if (intentId) {
          const status = await studentApi<Intent>(base + "/link-sessions/" + intentId);
          if (active) setIntent(old => old?.id === status.id ? {
            ...status, code: status.status === "pending" ? old.code : undefined,
          } : old);
        }
      } catch (e) { if (active) setError(e instanceof Error ? e.message : "Unable to load links."); }
    }
    void refresh();
    const poll = setInterval(() => void refresh(), 3000);
    const clock = setInterval(() => setNow(Date.now()), 1000);
    return () => { active = false; clearInterval(poll); clearInterval(clock); };
  }, [base, intentId]);
  async function act(action: () => Promise<void>) {
    setError(""); setBusy(true);
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : "Unable to update link."); }
    finally { setBusy(false); }
  }
  const remaining = intent ? Math.max(0, Math.ceil((Date.parse(intent.expires_at) - now) / 1000)) : 0;
  return <section aria-label="Linked Devices">
    <h2>Linked Devices</h2>
    {error && <p role="alert">{error}</p>}
    {links.length === 0 && <p>No linked devices.</p>}
    {links.map(link => <article key={link.link_id} className="student-link">
      <h3>{link.device_name}</h3>
      <p>Local profile ID: {link.local_profile_id}</p>
      <p>Linked: {new Date(link.created_at).toLocaleDateString()} / Status: {link.status}</p>
      {link.status === "linked" && <button disabled={busy} onClick={() => {
        if (window.confirm("Unlink this local profile? Historical attempts will be retained.")) void act(async () => {
          await studentApi(base + "/links/" + link.link_id, "DELETE");
          setLinks(await studentApi<Link[]>(base + "/links"));
        });
      }}>Unlink</button>}
    </article>)}
    {enabled && <button disabled={busy} onClick={() => void act(async () => {
      setNow(Date.now());
      setIntent(await studentApi<Intent>(base + "/link-sessions", "POST"));
    })}>Link Raspberry Pi</button>}
    {intent && <div className="student-link" role="status">
      <h3>Link your Raspberry Pi</h3>
      {intent.status === "pending" && remaining > 0 ? <>
        <p>Enter this code on your device:</p>
        <strong className="link-code">{intent.code?.match(/.{1,5}/g)?.join(" ")}</strong>
        <p>Expires in {Math.floor(remaining / 60).toString().padStart(2, "0")}:{(remaining % 60).toString().padStart(2, "0")}</p>
        <p>Select the intended local profile on the Pi before confirming.</p>
        <button disabled={busy} onClick={() => void act(async () => {
          setIntent(await studentApi<Intent>(base + "/link-sessions/" + intent.id + "/cancel", "POST"));
        })}>Cancel link code</button>
      </> : <p>{intent.status === "consumed" ? "Linked successfully" :
        intent.status === "cancelled" ? "Link cancelled" : "Code expired"}</p>}
    </div>}
  </section>;
}
