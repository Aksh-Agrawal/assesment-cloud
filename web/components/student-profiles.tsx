"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useState } from "react";
import { studentApi, type StudyProfile } from "@/lib/student-api";
import { useToast } from "@/components/toast";

interface StudentProfilesProps {
  profiles: StudyProfile[];
  profileId?: string;
  selectedProfileId: string;
  onSelectProfile: (id: string) => void;
  onRefreshProfiles: () => Promise<void>;
  detailProfile: StudyProfile | null;
  setDetailProfile: (p: StudyProfile | null) => void;
}

export default function StudentProfiles({
  profiles,
  profileId,
  selectedProfileId,
  onSelectProfile,
  onRefreshProfiles,
  detailProfile,
  setDetailProfile,
}: StudentProfilesProps) {
  const router = useRouter();
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [confirmArchiveId, setConfirmArchiveId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [historyWarning, setHistoryWarning] = useState<string | null>(null);

  const activeProfiles = profiles.filter((p) => p.status === "active");
  const archivedProfiles = profiles.filter((p) => p.status === "archived");
  const isLimitReached = activeProfiles.length >= 3;

  async function handleSwitchProfile(p: StudyProfile) {
    onSelectProfile(p.id);
    showToast(`Switched to ${p.name}.`, "success");
  }

  async function handleSaveProfile(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const name = String(data.get("name") || "").trim();
    const exam_context = String(data.get("exam_context") || "").trim();

    if (!name || !exam_context) {
      setError("Please provide both profile name and exam context.");
      return;
    }

    setBusy(true);
    setError("");
    setMessage("");

    try {
      if (detailProfile) {
        const saved = await studentApi<StudyProfile>(`profiles/${detailProfile.id}`, "PATCH", {
          name,
          exam_context,
        });
        setDetailProfile(saved);
        setMessage("Study Profile saved.");
        showToast("Study Profile saved.", "success");
        await onRefreshProfiles();
      } else {
        if (isLimitReached) {
          setError("Profile limit reached: 3 / 3 active Study Profiles.");
          return;
        }
        const created = await studentApi<StudyProfile>("profiles", "POST", {
          name,
          exam_context,
        });
        setMessage("Study Profile created.");
        showToast("Study Profile created.", "success");
        onSelectProfile(created.id);
        await onRefreshProfiles();
        router.push(`/profiles/${created.id}`);
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Unable to save profile.";
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  async function handleArchive(id: string) {
    setBusy(true);
    setError("");
    try {
      const archived = await studentApi<StudyProfile>(`profiles/${id}/archive`, "POST");
      setMessage("Study Profile archived. History is retained.");
      showToast("Study Profile archived. History is retained.", "info");
      setConfirmArchiveId(null);
      if (detailProfile && detailProfile.id === id) {
        setDetailProfile(archived);
      }
      await onRefreshProfiles();
      // If the archived profile was selected, pick another active one
      if (selectedProfileId === id) {
        const remaining = activeProfiles.filter((p) => p.id !== id);
        if (remaining.length > 0) {
          onSelectProfile(remaining[0].id);
        }
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Unable to archive profile.";
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  async function handleRestore(id: string) {
    setBusy(true);
    setError("");
    try {
      const restored = await studentApi<StudyProfile>(`profiles/${id}/restore`, "POST");
      setMessage("Study Profile restored.");
      showToast("Study Profile restored.", "success");
      if (detailProfile && detailProfile.id === id) {
        setDetailProfile(restored);
      }
      await onRefreshProfiles();
      onSelectProfile(restored.id);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Unable to restore profile.";
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(id: string) {
    setBusy(true);
    setError("");
    setHistoryWarning(null);
    try {
      await studentApi(`profiles/${id}`, "DELETE");
      showToast("Study Profile permanently deleted.", "info");
      setConfirmDeleteId(null);
      await onRefreshProfiles();
      if (detailProfile && detailProfile.id === id) {
        router.push("/profiles");
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Unable to delete profile.";
      if (msg.includes("assessment history")) {
        setHistoryWarning(msg);
      } else {
        setError(msg);
      }
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  // DETAIL / MANAGE VIEW (/profiles/[id])
  if (profileId && detailProfile) {
    const isSelected = selectedProfileId === detailProfile.id;
    return (
      <section className="profile-detail-section">
        <div className="section-header">
          <div>
            <h1>{detailProfile.name}</h1>
            <p className="profile-context-badge">
              {detailProfile.exam_context} / {detailProfile.status}
              {isSelected && <span className="badge badge-success ml-2">Currently selected</span>}
            </p>
          </div>
          <div className="header-actions">
            {!isSelected && detailProfile.status === "active" && (
              <button
                type="button"
                className="button primary"
                disabled={busy}
                onClick={() => void handleSwitchProfile(detailProfile)}
              >
                Use this profile
              </button>
            )}
            <Link href="/profiles" className="button secondary">
              All profiles
            </Link>
          </div>
        </div>

        {error && <p role="alert" className="error-banner">{error}</p>}
        {message && <p role="status" className="status-banner">{message}</p>}
        {historyWarning && (
          <div role="alert" className="error-banner">
            <p><strong>Cannot Delete:</strong> {historyWarning}</p>
          </div>
        )}

        {/* Edit Form */}
        {detailProfile.status !== "archived" && (
          <div className="edit-profile-card">
            <h2>Edit Profile Details</h2>
            <form onSubmit={handleSaveProfile} className="profile-form">
              <label>
                <span className="field-label">Profile name</span>
                <input
                  name="name"
                  required
                  maxLength={200}
                  defaultValue={detailProfile.name}
                  disabled={busy}
                />
              </label>
              <label>
                <span className="field-label">Exam context</span>
                <input
                  name="exam_context"
                  required
                  maxLength={100}
                  placeholder="For example, NEET"
                  defaultValue={detailProfile.exam_context}
                  disabled={busy}
                />
              </label>
              <div className="form-action-bar">
                <button type="submit" className="button primary" disabled={busy}>
                  {busy ? "Saving..." : "Save profile"}
                </button>
              </div>
            </form>
          </div>
        )}

        {/* Profile Lifecycle Actions */}
        <div className="profile-lifecycle-card">
          <h2>Profile Management</h2>
          <p className="help-text">
            Active profiles count toward your 3-profile limit. Archiving a profile frees up a slot while
            safely preserving all completed assessment attempts and historical reports.
          </p>

          <div className="button-group">
            {detailProfile.status === "active" && (
              <button
                type="button"
                className="button secondary"
                disabled={busy}
                onClick={() => setConfirmArchiveId(detailProfile.id)}
              >
                Archive profile
              </button>
            )}

            {detailProfile.status === "archived" && (
              <button
                type="button"
                className="button primary"
                disabled={busy || isLimitReached}
                onClick={() => void handleRestore(detailProfile.id)}
              >
                {isLimitReached ? "Cannot restore (3 / 3 limit reached)" : "Restore profile"}
              </button>
            )}

            <button
              type="button"
              className="button danger"
              disabled={busy}
              onClick={() => setConfirmDeleteId(detailProfile.id)}
            >
              Delete profile
            </button>
          </div>
        </div>

        {/* Scoped Quick Links */}
        <div className="profile-links-card">
          <h2>Actions for {detailProfile.name}</h2>
          <div className="links-grid">
            <p>
              <Link href={`/practice/${detailProfile.id}`} className="nav-card-link">
                <strong>Practice &amp; Downloads</strong>
                <span>Continue practice and manage content on your Raspberry Pi.</span>
              </Link>
            </p>
            <p>
              <Link href={`/library/${detailProfile.id}`} className="nav-card-link">
                <strong>Browse Library</strong>
                <span>Discover official, sample, and private question sets.</span>
              </Link>
            </p>
            <p>
              <Link href={`/history/profile/${detailProfile.id}`} className="nav-card-link">
                <strong>Study Profile History</strong>
                <span>Review completed assessment results and answer breakdowns.</span>
              </Link>
            </p>
          </div>
          <p className="device-sync-note">
            <Link href="/account">Account &amp; Devices</Link> — Profiles sync automatically to your connected Raspberry Pi.
          </p>
        </div>

        {/* Confirmation Modals */}
        {confirmArchiveId && (
          <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="Confirm profile archive">
            <div className="modal-card">
              <h3>Archive Study Profile?</h3>
              <p>
                Are you sure you want to archive <strong>{detailProfile.name}</strong>?
              </p>
              <p className="modal-note">
                This profile will disappear from your active picker, but all historical attempts and evidence
                will remain completely intact. You will free up an active profile slot.
              </p>
              <div className="modal-actions">
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  onClick={() => void handleArchive(confirmArchiveId)}
                >
                  Archive
                </button>
                <button
                  type="button"
                  className="button"
                  disabled={busy}
                  onClick={() => setConfirmArchiveId(null)}
                >
                  Cancel
                </button>
              </div>
            </div>
          </div>
        )}

        {confirmDeleteId && (
          <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="Confirm profile deletion">
            <div className="modal-card">
              <h3>Delete Study Profile?</h3>
              <p>
                Are you sure you want to permanently delete <strong>{detailProfile.name}</strong>?
              </p>
              <p className="modal-note">
                Permanent deletion is only allowed if this profile has no assessment history. If attempts exist,
                please archive it instead to retain your records.
              </p>
              <div className="modal-actions">
                <button
                  type="button"
                  className="button danger"
                  disabled={busy}
                  onClick={() => void handleDelete(confirmDeleteId)}
                >
                  Delete permanently
                </button>
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  onClick={() => setConfirmDeleteId(null)}
                >
                  Cancel
                </button>
              </div>
            </div>
          </div>
        )}
      </section>
    );
  }

  // LIST VIEW (/profiles)
  return (
    <section className="profiles-list-section">
      <div className="section-header">
        <div>
          <h1>Your Study Profiles</h1>
          <p className="active-count-label">
            <strong>{activeProfiles.length} of 3 profiles</strong> active
          </p>
        </div>
      </div>

      {error && <p role="alert" className="error-banner">{error}</p>}
      {message && <p role="status" className="status-banner">{message}</p>}

      {/* Target Structure from Section 3 */}
      <div className="student-profiles-grid">
        {activeProfiles.map((p) => {
          const isSelected = selectedProfileId === p.id;
          return (
            <article key={p.id} className={`profile-card ${isSelected ? "profile-card-active" : ""}`}>
              <div className="profile-card-header">
                <h2>{p.name}</h2>
                <span className="profile-exam">{p.exam_context}</span>
              </div>
              <div className="profile-status-indicator">
                {isSelected ? (
                  <span className="badge badge-success">✓ Currently selected</span>
                ) : (
                  <span className="text-muted">Available</span>
                )}
              </div>

              <div className="profile-card-actions">
                {!isSelected ? (
                  <>
                    <button
                      type="button"
                      className="button primary"
                      disabled={busy}
                      onClick={() => void handleSwitchProfile(p)}
                    >
                      Use this profile
                    </button>
                    <Link href={`/profiles/${p.id}`} className="button secondary">
                      Manage
                    </Link>
                  </>
                ) : (
                  <Link href={`/profiles/${p.id}`} className="button primary">
                    Manage
                  </Link>
                )}
                {/* Keep accessible 'Open' link for existing test compatibility */}
                <Link href={`/profiles/${p.id}`} className="open-profile-compat">
                  Open
                </Link>
              </div>
            </article>
          );
        })}
      </div>

      {activeProfiles.length === 0 && (
        <div className="empty-state">
          <p>Create your first study profile to get started.</p>
        </div>
      )}

      {/* Create Profile Section */}
      <div className="create-profile-container">
        <h2>
          {!isLimitReached ? "+ Create Profile" : "3 / 3 profiles — Profile limit reached"}
        </h2>
        {!isLimitReached ? (
          <form onSubmit={handleSaveProfile} className="create-profile-form">
            <p className="form-helper">
              Add a study profile for a specific student, grade, or examination preparation.
            </p>
            <label>
              <span className="field-label">Profile name</span>
              <input
                name="name"
                required
                maxLength={200}
                placeholder="For example, Alex"
                disabled={busy}
              />
            </label>
            <label>
              <span className="field-label">Exam context</span>
              <input
                name="exam_context"
                required
                maxLength={100}
                placeholder="For example, NEET or Primary 6"
                disabled={busy}
              />
            </label>
            <button type="submit" className="button primary" disabled={busy}>
              {busy ? "Creating..." : "Create profile"}
            </button>
          </form>
        ) : (
          <p className="limit-reached-note">
            You have reached the maximum of 3 active study profiles. To create or restore another profile,
            please archive one of your existing active profiles.
          </p>
        )}
      </div>

      {/* Archived Profiles Section */}
      {archivedProfiles.length > 0 && (
        <div className="archived-profiles-section">
          <h2>Archived Profiles ({archivedProfiles.length})</h2>
          <p className="help-text">
            Archived profiles do not count toward your active limit. Their assessment history is fully preserved.
          </p>
          <div className="student-profiles-grid">
            {archivedProfiles.map((p) => (
              <article key={p.id} className="profile-card profile-card-archived">
                <div className="profile-card-header">
                  <h2>{p.name}</h2>
                  <span className="badge badge-archived">Archived</span>
                </div>
                <p>{p.exam_context} / archived</p>
                <div className="profile-card-actions">
                  <button
                    type="button"
                    className="button secondary"
                    disabled={busy || isLimitReached}
                    onClick={() => void handleRestore(p.id)}
                  >
                    {isLimitReached ? "Capacity full" : "Restore"}
                  </button>
                  <Link href={`/profiles/${p.id}`} className="button secondary">
                    Manage
                  </Link>
                  <Link href={`/profiles/${p.id}`} className="open-profile-compat">
                    Open
                  </Link>
                </div>
              </article>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
