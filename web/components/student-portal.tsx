"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useEffect, useState } from "react";
import StudentHome from "@/components/student-home";
import StudentProfileForm from "@/components/student-profile-form";
import authStyles from "./student-auth.module.css";
import JeeMain from "@/components/jee-main";
import AccountDevices from "@/components/account-devices";
import StudentLibrary from "@/components/student-library";
import BrowserPractice from "@/components/browser-practice";
import StudentInstitutes from "@/components/student-institutes";
import StudentHistory from "@/components/student-history";
import StudentPerformance, { RECENT_ATTEMPT_LIMIT } from "@/components/student-performance";
import StudentRecovery, { type RecoveryConcept } from "@/components/student-recovery";
import analyticsStyles from "./student-analytics.module.css";
import shellStyles from "./student-shell.module.css";
import { ToastBanner, showToast } from "@/components/toast";
import { ApiError } from "@/lib/api";
import type { HistoryAttempt } from "@/lib/practice";
import { studentApi, type StudentAccount, type StudyProfile } from "@/lib/student-api";

const primaryNavigation = [
  ["home", "Home", "m3 11 9-8 9 8 M5 10v11h14V10 M10 21v-6h4v6"],
  ["library", "Library", "M4 4h4v16H4z M10 4h4v16h-4z M16 5l4-1 4 15-4 1z"],
  ["practice", "Practice", "M8 4H5v17h14V4h-3 M9 3h6v4H9z M8 13l3 3 5-6"],
  ["history", "History", "M3 12a9 9 0 1 1 3 7 M3 7v5h5 M12 7v5l3 2"],
] as const;

const secondaryNavigation = [
  ["profiles", "Profiles", "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M4 21v-2a8 5 0 0 1 16 0v2"],
  ["account", "Account & Devices", "M3 4h18v12H3z M8 21h8 M12 16v5"],
  ["institutes", "Institute", "m2 9 10-5 10 5-10 5z M6 11v6c3 3 9 3 12 0v-6"],
] as const;

const profileSections = ["library", "practice", "analytics", "institutes"];

export default function StudentPortal({ route }: { route: string[] }) {
  const router = useRouter();
  const section = route[0] === "institute" ? "institutes" : route[0] || "home";
  const profileId = section === "profiles" ? route[1] : undefined;
  const analyticsId = section === "analytics" ? route[1] : undefined;
  const authPage = section === "login" || section === "register";
  const isHome = section === "home";
  const isLibraryPage = section === "library" || section === "practice";

  const [rememberedProfile, setRememberedProfile] = useState("");
  const routeProfile = profileSections.includes(section)
    ? route[1]
    : section === "history" && route[1] === "profile"
    ? route[2]
    : undefined;

  const navigationProfile = rememberedProfile;

  function studentPath(path: string, targetProfileId?: string) {
    const prof = targetProfileId || navigationProfile;
    if (prof && profileSections.includes(path)) {
      return "/" + path + "/" + prof;
    }
    if (prof && path === "history") {
      return "/history/profile/" + prof;
    }
    return "/" + path;
  }

  const [account, setAccount] = useState<StudentAccount | null>(null);
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [profile, setProfile] = useState<StudyProfile | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [analytics, setAnalytics] = useState<{
    profileId: string;
    recovery: RecoveryConcept[];
    attempts: HistoryAttempt[];
  } | null>(null);
  const [analyticsLoad, setAnalyticsLoad] = useState(0);
  const [attemptSearch, setAttemptSearch] = useState({ profileId: "", query: "" });
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [loadRevision, setLoadRevision] = useState(0);
  const [workspaceUnavailable, setWorkspaceUnavailable] = useState(false);

  async function refreshProfiles() {
    try {
      const available = await studentApi<StudyProfile[]>("profiles");
      setProfiles(available);
      const active = available.filter((p) => p.status === "active");
      const selected = active.find((entry) => entry.id === navigationProfile) ?? active[0];
      setRememberedProfile(selected?.id ?? "");
      if (selected) localStorage.setItem("study-profile", selected.id);
      else localStorage.removeItem("study-profile");
    } catch {
      // ignore
    }
  }

  function handleProfileSelect(newId: string) {
    setRememberedProfile(newId);
    if (typeof localStorage !== "undefined") {
      localStorage.setItem("study-profile", newId);
    }
    const target = profiles.find((p) => p.id === newId);
    if (target) {
      showToast(`Switched to ${target.name}.`, "success");
    }
    if (profileSections.includes(section)) {
      router.push("/" + section + "/" + newId);
    } else if (section === "history") {
      router.push("/history/profile/" + newId);
    }
  }

  useEffect(() => {
    let active = true;
    async function load() {
      let workspaceReady = false;
      try {
        const me = await studentApi<StudentAccount>("me");
        if (!active) return;
        setAccount(me);
        if (authPage) {
          window.location.replace("/home");
          return;
        }
        const available = await studentApi<StudyProfile[]>("profiles");
        if (!active) return;
        setProfiles(available);
        setError("");
        setWorkspaceUnavailable(false);
        workspaceReady = true;
        const preferred = localStorage.getItem("study-profile");
        const selected =
          available.find((p) => p.id === routeProfile && p.status === "active") ||
          available.find((p) => p.id === preferred && p.status === "active") ||
          available.find((p) => p.status === "active");
        setRememberedProfile(selected?.id || "");
        if (selected && typeof localStorage !== "undefined") {
          localStorage.setItem("study-profile", selected.id);
        }
        if (analyticsId) {
          setLoading(false);
          const base = "profiles/" + encodeURIComponent(analyticsId);
          const [recovery, history] = await Promise.all([
            studentApi<{ recovery: RecoveryConcept[] }>(base + "/analytics"),
            studentApi<{ items: HistoryAttempt[] }>(base + "/history?limit=" + RECENT_ATTEMPT_LIMIT),
          ]);
          if (active) {
            setAnalytics({ profileId: analyticsId, recovery: recovery.recovery, attempts: history.items });
          }
        }
        if (section === "profiles") {
          setProfile(null);
          if (profileId) {
            const detail = await studentApi<StudyProfile>("profiles/" + encodeURIComponent(profileId));
            if (active) setProfile(detail);
          }
        }
      } catch (e) {
        if (!active) return;
        if (e instanceof ApiError && e.status === 401) {
          if (!authPage) window.location.replace("/login");
        } else {
          setError(e instanceof Error ? e.message : "Unable to load your account.");
          setWorkspaceUnavailable(!workspaceReady);
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [section, profileId, authPage, analyticsId, routeProfile, analyticsLoad, loadRevision]);

  async function perform(action: () => Promise<void>) {
    setError("");
    setMessage("");
    setBusy(true);
    try {
      await action();
    } catch (e) {
      if (e instanceof ApiError && e.status === 401 && !authPage) {
        window.location.replace("/login");
      } else {
        const msg = e instanceof Error ? e.message : "Unable to save. Please try again.";
        setError(msg);
        if (!authPage) showToast(msg, "error");
      }
    } finally {
      setBusy(false);
    }
  }

  function authenticate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void perform(async () => {
      await studentApi("auth/" + section, "POST", {
        email: data.get("email"),
        password: data.get("password"),
        ...(section === "register" ? { display_name: data.get("display_name") } : {}),
      });
      window.location.replace("/home");
    });
  }

  function saveProfile(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void perform(async () => {
      const stream = data.get("exam_context");
      const saved = await studentApi<StudyProfile>(
        profile ? "profiles/" + profile.id : "profiles",
        profile ? "PATCH" : "POST",
        { name: data.get("name"), ...(stream ? { exam_context: stream } : {}) },
      );
      const msg = profile ? "Study Profile saved." : "Study Profile created.";
      setMessage(msg);
      showToast(msg, "success");
      if (profile) {
        setProfile(saved);
        setProfiles((current) => current.map((entry) => entry.id === saved.id ? saved : entry));
      } else {
        profileCreated(saved);
        router.push("/profiles/" + saved.id);
      }
    });
  }

  const activeProfiles = profiles.filter((p) => p.status === "active");
  const isLimitReached = activeProfiles.length >= 3;
  const currentSelectedProfile =
    activeProfiles.find((p) => p.id === navigationProfile) ||
    activeProfiles[0];
  const invalidLibraryProfile = isLibraryPage && route[1] && !activeProfiles.some((p) => p.id === route[1]);

  function profileCreated(saved: StudyProfile) {
    setProfiles((current) => [...current, saved]);
    setRememberedProfile(saved.id);
    localStorage.setItem("study-profile", saved.id);
  }

  function navigationLinks(links: ReadonlyArray<readonly [string, string, string]>, mobile = false) {
    return links.map(([path, label, icon]) => {
      const selected = section === path || (path === "practice" && section === "web-practice") ||
        (path === "library" && section === "jee-main");
      const inSection = path === "history" && section === "analytics";
      return (
        <Link key={path} href={studentPath(path)} aria-current={selected ? "page" : inSection ? "location" : undefined}
          onClick={mobile ? () => setMobileMenuOpen(false) : undefined}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d={icon} /></svg>
          {label}
        </Link>
      );
    });
  }

  const workspace = (
    <>
      {/* Top Header */}
      <header className="student-header">
        <div className="header-inner">
          <div className="header-brand-group">
            {!authPage && account && (
              <button
                type="button"
                className="mobile-nav-toggle"
                id="student-menu-toggle"
                aria-label="Toggle navigation menu"
                aria-expanded={mobileMenuOpen}
                aria-controls="student-mobile-navigation"
                onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
              >
                <svg className={shellStyles.headerIcon} viewBox="0 0 24 24" aria-hidden="true">
                  <path d={mobileMenuOpen ? "m6 6 12 12M18 6 6 18" : "M4 6h16M4 12h16M4 18h16"} />
                </svg>
              </button>
            )}
            <Link href="/home" className="brand-lockup">
              <span className={shellStyles.brandMark} aria-hidden="true">A</span>
              <span className="brand-title">Assessment</span>
            </Link>
          </div>

          {authPage && (
            <div className="header-utility-cluster">
              <Link href="/staff/login" className="utility-link external-portal-link">
                Staff portal
              </Link>
            </div>
          )}

          {/* Header Right Utility Cluster */}
          {!authPage && account && (
            <div className="header-utility-cluster">
              {activeProfiles.length > 0 && (
                <div className="global-profile-pill" title="Active profile">
                  <span className="profile-avatar-circle" aria-hidden="true">
                    {currentSelectedProfile?.name ? currentSelectedProfile.name.charAt(0).toUpperCase() : "S"}
                  </span>
                  <select
                    id="global-profile-select"
                    value={currentSelectedProfile?.id || ""}
                    onChange={(e) => handleProfileSelect(e.target.value)}
                    className="global-profile-select"
                    aria-label="Active profile selector"
                  >
                    {activeProfiles.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} · {p.exam_context}
                      </option>
                    ))}
                  </select>
                  <svg className={`${shellStyles.headerIcon} pill-chevron`} viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
                </div>
              )}

              <details className="student-more" onKeyDown={(event) => {
                if (event.key !== "Escape" || !event.currentTarget.open) return;
                event.currentTarget.open = false;
                event.currentTarget.querySelector("summary")?.focus();
              }}>
                <summary>More <svg className={shellStyles.headerIcon} viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg></summary>
                <nav aria-label="More student pages" className="student-more-menu">
                  {[
                    ["teaching", "Teaching"],
                    ["staff/login", "Staff portal"],
                  ].map(([path, label]) => (
                    <Link key={path} href={studentPath(path)} aria-current={section === path ? "page" : undefined}
                      onClick={(event) => event.currentTarget.closest("details")?.removeAttribute("open")}>{label}</Link>
                  ))}
                </nav>
              </details>
            </div>
          )}
        </div>
      </header>

      {!authPage && account && (
        <nav
          id="student-mobile-navigation"
          onKeyDown={(event) => {
            if (event.key !== "Escape") return;
            setMobileMenuOpen(false);
            document.getElementById("student-menu-toggle")?.focus();
          }}
          className={`${shellStyles.mobileNavigation} ${shellStyles.workspaceNavigation}`}
          hidden={!mobileMenuOpen}
          aria-label="Student mobile navigation"
        >
          <div role="group" aria-label="Study">{navigationLinks(primaryNavigation, true)}</div>
          <div role="group" aria-label="Study tools and settings">{navigationLinks(secondaryNavigation, true)}</div>
          <div role="group" aria-label="Other portals">
            <Link href="/teaching" onClick={() => setMobileMenuOpen(false)}>Institute teaching</Link>
            <Link href="/staff/login" onClick={() => setMobileMenuOpen(false)}>Staff portal</Link>
          </div>
        </nav>
      )}

      {authPage ? (
        <main id="student-content" tabIndex={-1} className={`student-main ${authStyles.auth}`}>
          <section className={authStyles.card} aria-labelledby="auth-title">
            <span className={authStyles.eyebrow}>STUDENT ACCOUNT</span>
            <h1 id="auth-title">{section === "register" ? "Create your student account" : "Welcome back"}</h1>
            <p>{section === "register"
              ? "Set up your study space and start your first practice session."
              : "Log in to resume practice and see your progress."}</p>
            {error && <p role="alert" className="error-banner">{error}</p>}
            <form onSubmit={authenticate} className={authStyles.form}>
              {section === "register" && (
                <div className={authStyles.field}>
                  <label htmlFor="student-display-name">Display name</label>
                  <input id="student-display-name" name="display_name" required maxLength={200} autoComplete="name" />
                </div>
              )}
              <div className={authStyles.field}>
                <label htmlFor="student-email">Email</label>
                <input id="student-email" name="email" type="email" required maxLength={255}
                  autoComplete="username" spellCheck={false} />
              </div>
              <div className={authStyles.field}>
                <label htmlFor="student-password">Password</label>
                <div className={authStyles.password}>
                  <input id="student-password" name="password" type={showPassword ? "text" : "password"}
                    required minLength={section === "register" ? 12 : 1} maxLength={256}
                    autoComplete={section === "register" ? "new-password" : "current-password"}
                    aria-describedby={section === "register" ? "student-password-hint" : undefined} />
                  <button type="button" className="button secondary" aria-controls="student-password"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword(!showPassword)}>{showPassword ? "Hide" : "Show"}</button>
                </div>
                {section === "register" && <small id="student-password-hint">Use at least 12 characters.</small>}
              </div>
              <button type="submit" disabled={busy} className="button primary">
                {busy ? section === "register" ? "Creating account…" : "Logging in…" : section === "register" ? "Create account" : "Log in"}
              </button>
            </form>
            <div className={authStyles.switch}>
              <span>{section === "register" ? "Already have an account?" : "New here?"}</span>
              <Link href={section === "register" ? "/login" : "/register"}>
                {section === "register" ? "Log in" : "Create a student account"}
              </Link>
            </div>
          </section>
          <aside className={authStyles.intro} aria-labelledby="auth-intro-title">
            <span className={authStyles.eyebrow}>YOUR SPACE TO STUDY</span>
            <h2 id="auth-intro-title">Practise with confidence.</h2>
            <p>See what you know, where you guessed, and what to revisit before exam day.</p>
            <ul>
              <li><span aria-hidden="true">01</span> Choose an available study stream</li>
              <li><span aria-hidden="true">02</span> Answer questions and rate your confidence</li>
              <li><span aria-hidden="true">03</span> Review scores and track your progress</li>
            </ul>
          </aside>
        </main>
      ) : (
        <div className="student-app-layout">
          {/* Main Content Area */}
          <main id="student-content" tabIndex={-1} className="student-main">
            {error && !loading && <p role="alert" className="error-banner">{error}</p>}
            {message && <p role="status" className="status-banner">{message}</p>}

            {loading ? (
              <div className={shellStyles.workspaceLoading} role="status">
                <span className="visually-hidden">Loading your study workspace.</span>
                <div aria-hidden="true" /><div aria-hidden="true" /><div aria-hidden="true" />
              </div>
            ) : workspaceUnavailable ? (
              <button type="button" className="button secondary" onClick={() => {
                setLoading(true);
                setLoadRevision((value) => value + 1);
              }}>Retry loading workspace</button>
            ) : (
              account && (
                <>
                  {isHome && (
                    <StudentHome account={account} profile={currentSelectedProfile}
                      hasArchivedProfiles={profiles.some((entry) => entry.status === "archived")}
                      onProfileCreated={profileCreated} />
                  )}

                  {section === "profiles" && !profileId && (
                    <div className="profiles-page-container">
                      <div className="profiles-page-header">
                        <h1>Your Study Profiles</h1>
                        <p className="section-subtitle">
                          Organize your personal practice sets, institute assignments, and learning history.
                        </p>
                        <p className="active-count-label">
                          <strong>{activeProfiles.length} of 3 profiles</strong> active
                        </p>
                      </div>

                      <section aria-labelledby="active-profiles-heading">
                        <h2 id="active-profiles-heading">Active Profiles</h2>
                        <div className="student-profiles">
                          {activeProfiles.map((p) => {
                            const isSelected = p.id === navigationProfile;
                            return (
                              <article
                                key={p.id}
                                className={`profile-card ${isSelected ? "profile-card-active" : ""}`}
                              >
                                <div className="profile-card-header">
                                  <h2>{p.name}</h2>
                                  {isSelected ? (
                                    <span className="badge badge-success">Currently selected</span>
                                  ) : (
                                    <span className="badge badge-meta">Active</span>
                                  )}
                                </div>
                                <p className="text-muted">{p.exam_context}</p>
                                <div className="profile-card-actions">
                                  {!isSelected && (
                                    <button
                                      type="button"
                                      className="button primary"
                                      disabled={busy}
                                      onClick={() => handleProfileSelect(p.id)}
                                    >
                                      Use this profile
                                    </button>
                                  )}
                                  <Link href={"/profiles/" + p.id} className="button secondary">
                                    Open
                                  </Link>
                                </div>
                              </article>
                            );
                          })}
                        </div>
                        {!activeProfiles.length && <p>Create your first study profile below.</p>}
                      </section>

                      {profiles.some((p) => p.status === "archived") && (
                        <section aria-labelledby="archived-profiles-heading" className="archived-profiles-section">
                          <h2 id="archived-profiles-heading">Archived Profiles</h2>
                          <p className="text-muted">
                            Archived profiles preserve past assessment history while freeing up an active profile slot.
                          </p>
                          <div className="student-profiles">
                            {profiles
                              .filter((p) => p.status === "archived")
                              .map((p) => (
                                <article key={p.id} className="profile-card profile-card-archived">
                                  <div className="profile-card-header">
                                    <h2>{p.name}</h2>
                                    <span className="badge badge-archived">Archived</span>
                                  </div>
                                  <p className="text-muted">{p.exam_context}</p>
                                  <div className="profile-card-actions">
                                    <button
                                      type="button"
                                      className="button secondary"
                                      disabled={busy || isLimitReached}
                                      onClick={() => {
                                        void perform(async () => {
                                          await studentApi<StudyProfile>("profiles/" + p.id + "/restore", "POST");
                                          setMessage("Study Profile restored.");
                                          showToast("Study Profile restored.", "success");
                                          await refreshProfiles();
                                        });
                                      }}
                                    >
                                      Restore profile
                                    </button>
                                    <Link href={"/profiles/" + p.id} className="button secondary">
                                      Manage profile
                                    </Link>
                                  </div>
                                </article>
                              ))}
                          </div>
                        </section>
                      )}

                      {/* Profile limit notice directly above create profile form */}
                      {isLimitReached ? (
                        <div className="profile-limit-notice" role="note">
                          <p>
                            <strong>3 of 3 active profiles in use</strong>. To create a new profile, please archive an unused active profile first.
                          </p>
                        </div>
                      ) : (
                        <section aria-labelledby="create-profile-heading" className="create-profile-section">
                          <h2 id="create-profile-heading">+ Create Profile</h2>
                          <p className="text-muted">
                            You have {3 - activeProfiles.length} active profile slot{3 - activeProfiles.length > 1 ? "s" : ""} remaining.
                          </p>
                          <StudentProfileForm key="new" busy={busy} onSubmit={saveProfile} className="create-profile-form" />
                        </section>
                      )}
                    </div>
                  )}

                  {section === "profiles" && (!profileId || profile) && profile && (
                    <div className="profile-detail-container">
                      <h1>{profile.name}</h1>
                      <p>{profile.exam_context} / {profile.status}</p>
                      {profile.id === navigationProfile && (
                        <p className="badge badge-success">Currently selected</p>
                      )}

                      {profile.status !== "archived" && (
                        <StudentProfileForm key={profile.id} profile={profile} busy={busy}
                          onSubmit={saveProfile} className="edit-profile-form" />
                      )}

                      <div className="profile-management-actions">
                        {profile.id !== navigationProfile && profile.status === "active" && (
                          <button
                            type="button"
                            className="button secondary"
                            disabled={busy}
                            onClick={() => handleProfileSelect(profile.id)}
                          >
                            Use this profile
                          </button>
                        )}

                        {profile.status === "active" && (
                          <button
                            type="button"
                            className="button secondary"
                            disabled={busy}
                            onClick={() => {
                              if (
                                window.confirm(
                                  "Archive this study profile? Its history will be retained, and you will free up an active profile slot.",
                                )
                              ) {
                                void perform(async () => {
                                  setProfile(
                                    await studentApi<StudyProfile>("profiles/" + profile.id + "/archive", "POST"),
                                  );
                                  setMessage("Study Profile archived. History is retained.");
                                  showToast("Study Profile archived. History is retained.", "info");
                                  await refreshProfiles();
                                });
                              }
                            }}
                          >
                            Archive profile
                          </button>
                        )}

                        {profile.status === "archived" && (
                          <button
                            type="button"
                            className="button primary"
                            disabled={busy || isLimitReached}
                            onClick={() => {
                              void perform(async () => {
                                setProfile(
                                  await studentApi<StudyProfile>("profiles/" + profile.id + "/restore", "POST"),
                                );
                                setMessage("Study Profile restored.");
                                showToast("Study Profile restored.", "success");
                                await refreshProfiles();
                              });
                            }}
                          >
                            Restore profile
                          </button>
                        )}

                        <button
                          type="button"
                          className="button danger"
                          disabled={busy}
                          onClick={() => {
                            if (
                              window.confirm(
                                "Permanently delete this profile? Note: if this profile has assessment history, it cannot be deleted and must be archived instead.",
                              )
                            ) {
                              void perform(async () => {
                                try {
                                  await studentApi("profiles/" + profile.id, "DELETE");
                                  setMessage("Study Profile permanently deleted.");
                                  showToast("Study Profile permanently deleted.", "info");
                                  await refreshProfiles();
                                  router.push("/profiles");
                                } catch (e) {
                                  const msg = e instanceof Error ? e.message : "Unable to delete profile.";
                                  setError(msg);
                                  showToast(msg, "error");
                                }
                              });
                            }
                          }}
                        >
                          Delete profile
                        </button>
                      </div>

                      <div className="profile-detail-links">
                        {profile.status === "active" && <>
                          <p><Link href={"/practice/" + profile.id}>Practice &amp; Downloads</Link></p>
                          <p><Link href={"/library/" + profile.id}>Browse Library</Link></p>
                        </>}
                        <p>
                          <Link href={"/history/profile/" + profile.id}>Study Profile History</Link>
                        </p>
                        <p>
                          <Link href="/account">Account &amp; Devices</Link> — profiles sync automatically to your
                          connected Raspberry Pi.
                        </p>
                        <p>
                          <Link href="/profiles">All profiles</Link>
                        </p>
                      </div>
                    </div>
                  )}

                  {section === "analytics" && (
                    <div className={analyticsStyles.page}>
                      <header className={analyticsStyles.pageHeader}>
                        {analytics?.profileId === analyticsId && !error && Boolean(analytics?.attempts.length) && (
                          <label className={analyticsStyles.search}>
                            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0" /></svg>
                            <span className="visually-hidden">Search attempts</span>
                            <input type="search" placeholder="Search attempts" value={attemptSearch.profileId === analyticsId ? attemptSearch.query : ""}
                              onChange={(event) => setAttemptSearch({ profileId: analyticsId || "", query: event.target.value })} />
                          </label>
                        )}
                        <div className={analyticsStyles.pageControls}>
                          {analytics && analytics.profileId === analyticsId && !error && (
                            <Link className={`button primary ${analyticsStyles.historyLink}`} href={studentPath("history", analyticsId)}>View History</Link>
                          )}
                          <div className={analyticsStyles.profileControl}>
                            <label className="visually-hidden" htmlFor="analytics-profile">Study Profile</label>
                            <select
                              id="analytics-profile"
                              value={analyticsId || ""}
                              onChange={(e) => router.push(e.target.value ? "/analytics/" + e.target.value : "/analytics")}
                            >
                              <option value="">Choose a study profile</option>
                              {profiles.map((p) => (
                                <option key={p.id} value={p.id}>{p.name} / {p.exam_context}</option>
                              ))}
                            </select>
                          </div>
                        </div>
                      </header>
                      {(!analyticsId || error || analytics?.profileId !== analyticsId) && <h1>Analytics</h1>}
                      {!analyticsId && <div className={analyticsStyles.panel}><p>Choose a study profile to see your recovery progress.</p></div>}
                      {error && <button className="button" type="button" onClick={() => setAnalyticsLoad(analyticsLoad + 1)}>Retry Analytics</button>}
                      {analyticsId && !error && (analytics?.profileId === analyticsId ? (
                        <div className={analyticsStyles.content} key={analyticsId}>
                          <StudentPerformance profileId={analyticsId} attempts={analytics.attempts}
                            search={attemptSearch.profileId === analyticsId ? attemptSearch.query : ""} />
                          <StudentRecovery profileId={analyticsId} concepts={analytics.recovery}
                            onRefresh={() => setAnalyticsLoad(analyticsLoad + 1)} />
                        </div>
                      ) : <div className={analyticsStyles.loading} role="status">
                        <span className="visually-hidden">Loading analytics…</span>
                        <div /><div /><div />
                      </div>)}
                    </div>
                  )}

                  {isLibraryPage && (invalidLibraryProfile ? <section className="empty-state">
                    <h1>{section === "practice" ? "Practice" : "Library"}</h1>
                    <p>This study profile is unavailable. Choose an active profile to continue.</p>
                    <Link className="button primary" href={currentSelectedProfile ? studentPath(section) : "/profiles"}>
                      {currentSelectedProfile ? `Open ${section === "practice" ? "Practice" : "Library"} for ${currentSelectedProfile.name}` : "Open Profiles"}
                    </Link>
                  </section> : <StudentLibrary personal={section === "practice"} profile={currentSelectedProfile} />)}

                  {section === "jee-main" && <JeeMain initialChapterId={route[1]} libraryHref={studentPath("library")} />}

                  {section === "institutes" && (
                    <StudentInstitutes
                      key={route[1] || "institute"}
                      initialProfileId={route[1] || navigationProfile}
                    />
                  )}

                  {section === "history" && <StudentHistory route={route.slice(1)} profiles={profiles} activeProfileId={navigationProfile} />}

                  {section === "web-practice" && <BrowserPractice route={route.slice(1)} />}

                  {section === "account" && (
                    <div className="account-container">
                      <AccountDevices account={account} profiles={profiles} />
                    </div>
                  )}

                  {section !== "web-practice" && section !== "jee-main" && section !== "analytics" &&
                    ![...primaryNavigation, ...secondaryNavigation].some(([path]) => path === section) && (
                    <div className="not-found-state">
                      <h1>Page not found</h1>
                      <p>The requested page could not be found.</p>
                      <Link href="/home" className="button primary">
                        Return to Home
                      </Link>
                    </div>
                  )}
                </>
              )
            )}
          </main>
        </div>
      )}
    </>
  );

  return (
    <div className={`student-site ${shellStyles.shell}`}>
      <a className="skip-link" href="#student-content">
        Skip to content
      </a>

      <div className={`${shellStyles.frame} ${!authPage && account ? shellStyles.authenticated : ""} ${section === "analytics" ? shellStyles.analytics : ""}`}>
        {!authPage && account && (
          <aside className={shellStyles.sidebar}>
            <Link href="/home" className={shellStyles.brand}>
              <span className={shellStyles.brandMark} aria-hidden="true">A</span> Assessment
            </Link>
            <nav className={shellStyles.workspaceNavigation} aria-label="Study workspace">
              <div role="group" aria-label="Study">{navigationLinks(primaryNavigation)}</div>
              <div role="group" aria-label="Study tools and settings">{navigationLinks(secondaryNavigation)}</div>
            </nav>
          </aside>
        )}

        {workspace}
      </div>
      <ToastBanner />
    </div>
  );
}
