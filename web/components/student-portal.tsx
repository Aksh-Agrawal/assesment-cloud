"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useEffect, useState } from "react";
import StudentHome from "@/components/student-home";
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
  const [analytics, setAnalytics] = useState<{
    profileId: string;
    recovery: RecoveryConcept[];
    attempts: HistoryAttempt[];
  } | null>(null);
  const [analyticsLoad, setAnalyticsLoad] = useState(0);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [deviceOnline, setDeviceOnline] = useState(false);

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
          window.location.replace("/profiles");
          return;
        }
        const available = await studentApi<StudyProfile[]>("profiles");
        if (!active) return;
        setProfiles(available);
        studentApi<{ online?: boolean }[]>("devices")
          .then((devs) => {
            if (active && Array.isArray(devs)) {
              setDeviceOnline(devs.some((d) => Boolean(d.online)));
            }
          })
          .catch(() => {});
        const preferred = routeProfile || (typeof localStorage !== "undefined" ? localStorage.getItem("study-profile") : null);
        const selected =
          available.find((p) => p.id === preferred && p.status === "active") ||
          available.find((p) => p.status === "active");
        setRememberedProfile(selected?.id || "");
        if (selected && typeof localStorage !== "undefined") {
          localStorage.setItem("study-profile", selected.id);
        }
        if (analyticsId) {
          setError("");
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
          } else {
            const list = await studentApi<StudyProfile[]>("profiles");
            if (active) setProfiles(list);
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
        showToast(msg, "error");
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
      window.location.replace("/profiles");
    });
  }

  function saveProfile(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void perform(async () => {
      const saved = await studentApi<StudyProfile>(
        profile ? "profiles/" + profile.id : "profiles",
        profile ? "PATCH" : "POST",
        { name: data.get("name"), exam_context: data.get("exam_context") },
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
    profiles.find((p) => p.id === navigationProfile) ||
    activeProfiles[0];

  return (
    <div className="student-site">
      <a className="skip-link" href="#student-content">
        Skip to content
      </a>

      {/* Top Header */}
      <header className="student-header">
        <div className="header-inner">
          <div className="header-brand-group">
            {!authPage && (
              <button
                type="button"
                className="mobile-nav-toggle"
                aria-label="Toggle navigation menu"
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
                className={`nav-tab ${(section === "" || section === "home") ? "active" : ""}`}
                aria-current={(section === "" || section === "home") ? "page" : undefined}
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
                Practice <span className="visually-hidden">&amp; Downloads</span>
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

              <Link href="/account" className="device-pill-indicator" title="Connected Assessment Device">
                <span
                  className={`device-dot ${deviceOnline ? "dot-online" : "dot-offline"}`}
                  aria-hidden="true"
                />
                <span>Device</span>
              </Link>

              <Link
                href="/profiles"
                className={`utility-link ${section === "profiles" ? "utility-link-active" : ""}`}
                aria-current={section === "profiles" ? "page" : undefined}
              >
                Profiles
              </Link>
              <Link
                href="/account"
                className={`utility-link ${section === "account" ? "utility-link-active" : ""}`}
                aria-current={section === "account" ? "page" : undefined}
              >
                Account &amp; Devices
              </Link>
              <Link
                href={studentPath("institute")}
                className={`utility-link ${section === "institute" ? "utility-link-active" : ""}`}
                aria-current={section === "institute" ? "page" : undefined}
              >
                Institute
              </Link>
              <Link
                href={studentPath("analytics")}
                className={`utility-link ${section === "analytics" ? "utility-link-active" : ""}`}
                aria-current={section === "analytics" ? "page" : undefined}
              >
                Analytics
              </Link>
              <div className="header-divider" aria-hidden="true" />
              <Link href="/teaching" className="utility-link external-portal-link">
                Teaching
              </Link>
              <Link href="/staff/login" className="utility-link external-portal-link">
                Staff
              </Link>
            </div>
          )}
        </div>
      </header>

      {/* Mobile Drawer Navigation (Only displayed when open on mobile/tablet) */}
      {!authPage && (
        <nav
          className={`student-mobile-nav ${mobileMenuOpen ? "student-mobile-nav-open" : ""}`}
          aria-label="Student mobile navigation"
        >
          {navigation.map(([path, label]) => (
            <Link
              key={path}
              href={studentPath(path)}
              aria-current={section === path ? "page" : undefined}
              className={`nav-item ${section === path ? "nav-item-active" : ""}`}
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
        <main id="student-content" className="student-main auth-container">
          <div className="auth-card">
            <h1>{section === "register" ? "Create your student account" : "Student login"}</h1>
            <p className="auth-subtitle">Keep your study profiles together, wherever you learn.</p>
            {error && <p role="alert" className="error-banner">{error}</p>}
            <form onSubmit={authenticate} className="auth-form">
              {section === "register" && (
                <label>
                  <span className="field-label">Display name</span>
                  <input name="display_name" required maxLength={200} autoComplete="name" />
                </label>
              )}
              <label>
                <span className="field-label">Email</span>
                <input name="email" type="email" required maxLength={255} autoComplete="email" />
              </label>
              <label>
                <span className="field-label">Password</span>
                <input
                  name="password"
                  type="password"
                  required
                  minLength={section === "register" ? 12 : 1}
                  maxLength={256}
                  autoComplete={section === "register" ? "new-password" : "current-password"}
                />
              </label>
              <button disabled={busy} className="button primary full-width">
                {busy ? "Please wait..." : section === "register" ? "Create account" : "Log in"}
              </button>
            </form>
            <p className="auth-switch-link">
              <Link href={section === "register" ? "/login" : "/register"}>
                {section === "register" ? "Already have an account? Log in" : "Create a student account"}
              </Link>
            </p>
          </div>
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
                  {/* Account / Active Profile summary lines for backwards compatibility */}
                  <p className="visually-hidden">
                    Signed in as: {account.display_name} ({account.email})
                  </p>
                  {navigationProfile && (
                    <p className="visually-hidden">
                      Study Profile:{" "}
                      {profile?.name ||
                        profiles.find((p) => p.id === navigationProfile)?.name ||
                        "Selected in page below"}{" "}
                      <Link href="/profiles">Change</Link>
                    </p>
                  )}

                  {(section === "" || section === "home") && (
                    <StudentHome account={account} onProfileChange={setRememberedProfile} />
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
                          <form key="new" onSubmit={saveProfile} className="create-profile-form">
                            <label>
                              <span className="field-label">Profile name</span>
                              <input name="name" required maxLength={200} disabled={busy} placeholder="e.g. NEET Prep" />
                            </label>
                            <label>
                              <span className="field-label">Exam context</span>
                              <input
                                name="exam_context"
                                required
                                maxLength={100}
                                placeholder="For example, NEET"
                                disabled={busy}
                              />
                            </label>
                            <button disabled={busy} className="button primary">
                              {busy ? "Please wait..." : "Create profile"}
                            </button>
                          </form>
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
                        <form key={profile.id} onSubmit={saveProfile} className="edit-profile-form">
                          <label>
                            Profile name
                            <input
                              name="name"
                              required
                              maxLength={200}
                              defaultValue={profile.name}
                              disabled={busy}
                            />
                          </label>
                          <label>
                            Exam context
                            <input
                              name="exam_context"
                              required
                              maxLength={100}
                              placeholder="For example, NEET"
                              defaultValue={profile.exam_context}
                              disabled={busy}
                            />
                          </label>
                          <button disabled={busy} className="button primary">
                            {busy ? "Saving..." : "Save profile"}
                          </button>
                        </form>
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

                  {section !== "web-practice" && !navigation.some(([path]) => path === section) && (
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
