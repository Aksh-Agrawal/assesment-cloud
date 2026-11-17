"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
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

export function RecoveryActions({ profileId, target, onRefresh }: {
  profileId: string; target: CheckTarget; onRefresh: () => void;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const endpoint = `profiles/${profileId}/analytics/recovery/${target.id}`;

  async function run(send: boolean) {
    setBusy(true);
    setError("");
    try {
      if (send) {
        await studentApi(endpoint + "/send-to-pi" + (target.stage ? "?stage=" + target.stage : ""), "POST");
        onRefresh();
      } else {
        const key = `recovery-start:${profileId}:${target.id}:${target.stage ?? "recovery"}`;
        const attemptId = sessionStorage.getItem(key) || crypto.randomUUID();
        sessionStorage.setItem(key, attemptId);
        const draft = await studentApi<{ attempt_id: string }>(endpoint + "/start", "POST", {
          attempt_id: attemptId, ...(target.stage ? { stage: target.stage } : {}),
        });
        sessionStorage.removeItem(key);
        router.push("/web-practice/" + draft.attempt_id);
        return;
      }
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Unable to open this check.");
    }
    setBusy(false);
  }

  return <>
    {(target.can_start || target.draft_id || target.can_send_to_pi) && <div className={styles.actions}>
      {target.can_start && <button type="button" className="button primary" disabled={busy} onClick={() => void run(false)}>
        {busy ? "Preparing check…" : target.stage ? "Start retention check" : "Start recovery check"}
      </button>}
      {target.draft_id && <Link className="button primary" href={"/web-practice/" + target.draft_id}>Resume check</Link>}
      {target.can_send_to_pi && (!target.pi_status || target.pi_status === "failed") &&
        <button type="button" className="button secondary" disabled={busy} onClick={() => void run(true)}>Send check to Pi</button>}
    </div>}
    {target.pi_status && target.pi_status !== "failed" && <p role="status">
      {target.pi_status === "installed" ? "Check ready on Pi" : "Check waiting for Pi sync"}
    </p>}
    {error && <div><p role="alert">{error}</p>
      <button className="button secondary" type="button" onClick={onRefresh}>Refresh Analytics</button>
    </div>}
  </>;
}
