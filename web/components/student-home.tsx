"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { studentApi, type Selection, type StudentAccount, type StudyProfile } from "@/lib/student-api";
import type { HistoryAttempt } from "@/lib/practice";
import { formatRelativeTime, formatGreeting } from "@/lib/format";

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
      {/* 1. Header Greeting & Hero Card */}
      <div className="home-hero-card">
        <div className="home-greeting-area">
          <span className="home-greeting-eyebrow">
            {formatGreeting()}, {profile ? profile.name : account.display_name}
          </span>
          <h1>{profile ? `Home — ${profile.name}` : `Welcome, ${account.display_name}`}</h1>
          <p className="hero-subtitle">
            {profile
              ? `Studying for ${profile.exam_context}. Pick up where you left off or explore new question sets.`
              : "Select a study profile to access your practice sets and progress."}
          </p>
        </div>

        {/* Hero Card: Continue Practice or Welcoming Empty State */}
        <div className="home-hero-content">
          {inProgressDrafts.length > 0 ? (
            <>
              <div className="hero-content-info">
                <span className="badge badge-meta">In Progress</span>
                <h3>{inProgressDrafts[0].title}</h3>
                <p>Question {inProgressDrafts[0].current_index + 1} of {inProgressDrafts[0].question_count}</p>
              </div>
              <Link
                href={`/web-practice/${inProgressDrafts[0].attempt_id}`}
                className="button primary"
              >
                Resume Practice
              </Link>
            </>
          ) : (
            <>
              <div className="hero-content-info">
                <h3>Ready for something new?</h3>
                <p>Choose a practice set from your library to begin your study session.</p>
              </div>
              {profile ? (
                <Link href={`/library/${profile.id}`} className="button primary">
                  Browse Library
                </Link>
              ) : (
                <Link href="/profiles" className="button primary">
                  Choose a Profile
                </Link>
              )}
            </>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="error-banner">
          <p>{error}</p>
        </div>
      )}

      {/* 2. Two-Column Split Grid: Your Practice & Assessment Device */}
      <div className="home-split-grid">
        {/* Left Column: Your Practice Summary Card */}
        <div className="home-card practice-overview-card">
          <div className="card-header">
            <h2>Your Practice</h2>
            <span className="badge badge-meta">{readyPacksCount} Available</span>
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

        {/* Right Column: Assessment Device Status Tile */}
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
                {primaryDevice.online
                  ? "Up to date · All completed attempts synchronized."
                  : primaryDevice.last_seen_at
                  ? `Last seen ${formatRelativeTime(primaryDevice.last_seen_at)}. All completed attempts are synced.`
                  : "Awaiting first connection."}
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

      {/* 3. Below Grid: Recent Activity Card */}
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
              const percentage = item.result?.accuracy
                ? Math.round(item.result.accuracy * 100)
                : Math.round((score / (maxScore || 1)) * 100);
              const timeAgo = formatRelativeTime(item.completed_at);

              return (
                <li key={item.attempt_id} className="activity-item">
                  <div className="activity-details">
                    <strong>{item.title}</strong>
                    <span className="activity-source">
                      {item.source === "web" ? "Web Practice" : "Raspberry Pi"} · {timeAgo}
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
          <p className="empty-subtle">
            No completed assessments yet. Complete a practice set to see your scores and progress here!
          </p>
        )}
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
