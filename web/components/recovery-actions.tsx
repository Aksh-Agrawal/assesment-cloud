"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { studentApi } from "@/lib/student-api";
import styles from "./student-analytics.module.css";

export type CheckTarget = {
  id: string;
  stage?: string | null;
  draft_id: string | null;
  can_start: boolean;
  can_send_to_pi?: boolean;
  pi_status?: string | null;
};

export function RecoveryActions({ profileId, target, onRefresh, kind = "retention", refreshLabel = "Refresh Analytics" }: {
  profileId: string; target: CheckTarget; onRefresh: () => void;
  kind?: "recovery" | "retention"; refreshLabel?: string;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState<"start" | "send" | null>(null);
  const [error, setError] = useState("");
  const mounted = useRef(false);
  const stage = target.stage;
  const endpoint = `profiles/${profileId}/analytics/recovery/${target.id}`;

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  async function run(send: boolean) {
    if (!stage || busy) return;
    setBusy(send ? "send" : "start");
    setError("");
    try {
      if (send) {
        await studentApi(endpoint + "/send-to-pi?stage=" + stage, "POST");
        if (mounted.current) onRefresh();
      } else {
        const key = `recovery-start:${profileId}:${target.id}:${stage}`;
        const attemptId = sessionStorage.getItem(key) || crypto.randomUUID();
        sessionStorage.setItem(key, attemptId);
        const draft = await studentApi<{ attempt_id: string }>(endpoint + "/start", "POST", {
          attempt_id: attemptId, stage,
        });
        sessionStorage.removeItem(key);
        if (mounted.current) router.push("/web-practice/" + draft.attempt_id);
        return;
      }
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Unable to open this check.");
    }
    setBusy(null);
  }

  if (!stage) return null;

  return <>
    {(target.can_start || target.draft_id || target.can_send_to_pi) && <div className={styles.actions}>
      {target.can_start && !target.draft_id && <button type="button" className="button primary" disabled={!!busy} onClick={() => void run(false)}>
        {busy === "start" ? "Preparing check…" : `Start ${kind} check`}
      </button>}
      {target.draft_id && <Link className="button primary" href={"/web-practice/" + target.draft_id}>Resume check</Link>}
      {target.can_send_to_pi && (!target.pi_status || target.pi_status === "failed") &&
        <button type="button" className="button secondary" disabled={!!busy} onClick={() => void run(true)}>
          {busy === "send" ? "Sending to Pi…" : target.pi_status === "failed" ? "Retry sending to Pi" : "Send check to Pi"}
        </button>}
    </div>}
    {target.pi_status && target.pi_status !== "failed" && <p role="status">
      {target.pi_status === "installed" ? "Check ready on Pi" : "Check waiting for Pi sync"}
    </p>}
    {error && <div><p role="alert">{error}</p>
      <button className="button secondary" type="button" onClick={onRefresh}>{refreshLabel}</button>
    </div>}
  </>;
}
