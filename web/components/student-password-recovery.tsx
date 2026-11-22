"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { studentApi } from "@/lib/student-api";
import styles from "./student-auth.module.css";

export default function StudentPasswordRecovery({ reset }: { reset: boolean }) {
  const [token, setToken] = useState("");
  const [available, setAvailable] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const fragmentToken = useRef<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      // Keep usable tokens out of request URLs, history and persistent storage.
      const supplied = fragmentToken.current ?? new URLSearchParams(window.location.hash.slice(1)).get("token") ?? "";
      fragmentToken.current = supplied;
      if (window.location.hash) window.history.replaceState(null, "", window.location.pathname);
      if (reset) {
        if (active) {
          setToken(/^[A-Za-z0-9_-]{43}$/.test(supplied) ? supplied : "");
          if (!/^[A-Za-z0-9_-]{43}$/.test(supplied)) setError("This reset link is invalid. Request a new link.");
          setLoading(false);
        }
        return;
      }
      try {
        const result = await studentApi<{ available: boolean }>("auth/recovery");
        if (active) setAvailable(result.available);
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : "Recovery is temporarily unavailable.");
      } finally {
        if (active) setLoading(false);
      }
    }
    function reopenLink() {
      fragmentToken.current = null;
      setDone(false);
      setMessage("");
      setError("");
      void load();
    }
    void load();
    if (reset) window.addEventListener("hashchange", reopenLink);
    return () => {
      active = false;
      if (reset) window.removeEventListener("hashchange", reopenLink);
    };
  }, [reset]);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setError("");
    setMessage("");
    if (reset && form.get("password") !== form.get("confirmation")) {
      setError("Passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      const result = await studentApi<{ message: string }>(
        reset ? "auth/reset-password" : "auth/forgot-password", "POST",
        reset ? { token, password: form.get("password"), confirmation: form.get("confirmation") }
          : { email: form.get("email") },
      );
      setMessage(result.message);
      setDone(true);
      setToken("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to continue. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return <main id="student-content" className={`student-main ${styles.auth}`}>
    <section className={styles.card} aria-labelledby="recovery-title">
      <span className={styles.eyebrow}>STUDENT ACCOUNT</span>
      <h1 id="recovery-title">{reset ? "Choose a new password" : "Forgot your password?"}</h1>
      <p>{reset ? "Your profiles and learning history will stay with your account."
        : "Use the email address associated with your student account."}</p>
      {error && <p role="alert" className="error-banner">{error}</p>}
      {message && <p role="status" className="status-banner">{message}</p>}
      {loading && <p role="status">Checking account recovery…</p>}
      {!loading && !reset && !available && !error && <p role="status">
        Email recovery is not available yet. Contact the Questraa operator to verify account ownership and recover access.
      </p>}
      {!loading && !done && (reset ? !!token : available) && <form className={styles.form} onSubmit={submit}>
        {reset ? <>
          <div className={styles.field}><label htmlFor="recovery-password">New password</label>
            <input id="recovery-password" name="password" type="password" autoComplete="new-password"
              required minLength={12} maxLength={256} aria-describedby="recovery-hint" />
            <small id="recovery-hint">Use 12–256 characters.</small></div>
          <div className={styles.field}><label htmlFor="recovery-confirmation">Confirm new password</label>
            <input id="recovery-confirmation" name="confirmation" type="password" autoComplete="new-password"
              required minLength={12} maxLength={256} /></div>
        </> : <div className={styles.field}><label htmlFor="recovery-email">Email</label>
          <input id="recovery-email" name="email" type="email" autoComplete="email" required maxLength={255} /></div>}
        <button type="submit" className="button primary" disabled={busy}>
          {busy ? "Please wait…" : reset ? "Reset password" : "Request reset link"}
        </button>
      </form>}
      <div className={styles.switch}><Link href="/login">Return to login</Link>
        {reset && !done && <Link href="/forgot-password">Request a new link</Link>}</div>
    </section>
    <aside className={styles.intro}><h2>Your learning stays with you.</h2>
      <p>Recover access to your existing account, profiles and progress.</p></aside>
  </main>;
}
