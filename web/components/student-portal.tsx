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
import { ToastBanner, showToast } from "@/components/toast";
import { ApiError } from "@/lib/api";
import type { HistoryAttempt } from "@/lib/practice";
import { studentApi, type StudentAccount, type StudyProfile } from "@/lib/student-api";

const navigation = [
  ["", "Home"],
  ["profiles", "Profiles"],
  ["library", "Library"],
  ["practice", "Practice & Downloads"],
  ["history", "History"],
  ["institute", "Institute"],
  ["analytics", "Analytics"],
  ["account", "Account & Devices"],
];

export default function StudentPortal({ route }: { route: string[] }) {
  const router = useRouter();
  const section = route[0] || "";
  const profileId = section === "profiles" ? route[1] : undefined;
  const analyticsId = section === "analytics" ? route[1] : undefined;
  const authPage = section === "login" || section === "register";
  const isHome = section === "" || section === "home";

  const [rememberedProfile, setRememberedProfile] = useState("");
  const routeProfile = ["profiles", "library", "practice", "analytics", "institute"].includes(section)
    ? route[1]
    : section === "history" && route[1] === "profile"
    ? route[2]
    : undefined;

  const navigationProfile = routeProfile || rememberedProfile;

  function studentPath(path: string, targetProfileId?: string) {
    const prof = targetProfileId || navigationProfile;
    if (prof && ["library", "practice", "analytics", "institute"].includes(path)) {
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
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  async function refreshProfiles() {
    try {
      const available = await studentApi<StudyProfile[]>("profiles");
      setProfiles(available);
      const active = available.filter((p) => p.status === "active");
      if (navigationProfile && !active.some((p) => p.id === navigationProfile)) {
        if (active.length > 0) {
          setRememberedProfile(active[0].id);
          if (typeof localStorage !== "undefined") {
            localStorage.setItem("study-profile", active[0].id);
          }
        }
      }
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
    if (["library", "practice", "analytics", "institute"].includes(section)) {
      router.push("/" + section + "/" + newId);
    } else if (section === "history") {
      router.push("/history/profile/" + newId);
    }
  }

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const me = await studentApi<StudentAccount>("me");
        if (!active) return;
        setAccount(me);
        if (authPage) {
          window.location.replace("/");
          return;
        }
        const available = await studentApi<StudyProfile[]>("profiles");
        if (!active) return;
        setProfiles(available);
        setError("");
        const preferred = routeProfile || (typeof localStorage !== "undefined" ? localStorage.getItem("study-profile") : null);
        const selected =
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
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [section, profileId, authPage, analyticsId, routeProfile, analyticsLoad]);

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
      window.location.replace("/");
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
      if (profile) setProfile(saved);
      else router.push("/profiles/" + saved.id);
    });
  }

  const activeProfiles = profiles.filter((p) => p.status === "active");
  const isLimitReached = activeProfiles.length >= 3;
  const currentSelectedProfile =
    activeProfiles.find((p) => p.id === navigationProfile) ||
    activeProfiles[0];

  function profileCreated(saved: StudyProfile) {
    setProfiles((current) => [...current, saved]);
    setRememberedProfile(saved.id);
    localStorage.setItem("study-profile", saved.id);
  }

  return (
    <div className="student-site">
      <a className="skip-link" href="#student-content">
        Skip to content
      </a>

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
                ☰
              </button>
            )}
            <Link href="/" className="brand-lockup">
              <span className="brand-title">Assessment</span>
              <span className="brand-tagline">Your space to study</span>
            </Link>
          </div>

          {/* Desktop Primary Navigation */}
          {!authPage && account && (
            <nav className="desktop-primary-nav" aria-label="Primary navigation">
              <Link
                href={studentPath("")}
                className={`nav-tab ${isHome ? "active" : ""}`}
                aria-current={isHome ? "page" : undefined}
              >
                Home
              </Link>
              <Link
                href={studentPath("library")}
                className={`nav-tab ${section === "library" ? "active" : ""}`}
                aria-current={section === "library" ? "page" : undefined}
              >
                Library
              </Link>
              <Link
                href={studentPath("practice")}
                className={`nav-tab ${section === "practice" ? "active" : ""}`}
                aria-current={section === "practice" ? "page" : undefined}
              >
                Practice
              </Link>
              <Link
                href={studentPath("history")}
                className={`nav-tab ${section === "history" ? "active" : ""}`}
                aria-current={section === "history" ? "page" : undefined}
              >
                History
              </Link>
            </nav>
          )}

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
                  <span className="pill-chevron" aria-hidden="true">▾</span>
                </div>
              )}

              <details className="student-more" onKeyDown={(event) => {
                if (event.key !== "Escape" || !event.currentTarget.open) return;
                event.currentTarget.open = false;
                event.currentTarget.querySelector("summary")?.focus();
              }}>
                <summary>More <span aria-hidden="true">▾</span></summary>
                <nav aria-label="More student pages" className="student-more-menu">
                  {[
                    ["profiles", "Profiles"],
                    ["analytics", "Analytics"],
                    ["account", "Account & Devices"],
                    ["institute", "Institute"],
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

      {/* Mobile Drawer Navigation (Only displayed when open on mobile/tablet) */}
      {!authPage && account && (
        <nav
          id="student-mobile-navigation"
          onKeyDown={(event) => {
            if (event.key !== "Escape") return;
            setMobileMenuOpen(false);
            document.getElementById("student-menu-toggle")?.focus();
          }}
          className={`student-mobile-nav ${mobileMenuOpen ? "student-mobile-nav-open" : ""}`}
          aria-label="Student mobile navigation"
        >
          {navigation.map(([path, label]) => (
            <Link
              key={path}
              href={studentPath(path)}
              aria-current={section === path || (!path && isHome) ? "page" : undefined}
              className={`nav-item ${section === path || (!path && isHome) ? "nav-item-active" : ""}`}
              onClick={() => setMobileMenuOpen(false)}
            >
              {label}
            </Link>
          ))}
          <Link
            href="/teaching"
            className="nav-item external-link"
            onClick={() => setMobileMenuOpen(false)}
          >
            Institute teaching
          </Link>
          <Link
            href="/staff/login"
            className="nav-item external-link"
            onClick={() => setMobileMenuOpen(false)}
          >
            Staff portal
          </Link>
        </nav>
      )}

      {authPage ? (
        <main id="student-content" className={`student-main ${authStyles.auth}`}>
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
          <main id="student-content" className="student-main">
            {error && <p role="alert" className="error-banner">{error}</p>}
            {message && <p role="status" className="status-banner">{message}</p>}

            {loading ? (
              <p role="status">Loading your account...</p>
            ) : (
              account && (
                <>
                  {isHome && (error ? (
                    <button type="button" className="button secondary" onClick={() => window.location.reload()}>Reload Home</button>
                  ) : (
                    <StudentHome account={account} profile={currentSelectedProfile}
                      hasArchivedProfiles={profiles.some((entry) => entry.status === "archived")}
                      onProfileCreated={profileCreated} />
                  ))}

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
                                      View history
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
                            className="button primary"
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
                        <p>
                          <Link href={"/practice/" + profile.id}>Practice &amp; Downloads</Link>
                        </p>
                        <p>
                          <Link href={"/library/" + profile.id}>Browse Library</Link>
                        </p>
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
                        <div>
                          <p className={analyticsStyles.eyebrow}>Study progress</p>
                          <h1>Analytics</h1>
                          <p>Track how you answer, how confident you feel, and what to revisit.</p>
                        </div>
                        <div className={analyticsStyles.pageControls}>
                          <div className={analyticsStyles.profileControl}>
                            <label htmlFor="analytics-profile">Study Profile</label>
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
                          {analytics && analytics.profileId === analyticsId && !error && (
                            <Link className="button secondary" href={"/history/profile/" + analytics.profileId}>View History</Link>
                          )}
                        </div>
                      </header>
                      {!analyticsId && <div className={analyticsStyles.panel}><p>Choose a study profile to see your recovery progress.</p></div>}
                      {error && <button className="button" type="button" onClick={() => setAnalyticsLoad(analyticsLoad + 1)}>Retry Analytics</button>}
                      {analyticsId && !error && (analytics?.profileId === analyticsId ? (
                        <div className={analyticsStyles.content} key={analyticsId}>
                          <StudentPerformance profileId={analyticsId} attempts={analytics.attempts} />
                          <StudentRecovery profileId={analyticsId} concepts={analytics.recovery}
                            onRefresh={() => setAnalyticsLoad(analyticsLoad + 1)} />
                        </div>
                      ) : <div className={analyticsStyles.loading} role="status">
                        <span className="visually-hidden">Loading analytics…</span>
                        <div /><div /><div />
                      </div>)}
                    </div>
                  )}

                  {section === "library" && (
                    <StudentLibrary
                      personal={false}
                      initialProfileId={route[1] || navigationProfile}
                      onProfileChange={handleProfileSelect}
                    />
                  )}

                  {section === "jee-main" && <JeeMain initialChapterId={route[1]} libraryHref={studentPath("library")} />}

                  {section === "practice" && (
                    <StudentLibrary
                      personal={true}
                      initialProfileId={route[1] || navigationProfile}
                      onProfileChange={handleProfileSelect}
                    />
                  )}

                  {section === "institute" && (
                    <StudentInstitutes
                      key={route[1] || "institute"}
                      initialProfileId={route[1] || navigationProfile}
                    />
                  )}

                  {section === "history" && <StudentHistory route={route.slice(1)} />}

                  {section === "web-practice" && <BrowserPractice route={route.slice(1)} />}

                  {section === "account" && (
                    <div className="account-container">
                      <AccountDevices account={account} />
                    </div>
                  )}

                  {!isHome && section !== "web-practice" && section !== "jee-main" && !navigation.some(([path]) => path === section) && (
                    <div className="not-found-state">
                      <h1>Page not found</h1>
                      <p>The requested page could not be found.</p>
                      <Link href="/" className="button primary">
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
      <ToastBanner />
    </div>
  );
}
