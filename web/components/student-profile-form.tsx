"use client";

import { useEffect, useState, type FormEvent } from "react";
import { studentApi, type StudyProfile } from "@/lib/student-api";

export default function StudentProfileForm({ profile, busy, onSubmit, className, error, arrow = false }: {
  profile?: StudyProfile;
  busy: boolean;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  className?: string;
  error?: string;
  arrow?: boolean;
}) {
  const [result, setResult] = useState<{ streams: string[]; failed: boolean; revision: number }>();
  const [revision, setRevision] = useState(0);
  const [selected, setSelected] = useState(profile?.exam_context ?? "");
  useEffect(() => {
    let active = true;
    studentApi<{ streams: string[] }>("profile-streams")
      .then(({ streams }) => { if (active) setResult({ streams, failed: false, revision }); })
      .catch(() => { if (active) setResult({ streams: [], failed: true, revision }); });
    return () => { active = false; };
  }, [revision]);

  const loaded = result?.revision === revision ? result : undefined;
  const streams = loaded?.streams ?? [];
  const current = profile?.exam_context;
  const legacy = current && !streams.includes(current);
  const canCreate = streams.length > 0;
  const unavailable = loaded && !canCreate;

  return (
    <form className={["profile-stream-form", className].filter(Boolean).join(" ")} onSubmit={onSubmit}>
      <label>Profile name
        <input name="name" placeholder="e.g. My exam prep" required maxLength={200}
          defaultValue={profile?.name} disabled={busy} />
      </label>
      <label>Study stream
        <select name="exam_context" value={streams.includes(selected) ? selected : current ?? ""}
          onChange={(event) => setSelected(event.target.value)} required={!profile}
          aria-describedby={unavailable || (legacy && canCreate) ? "profile-stream-feedback" : undefined}
          disabled={busy || !canCreate}>
          <option value="" disabled>{loaded ? "Choose a study stream" : "Loading streams…"}</option>
          {legacy && current !== "NEET" && <option value={current} disabled>{current} (current profile)</option>}
          {streams.map((stream) => <option key={stream} value={stream}>{stream}</option>)}
          <option value="NEET" disabled>NEET · UPCOMING</option>
        </select>
      </label>
      {unavailable && <div className="stream-status">
        <p id="profile-stream-feedback" role={loaded.failed ? "alert" : "status"}>
          {loaded.failed ? "We couldn’t load the study streams." : "No study streams are available yet."}
        </p>
        <button className="button secondary" type="button" disabled={busy}
          onClick={() => setRevision(revision + 1)}>Check available streams</button>
      </div>}
      {legacy && canCreate && <p id="profile-stream-feedback" className="stream-note">You can keep your current stream or switch to an available one.</p>}
      {error && <p role="alert">{error}</p>}
      <button type="submit" className="button primary" disabled={busy || (!profile && !canCreate)}>
        {busy ? profile ? "Saving…" : "Creating profile…" : profile ? "Save profile" : "Create profile"}
        {arrow && <span aria-hidden="true">→</span>}
      </button>
    </form>
  );
}
