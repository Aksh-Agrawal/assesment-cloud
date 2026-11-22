"use client";
import { use, useEffect, useState } from "react";
import ContentImporter from "@/components/content-importer";
export default function QuickAddMobilePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const [context, setContext] = useState<{profile_name: string} | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    fetch(`/api/mobile-upload/${token}`, { cache: "no-store" }).then(async response => {
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail?.message || "This upload link is unavailable. Generate a new QR on your device.");
      if (active) setContext(data);
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [token]);
  return <main style={{ maxWidth: 1000, margin: "0 auto", padding: "1rem" }}>
    <h1>Quick Add</h1>
    {error ? <p role="alert">{error}</p> : context ? <><p>For {context.profile_name}. Your QR link expires after ten minutes; saved drafts remain available in your account.</p><ContentImporter key={token} token={token} /></> : <p role="status">Checking your secure upload link…</p>}
  </main>;
}
