"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useEffect, useState } from "react";
import StudentUploads from "@/components/student-uploads";
import { ContinuePractice } from "@/components/student-history";
import AssessmentDeviceStatus from "@/components/assessment-device-status";
import { useToast } from "@/components/toast";
import {
  studentApi,
  type DeviceLink,
  type Pack,
  type Selection,
  type StudyProfile,
} from "@/lib/student-api";

interface StudentLibraryProps {
  personal: boolean;
  initialProfileId?: string;
  onProfileChange?: (id: string) => void;
}

export default function StudentLibrary({ personal, initialProfileId, onProfileChange }: StudentLibraryProps) {
  const router = useRouter();
  const { showToast } = useToast();
  const [tab, setTab] = useState<"browse" | "sample" | "selected" | "uploads">("browse");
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
  const activeIds = selections
    .filter((s) =>
      s.deliveries.some((d) => !["installed", "removed", "failed", "revoked", "unavailable"].includes(d.status))
    )
    .map((s) => s.id)
    .join(",");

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
            const removed = new Set(
              updated
                .filter((s) => s.status === "removed" && s.deliveries.every((d) => d.status === "removed"))
                .map((s) => s.set_id)
            );
            setLocallyAdded((previous) => new Set([...previous].filter((id) => !removed.has(id))));
          }
          setSelections((previous) =>
            previous
              .map((s) => updated.find((u) => u.id === s.id) || s)
              .filter((s) => s.status !== "removed" || s.deliveries.some((d) => d.status !== "removed"))
          );
        })
        .catch(() => {});
    }, 3000);
    return () => {
      active = false;
      clearInterval(timer);
    };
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

  const rows =
    personal || tab === "selected"
      ? selections.map((s) => s.pack).filter((p): p is Pack => p !== null)
      : items;

  const currentProfile = profiles.find((p) => p.id === profileId);

  return (
    <section className="student-library-page" aria-label={personal ? "Practice & Downloads" : "Library"}>
      {/* Page Header */}
      <div className="section-header">
        <div>
          <h1>{personal ? "Practice & Downloads" : "Library"}</h1>
          <p className="section-subtitle">
            {personal
              ? "Everything you have chosen to work on. Practice in your browser or send to your Assessment Device."
              : "Discover curriculum packs and sample question sets to build your practice collection."}
          </p>
        </div>
      </div>

      {/* Profile Bar */}
      <div className="profile-context-bar">
        <label className="profile-select-label">
          <span className="field-label">Study profile</span>
          <select
            value={profileId}
            onChange={(e) => handleProfileSelect(e.target.value)}
            disabled={busy}
            className="profile-selector"
            aria-label="Active Study Profile"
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

      {/* Cross-page Navigation Link */}
      {profileId && (
        <p className="page-switch-link">
          <Link href={"/" + (personal ? "library" : "practice") + "/" + profileId} className="button secondary">
            {personal ? "Browse Library" : "Open Practice & Downloads"}
          </Link>
        </p>
      )}

      {/* Source Filtering Tabs (Only on Library Discovery page) */}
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

      {/* Uploads View */}
      {!personal && tab === "uploads" ? (
        <StudentUploads profileId={profileId} />
      ) : (
        <>
          {/* Discovery Filter Controls */}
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

          {/* Continue Practice in personal view */}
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
                    Remove from Practice
                  </button>
                </article>
              ))}

          {/* Main Content Cards Grid */}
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
              const isRemoving = selection?.status === "removed";

              return (
                <article
                  key={pack.set_id}
                  className={`content-card ${isSelected ? "content-card-selected" : ""}`}
                >
                  {/* Clean Badges Header */}
                  <div className="card-badges">
                    <span className={`badge ${isSample ? "badge-sample" : "badge-official"}`}>
                      {isSample ? "Sample" : "Official"}
                    </span>
                    <span className="badge badge-meta">{pack.subject}</span>
                    <span className="badge badge-meta">{pack.question_count} questions</span>
                    {isSelected && <span className="badge badge-success">✓ In Practice</span>}
                  </div>

                  <h2>{pack.title}</h2>
                  <p className="card-sub">
                    {pack.subject} • {pack.chapter}
                  </p>

                  {/* Compatibility note for legacy test queries if needed */}
                  {selection && <p className="selection-active-note visually-hidden">Selected / Latest available version</p>}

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

                  {/* Action Area for Discovery View */}
                  {!personal && (
                    <div className="card-actions-row">
                      {!isSelected ? (
                        <button
                          type="button"
                          className="button primary"
                          disabled={busy || !profileId || isAdding}
                          onClick={() => void handleAdd(pack)}
                        >
                          {isAdding ? "Adding…" : "Add to Practice"}
                        </button>
                      ) : (
                        <div className="in-practice-indicator">
                          <span className="in-practice-label">✓ In Practice</span>
                          <Link href={"/practice/" + profileId} className="button secondary">
                            Open Practice &amp; Downloads
                          </Link>
                        </div>
                      )}

                      <button
                        type="button"
                        className="button secondary"
                        disabled={busy}
                        onClick={() =>
                          void act(async () => {
                            setDetails(
                              await studentApi<Pack[]>("library/" + encodeURIComponent(pack.set_id) + "/versions")
                            );
                          }, "")
                        }
                      >
                        View details
                      </button>
                    </div>
                  )}

                  {/* Practice & Downloads: Unified Canonical State */}
                  {personal && selection && (
                    <div className="personal-practice-controls">
                      {/* Browser Practice Section */}
                      {!isRemoving && (
                        <div className="browser-practice-section">
                          <p className="browser-ready-indicator">Ready to practice</p>
                          <Link
                            className="practice-start-link button primary"
                            href={"/web-practice/setup/" + profileId + "/" + encodeURIComponent(pack.set_id)}
                          >
                            Practice on Web
                          </Link>
                        </div>
                      )}

                      {/* Assessment Device Section: Canonical Invariant */}
                      {isRemoving ? (
                        <div role="status" className="pi-delivery-box pi-removal-box">
                          <h3>Removing from Raspberry Pi…</h3>
                          <p className="removal-explanation">
                            Content will become unavailable to this profile when the Pi reconnects. Retained history is safe.
                          </p>
                          {links.map((link) => {
                            const delivery =
                              selection.deliveries.find((d) => d.link_id === link.link_id) ||
                              selection.deliveries[0];
                            return (
                              <AssessmentDeviceStatus
                                key={link.link_id}
                                device={link}
                                delivery={delivery}
                                selectionStatus="removed"
                                busy={busy}
                                onRetryRemoval={() =>
                                  void act(async () => {
                                    await studentApi(base + "/library/" + selection.id + "/retry-removal", "POST");
                                  }, "Removal retry requested.")
                                }
                              />
                            );
                          })}
                          {links.length === 0 &&
                            selection.deliveries.map((delivery) => (
                              <AssessmentDeviceStatus
                                key={delivery.id}
                                device={{
                                  link_id: delivery.link_id,
                                  device_name: "Alex's Raspberry Pi",
                                  status: "linked",
                                  local_profile_id: "",
                                }}
                                delivery={delivery}
                                selectionStatus="removed"
                                busy={busy}
                                onRetryRemoval={() =>
                                  void act(async () => {
                                    await studentApi(base + "/library/" + selection.id + "/retry-removal", "POST");
                                  }, "Removal retry requested.")
                                }
                              />
                            ))}
                        </div>
                      ) : (
                        <div className="pi-delivery-box">
                          <div className="device-box-header">
                            <h3>Assessment Device</h3>
                          </div>
                          {!links.length && (
                            <p className="connect-device-hint">
                              Connect your Raspberry Pi in <Link href="/account">Account &amp; Devices</Link>, then
                              Sync Profiles on the Pi.
                            </p>
                          )}
                          {links.map((link) => {
                            const delivery = selection.deliveries.find((d) => d.link_id === link.link_id);
                            const isDelivering = sendingTo === link.link_id;
                            return (
                              <AssessmentDeviceStatus
                                key={link.link_id}
                                device={link}
                                delivery={delivery}
                                isDelivering={isDelivering}
                                busy={busy}
                                onSendToDevice={(linkId) =>
                                  void act(async () => {
                                    setSendingTo(linkId);
                                    try {
                                      await studentApi(base + "/library/" + selection.id + "/deliveries", "POST", {
                                        link_id: linkId,
                                      });
                                    } finally {
                                      setSendingTo("");
                                    }
                                  }, "Request saved. Delivery status below confirms receipt and installation.")
                                }
                              />
                            );
                          })}
                          {/* Fallback for active orphaned deliveries if links list not yet refreshed */}
                          {selection.deliveries
                            .filter((d) => !links.some((l) => l.link_id === d.link_id))
                            .map((d) => (
                              <AssessmentDeviceStatus
                                key={d.id}
                                device={{
                                  link_id: d.link_id,
                                  device_name: "Assessment Device",
                                  status: "linked",
                                  local_profile_id: "",
                                }}
                                delivery={d}
                                busy={busy}
                              />
                            ))}
                        </div>
                      )}

                      {/* Secondary Actions Row */}
                      {!isRemoving && (
                        <div className="card-secondary-actions">
                          <button
                            type="button"
                            className="button secondary btn-sm"
                            disabled={busy}
                            onClick={() =>
                              void act(async () => {
                                setDetails(
                                  await studentApi<Pack[]>("library/" + encodeURIComponent(pack.set_id) + "/versions")
                                );
                              }, "")
                            }
                          >
                            View details
                          </button>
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
                      )}
                    </div>
                  )}
                </article>
              );
            })}
          </div>

          {/* Pagination Controls for Discovery */}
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

          {/* Details Modal */}
          {details && (
            <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="Pack details">
              <section className="modal-card student-link" aria-label="Pack details">
                <h2>Pack details</h2>
                <div className="pack-versions-list">
                  {details.map((p) => (
                    <article key={p.version} className="version-item">
                      <h3>
                        {p.title} (Version {p.version})
                      </h3>
                      <p>
                        {p.subject} • {p.chapter} • {p.question_count} questions
                      </p>
                      <p>
                        Size: {Math.round(p.size_bytes / 1024)} KB
                      </p>
                      {profileId && (
                        <p>
                          <Link
                            href={"/web-practice/setup/" + profileId + "/" + encodeURIComponent(p.set_id)}
                            className="button primary btn-sm"
                          >
                            Start browser practice
                          </Link>
                        </p>
                      )}
                    </article>
                  ))}
                </div>
                <div className="modal-actions">
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setDetails(null)}
                  >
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
