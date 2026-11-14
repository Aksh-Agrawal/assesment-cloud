"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { deviceConnectionLabel, studentApi, type StudentAccount, type StudentDevice, type StudyProfile } from "@/lib/student-api";
import { useToast } from "@/components/toast";
import { formatRelativeTime } from "@/lib/format";

type Device = StudentDevice & {
  id: string;
  software_version: string | null;
  downloaded_sets: number | null;
  pending_attempts: number | null;
  sync_health: string | null;
  auto_sync_enabled?: boolean | null;
  pending_changes?: number;
};

export default function AccountDevices({ account, profiles }: { account: StudentAccount; profiles: StudyProfile[] }) {
  const { showToast } = useToast();
  const [deviceState, setDeviceState] = useState<{ devices: Device[] | null; error: string }>({ devices: null, error: "" });
  const requestId = useRef(0);
  const deviceCardHeading = useRef<HTMLHeadingElement>(null);
  const connectButton = useRef<HTMLButtonElement>(null);
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState<string | null>(null);

  const load = useCallback(async () => {
    const id = ++requestId.current;
    try {
      const devices = await studentApi<Device[]>("devices");
      if (id === requestId.current) setDeviceState({ devices, error: "" });
    } catch {
      if (id === requestId.current) {
        setDeviceState((current) => ({ ...current,
          error: current.devices ? "Device status could not be refreshed. The status shown may be out of date." : "Device status could not be loaded.",
        }));
      }
    }
  }, []);

  useEffect(() => {
    const initial = setTimeout(() => void load(), 0);
    const timer = setInterval(() => {
      if (!document.hidden) void load();
    }, 15000);

    return () => {
      requestId.current += 1;
      clearTimeout(initial);
      clearInterval(timer);
    };
  }, [load]);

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
  const { devices, error: deviceError } = deviceState;
  const canConnect = devices && (!devices.length || devices.some((d) => d.connection_state === "verification_required" || d.connection_state === "revoked"));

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

      {error && !preview && !confirmDisconnect && <p role="alert" className="error-banner">{error}</p>}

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
            <h2>Study Profiles</h2>
            <Link href="/profiles" className="button primary btn-sm">
              {activeProfiles.length ? "Manage profiles" : "Create a profile"}
            </Link>
          </div>
          <p className="help-text">{activeProfiles.length} of 3 active profiles. Profiles keep your practice and institute work together.</p>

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

          {activeProfiles.length >= 3 && (
              <p className="limit-reached-note">
                Profile limit reached. Archive an active profile to create or restore another.
              </p>
          )}
        </div>

        {/* Connected Raspberry Pi Card */}
        <div className="account-card device-card">
          <div className="card-header-flex">
            <h2 ref={deviceCardHeading} tabIndex={-1}>Raspberry Pi</h2>
            {(deviceError || devices?.length) ? <button
              type="button"
              className="button secondary btn-sm"
              disabled={busy}
              onClick={() => void act(load)}
            >
              {deviceError ? "Retry device status" : "Refresh device status"}
            </button> : null}
          </div>

          {deviceError && <p role="alert" className="error-banner">{deviceError}</p>}
          {!devices && !deviceError && (
            <div className="device-detail-box device-loading" role="status">
              <span className="visually-hidden">Checking for a connected Raspberry Pi.</span>
              <span aria-hidden="true" /><span aria-hidden="true" /><span aria-hidden="true" />
            </div>
          )}
          {devices?.map((d) => (
              <article key={d.id} className="device-detail-box">
                <div className="device-title-row">
                  <h3>{d.name}</h3>
                  <span className={`badge ${d.connection_state === "connected" && d.online ? "badge-success" : "badge-meta"}`} aria-live="polite">
                    {deviceConnectionLabel(d)}
                  </span>
                </div>

                <div className="device-meta-grid">
                  <div>
                    <span className="field-label">Last seen</span>
                    <p>{d.last_seen_at ? formatRelativeTime(d.last_seen_at) : "Awaiting first connection"}</p>
                  </div>
                  <div>
                    <span className="field-label">Software</span>
                    <p>{d.software_version || "Version unavailable"}</p>
                  </div>
                  <div>
                    <span className="field-label">Downloaded sets</span>
                    <p>{d.downloaded_sets ?? "Count unavailable"}</p>
                  </div>
                </div>

                <div className="sync-status-box">
                  <h3>Sync status</h3>
                  <p>
                    {d.pending_attempts == null ? "Attempt sync status unavailable"
                      : d.pending_attempts > 0 ? `${d.pending_attempts} completed attempts waiting to sync`
                      : "All completed attempts synced"}
                  </p>
                  <p>{d.pending_changes == null ? "Content sync status unavailable"
                    : d.pending_changes > 0 ? `${d.pending_changes} content changes pending` : "No content changes pending"}</p>
                  <p>Automatic sync: {d.auto_sync_enabled == null ? "Status unavailable" : d.auto_sync_enabled ? "On" : "Off"}</p>
                  <p className="sync-health-pill">
                    {d.sync_health === "OK"
                      ? "Device reports healthy"
                      : d.sync_health
                      ? "Needs attention"
                      : "Device health unavailable"}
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
            ))}

          {/* Connect Raspberry Pi section if not connected or needs connection */}
          {canConnect && (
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
                <button ref={connectButton} type="submit" className="button primary" disabled={busy || !code.trim()}>
                  Connect Raspberry Pi
                </button>
              </form>

              {preview && (
                <dialog aria-label="Confirm device connection" className="modal-card device-dialog"
                  ref={(dialog) => { if (dialog && !dialog.open) dialog.showModal(); }}
                  onCancel={(event) => { if (busy) event.preventDefault(); }}
                  onClose={() => {
                    setPreview("");
                    setError("");
                    connectButton.current?.focus();
                  }}>
                  <h3>Connect this Raspberry Pi?</h3>
                  <p>Device: {preview}</p>
                  {error && <p role="alert" className="error-banner">{error}</p>}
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
                          deviceCardHeading.current?.focus();
                        }, "Connection approved. Finish connecting on your Raspberry Pi.")
                      }
                    >
                      Connect
                    </button>
                    <button
                      type="button"
                      className="button secondary"
                      disabled={busy}
                      onClick={(event) => event.currentTarget.closest("dialog")?.close()}
                    >
                      Cancel
                    </button>
                  </div>
                </dialog>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Disconnect Confirmation Modal */}
      {confirmDisconnect && (
        <dialog className="modal-card device-dialog" aria-label="Confirm device disconnect"
          ref={(dialog) => { if (dialog && !dialog.open) {
            dialog.showModal();
            dialog.querySelector<HTMLButtonElement>("button:last-child")?.focus();
          } }}
          onCancel={(event) => { if (busy) event.preventDefault(); }}
          onClose={() => {
            setConfirmDisconnect(null);
            setError("");
          }}>
            <h3>Disconnect Raspberry Pi?</h3>
            <p>
              Are you sure you want to disconnect this device from your account?
            </p>
            <p className="modal-note">
              Completed attempts and local assessments on your Raspberry Pi will be retained.
            </p>
            {error && <p role="alert" className="error-banner">{error}</p>}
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
                    deviceCardHeading.current?.focus();
                  }, "Device disconnected.")
                }
              >
                Disconnect Device
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={busy}
                onClick={(event) => event.currentTarget.closest("dialog")?.close()}
              >
                Cancel
              </button>
            </div>
        </dialog>
      )}
    </section>
  );
}
