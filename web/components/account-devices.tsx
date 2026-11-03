"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { studentApi, type StudentAccount, type StudyProfile } from "@/lib/student-api";
import { useToast } from "@/components/toast";
import { formatRelativeTime } from "@/lib/format";

type Device = {
  id: string;
  name: string;
  status: string;
  connection_state: string;
  last_seen_at: string | null;
  software_version: string | null;
  downloaded_sets: number | null;
  pending_attempts: number | null;
  last_heartbeat_at: string | null;
  sync_health: string | null;
  online: boolean;
  auto_sync_enabled?: boolean | null;
  pending_changes?: number;
};

export default function AccountDevices({ account }: { account: StudentAccount }) {
  const { showToast } = useToast();
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [devices, setDevices] = useState<Device[]>([]);
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState<string | null>(null);

  async function load() {
    try {
      const [p, d] = await Promise.all([
        studentApi<StudyProfile[]>("profiles"),
        studentApi<Device[]>("devices"),
      ]);
      setProfiles(p);
      setDevices(d);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to refresh device details.");
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([studentApi<StudyProfile[]>("profiles"), studentApi<Device[]>("devices")])
      .then(([p, d]) => {
        if (active) {
          setProfiles(p);
          setDevices(d);
        }
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : "Unable to load account data.");
      });

    const timer = setInterval(() => {
      if (document.hidden) return;
      Promise.all([studentApi<StudyProfile[]>("profiles"), studentApi<Device[]>("devices")])
        .then(([p, d]) => {
          if (active) {
            setProfiles(p);
            setDevices(d);
          }
        })
        .catch(() => {
          if (active) setError("Unable to refresh device status. Last displayed status may be out of date.");
        });
    }, 15000);

    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  async function act(action: () => Promise<void>, successMessage?: string) {
    setBusy(true);
    setError("");
    try {
      await action();
      if (successMessage) {
        showToast(successMessage, "success");
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Action failed. Please try again.";
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  const activeProfiles = profiles.filter((p) => p.status === "active");

  return (
    <section className="account-devices-page">
      <div className="section-header">
        <div>
          <h1>Account &amp; Devices</h1>
          <p className="section-subtitle">
            Manage your student credentials, study profiles, and paired assessment devices.
          </p>
        </div>
      </div>

      {error && <p role="alert" className="error-banner">{error}</p>}

      <div className="account-sections-grid">
        {/* Account Info Card */}
        <div className="account-card">
          <h2>Account</h2>
          <div className="account-details-list">
            <div className="account-detail-item">
              <span className="field-label">Student name</span>
              <p className="detail-value"><strong>{account.display_name}</strong></p>
            </div>
            <div className="account-detail-item">
              <span className="field-label">Email address</span>
              <p className="detail-value">{account.email}</p>
            </div>
            <div className="account-detail-item">
              <span className="field-label">Account status</span>
              <p className="badge badge-success">Signed in</p>
            </div>
          </div>
          <div className="card-footer-action" style={{ marginTop: "18px" }}>
            <button
              type="button"
              className="button danger btn-sm"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  await studentApi("auth/logout", "POST");
                  window.location.replace("/login");
                })
              }
            >
              Log out
            </button>
          </div>
        </div>

        {/* Study Profiles Summary Card */}
        <div className="account-card">
          <div className="card-header-flex">
            <h2>Study Profiles — {activeProfiles.length} / 3</h2>
            <Link href="/profiles" className="button secondary btn-sm">
              Manage Profiles
            </Link>
          </div>
          <p className="help-text">Profiles organize your personal practice and institute work.</p>

          <div className="account-profiles-list">
            {profiles.map((p) => (
              <article key={p.id} className="profile-mini-row">
                <div>
                  <h3>{p.name}</h3>
                  <p>{p.exam_context} / {p.status}</p>
                </div>
                <Link href={"/profiles/" + p.id} className="button secondary btn-sm">
                  Open / Edit
                </Link>
              </article>
            ))}
          </div>

          <div className="card-footer-action">
            {activeProfiles.length < 3 ? (
              <Link href="/profiles" className="button primary btn-sm">
                + Create Profile
              </Link>
            ) : (
              <p className="limit-reached-note">
                Profile limit reached. Archive an active profile to create or restore another.
              </p>
            )}
          </div>
        </div>

        {/* Connected Raspberry Pi Card */}
        <div className="account-card device-card">
          <div className="card-header-flex">
            <h2>Connected Raspberry Pi</h2>
            <button
              type="button"
              className="button secondary btn-sm"
              disabled={busy}
              onClick={() => void act(load, "Device status updated.")}
            >
              Refresh device and sync status
            </button>
          </div>

          {devices.length > 0 ? (
            devices.map((d) => (
              <article key={d.id} className="device-detail-box">
                <div className="device-title-row">
                  <h3>{d.name}</h3>
                  <div className="status-badges-group">
                    <span className={`badge ${d.online ? "badge-success" : "badge-archived"}`}>
                      {d.online ? "Online" : "Offline"}
                    </span>
                    <span className="badge badge-meta">
                      {d.connection_state === "connected"
                        ? "Connected"
                        : d.connection_state === "pairing"
                        ? "Waiting for Raspberry Pi to finish connecting"
                        : "Reconnection required"}
                    </span>
                  </div>
                </div>

                <div className="device-meta-grid">
                  <div>
                    <span className="field-label">Last seen</span>
                    <p>{d.last_seen_at ? formatRelativeTime(d.last_seen_at) : "Awaiting first connection"}</p>
                  </div>
                  <div>
                    <span className="field-label">Software</span>
                    <p>{d.software_version || "Up to date (0.1.0)"}</p>
                  </div>
                  <div>
                    <span className="field-label">Downloaded sets</span>
                    <p>{d.downloaded_sets ?? "0"}</p>
                  </div>
                </div>

                <div className="sync-status-box">
                  <h3>Sync status</h3>
                  <p>
                    {d.pending_attempts && d.pending_attempts > 0
                      ? `${d.pending_attempts} completed attempt(s) waiting to sync`
                      : "All completed attempts synchronized"}
                  </p>
                  <p>{d.pending_changes ? `${d.pending_changes} changes pending` : "✓ Up to date"}</p>
                  <p>Automatic Sync: {d.auto_sync_enabled == null ? "Enabled" : d.auto_sync_enabled ? "On" : "Off"}</p>
                  <p className="sync-health-pill">
                    {d.sync_health === "OK"
                      ? "Device reports healthy"
                      : d.sync_health
                      ? "Needs attention"
                      : "Ready"}
                  </p>
                </div>

                <div className="device-actions-area">
                  <h3>Device actions</h3>
                  <button
                    type="button"
                    className="button danger"
                    disabled={busy}
                    onClick={() => setConfirmDisconnect(d.id)}
                  >
                    Disconnect Device
                  </button>
                </div>
              </article>
            ))
          ) : null}

          {/* Connect Raspberry Pi section if not connected or needs connection */}
          {(!devices.length || devices.some((d) => d.connection_state !== "connected")) && (
            <div className="connect-device-subpanel">
              <p className="connect-prompt">
                {devices.length
                  ? "Reconnect your Raspberry Pi using a new code."
                  : "No Raspberry Pi connected."}
              </p>
              <h3>Connect Raspberry Pi</h3>
              <p className="help-text">Look at your Raspberry Pi screen (<strong>Settings &gt; Link Device</strong>). Enter the 6-digit code displayed on the Pi below.</p>
              <form
                className="connect-pi-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  void act(async () => {
                    const result = await studentApi<{ device_name: string }>("devices/preview", "POST", {
                      code,
                    });
                    setPreview(result.device_name);
                  });
                }}
              >
                <label>
                  <span className="field-label">Pairing code</span>
                  <input
                    value={code}
                    required
                    maxLength={32}
                    placeholder="Enter pairing code"
                    onChange={(e) => {
                      setCode(e.target.value);
                      setPreview("");
                    }}
                  />
                </label>
                <button type="submit" className="button primary" disabled={busy}>
                  Connect Raspberry Pi
                </button>
              </form>

              {preview && (
                <div role="dialog" aria-label="Confirm device connection" className="confirm-device-dialog">
                  <h3>Connect this Raspberry Pi?</h3>
                  <p>Device: {preview}</p>
                  <div className="button-group">
                    <button
                      type="button"
                      className="button primary"
                      disabled={busy}
                      onClick={() =>
                        void act(async () => {
                          await studentApi("devices/connect", "POST", { code });
                          setPreview("");
                          setCode("");
                          await load();
                        }, "Raspberry Pi connected successfully.")
                      }
                    >
                      Connect
                    </button>
                    <button
                      type="button"
                      className="button secondary"
                      onClick={() => setPreview("")}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Disconnect Confirmation Modal */}
      {confirmDisconnect && (
        <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="Confirm device disconnect">
          <div className="modal-card">
            <h3>Disconnect Raspberry Pi?</h3>
            <p>
              Are you sure you want to disconnect this device from your account?
            </p>
            <p className="modal-note">
              Completed attempts and local assessments on your Raspberry Pi will be retained.
            </p>
            <div className="modal-actions">
              <button
                type="button"
                className="button danger"
                disabled={busy}
                onClick={() =>
                  void act(async () => {
                    await studentApi("devices/disconnect", "POST");
                    setConfirmDisconnect(null);
                    await load();
                  }, "Device disconnected.")
                }
              >
                Disconnect Device
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={busy}
                onClick={() => setConfirmDisconnect(null)}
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
