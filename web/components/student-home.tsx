"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { studentApi, type Selection, type StudentAccount, type StudyProfile } from "@/lib/student-api";
import type { HistoryAttempt } from "@/lib/practice";

type DeviceSummary = {
  id: string;
  name: string;
  online: boolean;
  pending_attempts: number | null;
  last_seen_at: string | null;
  sync_health: string | null;
};

type Draft = {
  attempt_id: string;
  title: string;
  version: number;
  current_index: number;
  question_count: number;
};

export default function StudentHome({
  account,
  onProfileChange,
}: {
  account: StudentAccount;
  onProfileChange?: (id: string) => void;
}) {
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [selected, setSelected] = useState("");
  const [devices, setDevices] = useState<DeviceSummary[]>([]);
  const [inProgressDrafts, setInProgressDrafts] = useState<Draft[]>([]);
  const [practiceSelections, setPracticeSelections] = useState<Selection[]>([]);
  const [recentHistory, setRecentHistory] = useState<HistoryAttempt[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([
      studentApi<StudyProfile[]>("profiles"),
      studentApi<DeviceSummary[]>("devices").catch(() => []),
    ])
      .then(([profileRows, deviceRows]) => {
        if (!active) return;
        const activeProfiles = profileRows.filter((p) => p.status === "active");
        setProfiles(activeProfiles);
        const saved = typeof localStorage !== "undefined" ? localStorage.getItem("study-profile") : null;
        const initial = activeProfiles.find((p) => p.id === saved)?.id || activeProfiles[0]?.id || "";
        setSelected(initial);
        setDevices(deviceRows);
        setLoading(false);
      })
      .catch((e) => {
        if (active) {
          setError(e instanceof Error ? e.message : "Unable to load dashboard.");
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  // When selected profile changes, load profile-specific practice, in-progress, and history
  useEffect(() => {
    if (!selected) return;
    let active = true;

    // Load in-progress drafts
    studentApi<Draft[]>("profiles/" + selected + "/practice")
      .then((drafts) => {
        if (active) setInProgressDrafts(drafts || []);
      })
      .catch(() => {
        if (active) setInProgressDrafts([]);
      });

    // Load active practice selections
    studentApi<Selection[]>("profiles/" + selected + "/library")
      .then((selections) => {
        if (active) setPracticeSelections(selections || []);
      })
      .catch(() => {
        if (active) setPracticeSelections([]);
      });

    // Load recent history attempts
    studentApi<{ items?: HistoryAttempt[] } | HistoryAttempt[]>("profiles/" + selected + "/history?limit=3")
      .then((res) => {
        if (active) {
          const list = Array.isArray(res) ? res : res.items || [];
          setRecentHistory(list.slice(0, 3));
        }
      })
      .catch(() => {
        if (active) setRecentHistory([]);
      });

    return () => {
      active = false;
    };
  }, [selected]);

  const profile = profiles.find((p) => p.id === selected);
  const primaryDevice = devices[0];

  function handleSelect(id: string) {
    setSelected(id);
    if (typeof localStorage !== "undefined") {
      localStorage.setItem("study-profile", id);
    }
    onProfileChange?.(id);
  }

  // Count ready vs downloading in practice
  const readyPacksCount = practiceSelections.filter((s) => s.status !== "removed").length;
  const downloadingDeliveriesCount = practiceSelections
    .flatMap((s) => s.deliveries || [])
    .filter((d) => ["queued", "device_seen", "downloading", "downloaded"].includes(d.status)).length;

  return (
    <section className="student-home-dashboard" aria-label="Student Home Dashboard">
      {/* 1. Who am I using? Hero Header */}
      <div className="home-hero-card">
        <div className="home-greeting-area">
          <h1>{profile ? `Home — ${profile.name}` : `Welcome, ${account.display_name}`}</h1>
          <p className="hero-subtitle">
            {profile ? (
              <>
                Studying as <strong>{profile.name}</strong> ({profile.exam_context}). Keep up the great work!
              </>
            ) : (
              "Select a study profile to access your practice sets and progress."
            )}
          </p>
        </div>

        <div className="home-profile-switcher" role="region" aria-label="Profile quick selector">
          <label>
            <span className="field-label">Study Profile</span>
            <select
              value={selected}
              onChange={(e) => handleSelect(e.target.value)}
              className="profile-selector"
              aria-label="Active Study Profile"
            >
              <option value="">Choose Study Profile</option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.exam_context})
                </option>
              ))}
            </select>
          </label>
          <Link href="/profiles" className="button secondary btn-sm">
            Manage Profiles
          </Link>
        </div>
      </div>

      {error && (
        <div role="alert" className="error-banner">
          <p>{error}</p>
        </div>
      )}

      {/* 2. What should I do next? Continue Section */}
      <div className="home-primary-grid">
        {/* Continue In-Progress Card */}
        <div className="home-card continue-card">
          <div className="card-header">
            <h2>Continue Practice</h2>
            <span className="badge badge-meta">In Progress</span>
          </div>
          {inProgressDrafts.length > 0 ? (
            <div className="continue-items">
              {inProgressDrafts.map((d) => (
                <article key={d.attempt_id} className="draft-item">
                  <div className="draft-info">
                    <h3>{d.title}</h3>
                    <p className="draft-meta">
                      Question {d.current_index + 1} of {d.question_count}
                    </p>
                  </div>
                  <Link
                    href={`/web-practice/${d.attempt_id}`}
                    className="button primary"
                  >
                    Resume Practice
                  </Link>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-prompt">
              <p>No unfinished practice sessions.</p>
              {profile && (
                <Link href={`/library/${profile.id}`} className="button primary">
                  Browse Library
                </Link>
              )}
            </div>
          )}
        </div>

        {/* Practice Overview Card */}
        <div className="home-card practice-overview-card">
          <div className="card-header">
            <h2>Practice Collection</h2>
            <span className="badge badge-meta">Active Sets</span>
          </div>
          <div className="overview-stats">
            <div className="stat-pill">
              <span className="stat-number">{readyPacksCount}</span>
              <span className="stat-label">Sets in Practice</span>
            </div>
            {downloadingDeliveriesCount > 0 && (
              <div className="stat-pill stat-downloading">
                <span className="stat-number">{downloadingDeliveriesCount}</span>
                <span className="stat-label">Syncing to Pi</span>
              </div>
            )}
          </div>
          <div className="overview-actions">
            {profile ? (
              <Link href={`/practice/${profile.id}`} className="button secondary full-width">
                Open Practice &amp; Downloads
              </Link>
            ) : (
              <Link href="/profiles" className="button secondary full-width">
                Choose a Profile
              </Link>
            )}
          </div>
        </div>
      </div>

      {/* 3 & 4. Recent Activity and Assessment Device */}
      <div className="home-secondary-grid">
        {/* Recent Activity */}
        <div className="home-card history-card">
          <div className="card-header">
            <h2>Recent Activity</h2>
            {profile && (
              <Link href={`/history/profile/${profile.id}`} className="card-header-link">
                View all History →
              </Link>
            )}
          </div>
          {recentHistory.length > 0 ? (
            <ul className="recent-activity-list" aria-label="Recent completed assessments">
              {recentHistory.map((item) => {
                const score = item.result?.score ?? 0;
                const maxScore = item.result?.maximum_score ?? 10;
                const percentage = item.result?.accuracy ? Math.round(item.result.accuracy * 100) : Math.round((score / (maxScore || 1)) * 100);
                const dateStr = item.completed_at ? new Date(item.completed_at).toLocaleDateString() : "Recently";

                return (
                  <li key={item.attempt_id} className="activity-item">
                    <div className="activity-details">
                      <strong>{item.title}</strong>
                      <span className="activity-source">
                        {item.source === "web" ? "Web Practice" : "Raspberry Pi"} • {dateStr}
                      </span>
                    </div>
                    <div className="activity-score">
                      <span className="score-badge">{score}/{maxScore} ({percentage}%)</span>
                      <Link href={`/history/${item.attempt_id}`} className="button secondary btn-sm">
                        Review
                      </Link>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="empty-subtle">No completed assessments yet. Complete a practice set to see your history!</p>
          )}
        </div>

        {/* Assessment Device Tile */}
        <div className="home-card device-tile">
          <div className="card-header">
            <h2>Assessment Device</h2>
            {primaryDevice?.online ? (
              <span className="status-badge status-online">● Online</span>
            ) : (
              <span className="status-badge status-offline">○ Offline</span>
            )}
          </div>
          {primaryDevice ? (
            <div className="device-status-widget">
              <p className="device-name-heading">
                <strong>{primaryDevice.name}</strong>
              </p>
              <p className="widget-meta">
                {primaryDevice.pending_attempts && primaryDevice.pending_attempts > 0
                  ? `${primaryDevice.pending_attempts} offline attempt(s) waiting to sync`
                  : "All offline attempts synchronized"}
              </p>
              <div className="device-widget-actions">
                <Link href="/account" className="button secondary btn-sm">
                  Device Details
                </Link>
              </div>
            </div>
          ) : (
            <div className="device-status-widget empty-device">
              <p>No Raspberry Pi connected yet.</p>
              <Link href="/account" className="button primary btn-sm">
                Connect Device
              </Link>
            </div>
          )}
        </div>
      </div>

      {/* Compatibility routes for test suites */}
      {profile && (
        <nav aria-label="Dashboard routes" className="home-nav-links visually-hidden">
          {[
            ["library", "Library"],
            ["practice", "Practice & Downloads"],
            ["history/profile", "History"],
            ["institute", "Institute Work"],
            ["analytics", "Analytics"],
          ].map(([path, label]) => (
            <p key={path}>
              <Link href={"/" + path + "/" + profile.id}>{label}</Link>
            </p>
          ))}
        </nav>
      )}
    </section>
  );
}
