"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useEffect, useState } from "react";
import StudentUploads from "@/components/student-uploads";
import { ContinuePractice } from "@/components/student-history";
import { useToast } from "@/components/toast";
import {
  studentApi,
  type DeviceLink,
  type Pack,
  type Selection,
  type StudyProfile,
} from "@/lib/student-api";

const statusLabel: Record<string, string> = {
  queued: "Queued",
  device_seen: "Device received",
  downloading: "Downloading",
  downloaded: "Installing",
  installed: "Ready on Pi",
  failed: "Failed - retry",
  removed: "Removed from Pi",
  removal_requested: "Waiting for Raspberry Pi",
  removing: "Removing locally",
  revoked: "Link revoked",
  unavailable: "Unavailable",
};

interface StudentLibraryProps {
  personal: boolean;
  initialProfileId?: string;
  onProfileChange?: (id: string) => void;
}

export default function StudentLibrary({ personal, initialProfileId, onProfileChange }: StudentLibraryProps) {
  const router = useRouter();
  const { showToast } = useToast();
  const [tab, setTab] = useState<"browse" | "sample" | "selected" | "uploads" | "institute">("browse");
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [profileId, setProfileId] = useState(initialProfileId || "");
  const [items, setItems] = useState<Pack[]>([]);
  const [selections, setSelections] = useState<Selection[]>([]);
  const [links, setLinks] = useState<DeviceLink[]>([]);
  const [details, setDetails] = useState<Pack[] | null>(null);
  const [filter, setFilter] = useState({ search: "", subject: "", chapter: "" });
  const [next, setNext] = useState<number | null>(null);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [cardErrors, setCardErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [sendingTo, setSendingTo] = useState("");
  const [addingId, setAddingId] = useState("");
  const [locallyAdded, setLocallyAdded] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  const base = "profiles/" + profileId;

  // Load profiles
  useEffect(() => {
    let active = true;
    studentApi<StudyProfile[]>("profiles")
      .then((rows) => {
        if (!active) return;
        const available = rows.filter((p) => p.status === "active");
        setProfiles(available);
        const saved = typeof localStorage === "undefined" ? null : localStorage.getItem("study-profile");
        const chosenId = initialProfileId || available.find((p) => p.id === saved)?.id || available[0]?.id || "";
        setProfileId(chosenId);
        if (chosenId && typeof localStorage !== "undefined") {
          localStorage.setItem("study-profile", chosenId);
        }
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : "Unable to load profiles.");
      });
    return () => {
      active = false;
    };
  }, [initialProfileId]);

  // Load library items & selections
  useEffect(() => {
    let active = true;
    async function load() {
      setBusy(true);
      setError("");
      try {
        const query = new URLSearchParams({ ...filter, offset: String(offset), limit: "50" });
        if (profileId) query.set("profile_id", profileId);
        const [catalog, chosen, devices] = await Promise.all([
          studentApi<{ items: Pack[]; next_offset: number | null }>("library?" + query),
          profileId ? studentApi<Selection[]>(base + "/library") : Promise.resolve([]),
          profileId ? studentApi<DeviceLink[]>(base + "/links") : Promise.resolve([]),
        ]);
        if (active) {
          setItems(catalog.items);
          setNext(catalog.next_offset);
          setSelections(chosen);
          setLinks(devices.filter((d) => d.status === "linked"));
        }
      } catch (e) {
        if (active) {
          setItems([]);
          setSelections([]);
          setLinks([]);
          setError(e instanceof Error ? e.message : "Unable to load your library.");
        }
      } finally {
        if (active) setBusy(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [profileId, base, filter, offset, revision]);

  // Poll only selections with active device work, never the whole catalogue.
  const activeIds = selections.filter((s) => s.deliveries.some((d) =>
    !["installed", "removed", "failed", "revoked", "unavailable"].includes(d.status)
  )).map((s) => s.id).join(",");
  useEffect(() => {
    if (!profileId || !activeIds || typeof window === "undefined") return;
    let active = true;
    const timer = setInterval(() => {
      if (document.hidden) return;
      void studentApi<Selection[]>(base + "/library/operations?ids=" + encodeURIComponent(activeIds))
        .then((updated) => {
          if (!active) return;
          if (updated.some((s) => s.status === "removed" && s.deliveries.every((d) => d.status === "removed"))) {
            setMessage("Removed from Practice and Raspberry Pi.");
            const removed = new Set(updated.filter((s) => s.status === "removed" &&
              s.deliveries.every((d) => d.status === "removed")).map((s) => s.set_id));
            setLocallyAdded((previous) => new Set([...previous].filter((id) => !removed.has(id))));
          }
          setSelections((previous) => previous.map((s) => updated.find((u) => u.id === s.id) || s)
            .filter((s) => s.status !== "removed" || s.deliveries.some((d) => d.status !== "removed")));
        }).catch(() => {}); // Retain last acknowledged state during network loss.
    }, 3000);
    return () => { active = false; clearInterval(timer); };
  }, [profileId, base, activeIds]);

  async function act(action: () => Promise<void>, success: string) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await action();
      if (success) {
        setMessage(success);
      }
      setRevision((v) => v + 1);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Unable to update library.";
      setError(msg);
      showToast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  async function handleAdd(pack: Pack) {
    if (!profileId) {
      setError("Please choose a study profile first.");
      return;
    }
    setAddingId(pack.set_id);
    setCardErrors((prev) => ({ ...prev, [pack.set_id]: "" }));
    try {
      await studentApi(base + "/library", "POST", { set_id: pack.set_id });
      setLocallyAdded((prev) => new Set([...prev, pack.set_id]));
      setMessage("Added to Practice.");
      showToast(`Added to Practice: ${pack.title}`, "success", {
        label: "View in Practice",
        href: `/practice/${profileId}`,
      });
      setRevision((v) => v + 1);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Couldn’t add this set to Practice. Try again.";
      setCardErrors((prev) => ({ ...prev, [pack.set_id]: msg }));
      showToast(msg, "error");
    } finally {
      setAddingId("");
    }
  }

  function handleProfileSelect(id: string) {
    setProfileId(id);
    if (id && typeof localStorage !== "undefined") {
      localStorage.setItem("study-profile", id);
    }
    onProfileChange?.(id);
    if (id) {
      router.push("/" + (personal ? "practice" : "library") + "/" + id);
    }
    setDetails(null);
    setOffset(0);
    setMessage("");
    setCardErrors({});
    setLocallyAdded(new Set());
  }

  const chosenMap = new Map(selections.map((s) => [s.set_id, s]));

  const rows = personal || tab === "selected"
    ? selections.map((s) => s.pack).filter((p): p is Pack => p !== null)
    : items;

  const currentProfile = profiles.find((p) => p.id === profileId);

  return (
    <section className="student-library-page">
      {/* Page Title & Purpose Subtitle */}
      <div className="section-header">
        <div>
          <h1>{personal ? "Practice & Downloads" : "Library"}</h1>
          <p className="section-subtitle">
            {personal
              ? "Continue practice and manage downloaded content for your selected Study Profile."
              : "Discover available question sets to practice across official curriculum, sample content, and your uploads."}
          </p>
        </div>
      </div>

      {/* Profile Selector Context */}
      <div className="profile-context-bar">
        <label className="profile-select-label">
          <span className="field-label">Study profile</span>
          <select
            value={profileId}
            onChange={(e) => handleProfileSelect(e.target.value)}
            disabled={busy}
            className="profile-selector"
          >
            <option value="">Choose a study profile</option>
            {profiles.map((p) => (
              <option value={p.id} key={p.id}>
                {p.name} ({p.exam_context})
              </option>
            ))}
          </select>
        </label>
        {currentProfile && (
          <span className="active-profile-pill">
            Studying as: <strong>{currentProfile.name}</strong>
          </span>
        )}
      </div>

      {!profiles.length && (
        <div className="empty-state">
          <p>
            <Link href="/profiles">Create a study profile</Link> to select and practice content.
          </p>
        </div>
      )}

      {/* Cross-page Link */}
      {profileId && (
        <p className="page-switch-link">
          <Link href={"/" + (personal ? "library" : "practice") + "/" + profileId} className="button secondary">
            {personal ? "Browse Library" : "Open Practice & Downloads"}
          </Link>
        </p>
      )}

      {/* Discovery Tabs (Only on Library Discovery page) */}
      {!personal && (
        <nav aria-label="Library sections" className="library-tabs-nav">
          <button
            type="button"
            className={`tab-chip ${tab === "browse" ? "tab-chip-active" : ""}`}
            onClick={() => {
              setTab("browse");
              setFilter({ search: "", subject: "", chapter: "" });
              setOffset(0);
            }}
          >
            All
          </button>
          <button
            type="button"
            className={`tab-chip ${tab === "sample" ? "tab-chip-active" : ""}`}
            onClick={() => {
              setTab("sample");
              setFilter({ search: "Sample", subject: "", chapter: "" });
              setOffset(0);
            }}
          >
            Sample Content
          </button>
          <button
            type="button"
            className={`tab-chip ${tab === "selected" ? "tab-chip-active" : ""}`}
            onClick={() => {
              setTab("selected");
              setOffset(0);
            }}
          >
            My Library
          </button>
          <button
            type="button"
            className={`tab-chip ${tab === "uploads" ? "tab-chip-active" : ""}`}
            onClick={() => {
              setTab("uploads");
              setOffset(0);
            }}
          >
            My Uploads
          </button>
        </nav>
      )}

      {/* My Uploads Subview */}
      {!personal && tab === "uploads" ? (
        <StudentUploads profileId={profileId} />
      ) : (
        <>
          {/* Filter Form for Browse & Sample */}
          {!personal && (
            <form
              className="library-filter-form"
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                setOffset(0);
                setFilter({
                  search: String(f.get("search") || ""),
                  subject: String(f.get("subject") || ""),
                  chapter: String(f.get("chapter") || ""),
                });
              }}
            >
              <div className="filter-grid">
                <label>
                  <span className="field-label">Search title</span>
                  <input
                    name="search"
                    maxLength={200}
                    placeholder="Search by title (e.g. Cell)"
                    defaultValue={filter.search}
                  />
                </label>
                <label>
                  <span className="field-label">Subject</span>
                  <input
                    name="subject"
                    placeholder="For example, Biology"
                    defaultValue={filter.subject}
                  />
                </label>
                <label>
                  <span className="field-label">Chapter</span>
                  <input
                    name="chapter"
                    placeholder="For example, Cells"
                    defaultValue={filter.chapter}
                  />
                </label>
              </div>
              <div className="filter-actions">
                <button type="submit" disabled={busy} className="button primary">
                  Filter library
                </button>
                {(filter.search || filter.subject || filter.chapter) && (
                  <button
                    type="button"
                    className="button secondary"
                    disabled={busy}
                    onClick={() => {
                      setFilter({ search: "", subject: "", chapter: "" });
                      setOffset(0);
                    }}
                  >
                    Clear filters
                  </button>
                )}
              </div>
            </form>
          )}

          {error && <p role="alert" className="error-banner">{error}</p>}
          {message && <p role="status" className="status-banner">{message}</p>}

          {/* Practice & Downloads: In-progress practice attempts */}
          {personal && profileId && !error && (
            <div className="practice-continue-container">
              <ContinuePractice key={profileId} profileId={profileId} />
            </div>
          )}

          {busy && <p role="status" className="loading-status">Updating your library...</p>}

          {/* Empty States */}
          {!busy && !rows.length && (
            <div className="empty-state">
              <p>
                {personal
                  ? "No available packs in your personal library."
                  : tab === "sample"
                  ? "No sample question sets found."
                  : "No matching published content."}
              </p>
              {personal ? (
                <div className="empty-state-actions">
                  <p className="empty-state-hint">
                    Browse the Library to add question sets to this profile&apos;s practice list.
                  </p>
                  <Link href={`/library/${profileId}`} className="button primary">
                    Browse Library
                  </Link>
                </div>
              ) : (
                <div className="empty-state-actions">
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => {
                      setFilter({ search: "Sample", subject: "", chapter: "" });
                      setTab("sample");
                    }}
                  >
                    Try Sample Content
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Unavailable selections in personal */}
          {personal && selections.some((s) => !s.pack) && (
            <p className="warning-banner">
              Some selected content is currently unavailable. Your history is retained.
            </p>
          )}

          {personal &&
            selections
              .filter((s) => !s.pack)
              .map((s) => (
                <article className="content-card card-unavailable" key={s.id}>
                  <h2>{s.set_id}</h2>
                  <p className="status-pill status-unavailable">Unavailable</p>
                  <button
                    type="button"
                    className="button danger"
                    disabled={busy}
                    onClick={() =>
                      void act(async () => {
                        await studentApi(base + "/library/" + s.id, "DELETE");
                      }, "Selection removed.")
                    }
                  >
                    Remove from My Library
                  </button>
                </article>
              ))}

          {/* Content Cards Grid */}
          <div className="student-profiles">
            {rows.map((pack) => {
              const selection = chosenMap.get(pack.set_id);
              const isSelected = Boolean(selection || locallyAdded.has(pack.set_id));
              const isSample =
                pack.set_id.startsWith("demo-sample-") ||
                pack.title.toLowerCase().includes("sample") ||
                pack.title.toLowerCase().includes("demo");
              const isAdding = addingId === pack.set_id;
              const cardError = cardErrors[pack.set_id];

              return (
                <article key={pack.set_id} className={`content-card ${isSelected ? "content-card-selected" : ""}`}>
                  <div className="card-badges">
                    <span className={`badge ${isSample ? "badge-sample" : "badge-official"}`}>
                      {isSample ? "Sample" : "Official"}
                    </span>
                    <span className="badge badge-meta">{pack.subject}</span>
                    <span className="badge badge-meta">{pack.question_count} questions</span>
                    <span className="badge badge-meta">Version {pack.version}</span>
                    {isSelected && <span className="badge badge-success">✓ In Practice</span>}
                  </div>

                  <h2>{pack.title}</h2>
                  <p className="card-sub">{pack.subject} / {pack.chapter}</p>
                  <p className="card-details-meta">{pack.question_count} questions / Version {pack.version}</p>

                  {/* Compatibility text for existing library.test.mjs */}
                  {selection && <p className="selection-active-note">Selected / Latest available version</p>}

                  {cardError && (
                    <div className="card-error-state" role="alert">
                      <p>{cardError}</p>
                      <button
                        type="button"
                        className="button secondary btn-sm"
                        onClick={() => void handleAdd(pack)}
                        disabled={busy || isAdding}
                      >
                        Retry
                      </button>
                    </div>
                  )}

                  {/* Card Action Area */}
                  <div className="card-actions-row">
                    {/* Primary Button */}
                    {!isSelected && !personal && (
                      <button
                        type="button"
                        className="button primary"
                        disabled={busy || !profileId || isAdding}
                        onClick={() => void handleAdd(pack)}
                      >
                        {isAdding ? "Adding…" : "Add to Practice"}
                      </button>
                    )}

                    {/* In Practice feedback for browse view */}
                    {isSelected && !personal && (
                      <div className="in-practice-indicator">
                        <span className="in-practice-label">{selection?.status === "removed" ? "Removing…" : "✓ In Practice"}</span>
                        <Link href={"/practice/" + profileId} className="button secondary">
                          Open Practice &amp; Downloads
                        </Link>
                      </div>
                    )}

                    {/* Details modal trigger */}
                    <button
                      type="button"
                      className="button secondary"
                      disabled={busy}
                      onClick={() =>
                        void act(async () => {
                          setDetails(await studentApi<Pack[]>("library/" + encodeURIComponent(pack.set_id) + "/versions"));
                        }, "")
                      }
                    >
                      View details
                    </button>

                    {selection?.status === "removed" && (
                      <div role="status" className="pi-delivery-box">
                        <h3>Removing from Raspberry Pi…</h3>
                        <p>Content will become unavailable to this profile when the Pi reconnects. Retained history is safe.</p>
                        {selection.deliveries.map((delivery) => {
                          const steps = ["Request sent", "Pi received", "Removing locally", "Complete"];
                          const step = delivery.status === "removed" ? 4 : delivery.status === "removing" ? 3 : delivery.status === "device_seen" ? 2 : 1;
                          return <div key={delivery.id}>
                            <p>{statusLabel[delivery.status] || delivery.status}</p>
                            <p>Last seen: {delivery.last_seen_at ? new Date(delivery.last_seen_at).toLocaleString() : "Awaiting heartbeat"}</p>
                            <progress max={4} value={step} aria-label="Removal lifecycle steps" />
                            <p>{steps.slice(0, step).join(" → ")}</p>
                            {delivery.status === "failed" && <button className="button secondary" onClick={() => void act(async () => {
                              await studentApi(base + "/library/" + selection.id + "/retry-removal", "POST");
                            }, "Removal retry requested.")}>Retry</button>}
                          </div>;
                        })}
                      </div>
                    )}

                    {/* Personal View (Practice & Downloads) specific controls */}
                    {selection && personal && selection.status !== "removed" && (
                      <div className="personal-practice-controls">
                        <p>Browser · Ready</p>
                        <p>
                          <Link
                            className="practice-start-link button primary"
                            href={"/web-practice/setup/" + profileId + "/" + encodeURIComponent(pack.set_id)}
                          >
                            Practice on Web
                          </Link>
                        </p>

                        <div className="pi-delivery-box">
                          <h3>Send to Raspberry Pi</h3>
                          {!links.length && (
                            <p className="connect-device-hint">
                              Connect your Raspberry Pi in <Link href="/account">Account &amp; Devices</Link>, then
                              Sync Profiles on the Pi.
                            </p>
                          )}

                          {links.map((link) => {
                            const delivery = selection.deliveries.find((d) => d.link_id === link.link_id);
                            const isQueuedOffline = delivery?.status === "queued" && (!delivery.last_seen_at ||
                              Date.now() - new Date(delivery.last_seen_at).getTime() >= 180000);
                            const isDelivering = sendingTo === link.link_id;
                            const statusText = isQueuedOffline
                              ? "Queued - device is offline. It will download when the Pi reconnects."
                              : delivery
                              ? statusLabel[delivery.status] || delivery.status
                              : "Ready to send";

                            return (
                              <div key={link.link_id} className="link-delivery-row">
                                <p className="device-name-heading"><strong>{link.device_name}</strong></p>
                                <p className={`delivery-status-label status-${delivery?.status || "unsent"}`}>
                                  {statusText}
                                  {delivery?.update_available && " / Update available"}
                                </p>
                                {delivery && <progress max={4} value={
                                  delivery.status === "installed" ? 4 : delivery.status === "downloaded" ? 3 :
                                  delivery.status === "downloading" ? 2 : delivery.status === "device_seen" ? 1 : 0
                                } aria-label="Delivery lifecycle steps" />}
                                <button
                                  type="button"
                                  className={`button ${delivery?.status === "installed" ? "secondary" : "primary"}`}
                                  disabled={busy || isDelivering}
                                  onClick={() =>
                                    void act(async () => {
                                      setSendingTo(link.link_id);
                                      try {
                                        await studentApi(base + "/library/" + selection.id + "/deliveries", "POST", {
                                          link_id: link.link_id,
                                        });
                                      } finally {
                                        setSendingTo("");
                                      }
                                    }, "Request saved. Delivery status below confirms receipt and installation.")
                                  }
                                >
                                  {isDelivering
                                    ? "Sending..."
                                    : delivery?.status === "failed"
                                    ? "Retry"
                                    : delivery?.status === "installed"
                                    ? "✓ Ready on Pi"
                                    : "Send to Pi"}
                                </button>
                              </div>
                            );
                          })}

                          {selection.deliveries
                            .filter((d) => !links.some((l) => l.link_id === d.link_id))
                            .map((d) => (
                              <p key={d.id} className="orphaned-delivery-status">
                                {statusLabel[d.status] || d.status}
                              </p>
                            ))}
                        </div>

                        <div className="card-destructive-action">
                          <button
                            type="button"
                            className="button danger btn-sm"
                            disabled={busy}
                            onClick={() =>
                              void act(async () => {
                                await studentApi(base + "/library/" + selection.id, "DELETE");
                              }, "Removal requested. Waiting for device acknowledgement.")
                            }
                          >
                            Remove from My Library
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </article>
              );
            })}
          </div>

          {/* Pagination Controls */}
          {!personal && (
            <div className="pagination-bar">
              <button
                type="button"
                className="button secondary"
                disabled={busy || offset === 0}
                onClick={() => setOffset(Math.max(0, offset - 50))}
              >
                Previous page
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={busy || next === null}
                onClick={() => setOffset(next || 0)}
              >
                Next page
              </button>
            </div>
          )}

          {personal && (
            <div className="refresh-delivery-bar">
              <button
                type="button"
                className="button secondary"
                disabled={busy}
                onClick={() => setRevision((v) => v + 1)}
              >
                Refresh delivery status
              </button>
            </div>
          )}

          {/* Pack Details Modal */}
          {details && (
            <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="Pack details">
              <section className="modal-card student-link" aria-label="Pack details">
                <h2>Pack details</h2>
                <div className="pack-versions-list">
                  {details.map((p) => (
                    <div key={p.version} className="version-item">
                      <p>
                        <strong>{p.title}</strong> — {p.subject} / {p.chapter}
                      </p>
                      <p>
                        {p.question_count} questions / Version {p.version} / {(p.size_bytes / 1024).toFixed(1)} KB
                      </p>
                    </div>
                  ))}
                </div>
                <p className="modal-instruction">
                  Start browser practice from your selected Study Profile in Practice &amp; Downloads.
                </p>
                <div className="modal-actions">
                  <button type="button" className="button primary" onClick={() => setDetails(null)}>
                    Close details
                  </button>
                </div>
              </section>
            </div>
          )}
        </>
      )}
    </section>
  );
}
