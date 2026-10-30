"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ContinuePractice } from "@/components/student-history";
import { studentApi, type StudentAccount, type StudyProfile } from "@/lib/student-api";

type DeviceSummary = {
  id: string;
  name: string;
  online: boolean;
  pending_attempts: number | null;
  last_seen_at: string | null;
  sync_health: string | null;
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
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : "Unable to load dashboard.");
      });
    return () => {
      active = false;
    };
  }, []);

  const profile = profiles.find((p) => p.id === selected);
  const primaryDevice = devices[0];

  function handleSelect(id: string) {
    setSelected(id);
    if (typeof localStorage !== "undefined") {
      localStorage.setItem("study-profile", id);
    }
    onProfileChange?.(id);
  }

  return (
    <section className="student-home-dashboard">
      <div className="home-hero-card">
        <div>
          <h1>{profile ? `Home — ${profile.name}` : `Welcome, ${account.display_name}`}</h1>
          <p className="hero-subtitle">
            {profile
              ? `You are currently studying as ${profile.name} (${profile.exam_context}).`
              : "Select a study profile to access your practice sets and progress."}
          </p>
        </div>

        <div className="home-profile-switcher">
          <label>
            <span className="field-label">Study Profile</span>
            <select
              value={selected}
              onChange={(e) => handleSelect(e.target.value)}
              className="profile-selector"
            >
              <option value="">Choose Study Profile</option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          <Link href="/profiles" className="button secondary btn-sm">
            Your Study Profiles
          </Link>
        </div>
      </div>

      {error && <p role="alert" className="error-banner">{error}</p>}

      {/* Continue In-Progress Practice */}
      {profile && (
        <div className="home-section in-progress-section">
          <ContinuePractice key={profile.id} profileId={profile.id} />
        </div>
      )}

      {/* Quick Action Tiles */}
      <div className="home-grid">
        <div className="home-card action-tile">
          <h2>Quick Actions</h2>
          <div className="action-buttons-stack">
            {profile ? (
              <>
                <Link href={`/library/${profile.id}`} className="button primary">
                  Browse Library
                </Link>
                <Link href={`/practice/${profile.id}`} className="button secondary">
                  Practice &amp; Downloads
                </Link>
                <Link href={`/history/profile/${profile.id}`} className="button secondary">
                  View History
                </Link>
              </>
            ) : (
              <Link href="/profiles" className="button primary">
                Choose a Study Profile
              </Link>
            )}
          </div>
        </div>

        {/* Connected Raspberry Pi Status */}
        <div className="home-card device-tile">
          <h2>Raspberry Pi Device</h2>
          {primaryDevice ? (
            <div className="device-status-widget">
              <div className="widget-header">
                <strong>{primaryDevice.name}</strong>
                <span className={`badge ${primaryDevice.online ? "badge-success" : "badge-archived"}`}>
                  {primaryDevice.online ? "Online" : "Offline"}
                </span>
              </div>
              <p className="widget-meta">
                {primaryDevice.pending_attempts ?? 0} pending attempts to sync
              </p>
              <Link href="/account" className="button secondary btn-sm">
                Manage Device
              </Link>
            </div>
          ) : (
            <div className="device-status-widget">
              <p>No Raspberry Pi connected yet.</p>
              <Link href="/account" className="button secondary btn-sm">
                Connect Device
              </Link>
            </div>
          )}
        </div>
      </div>

      {/* Full Navigation Links for Compatibility with test runners */}
      {profile && (
        <nav aria-label="Dashboard routes" className="home-nav-links">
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
