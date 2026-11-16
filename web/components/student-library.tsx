"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useEffect, useState } from "react";
import StudentUploads from "@/components/student-uploads";
import NeetPreview from "@/components/neet-preview";
import { ContinuePractice } from "@/components/student-history";
import type { JeeMainCatalog } from "@/components/jee-main";
import AssessmentDeviceStatus, { getDeviceRecipients, latestSelection } from "@/components/assessment-device-status";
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

type LibraryTab = "browse" | "iat" | "sample" | "neet" | "selected" | "uploads";
const IAT_SUBJECTS = ["Biology", "Chemistry", "Physics"];

type BankChapter = {
  id: string;
  subject: string;
  title: string;
  count: number | null;
  library_packs?: Pack[];
} & ({ href: string } | { open: () => void });

type JeePackGroup = { pack: Pack; versions: Pack[] };
type JeeChapterDetails = {
  id: string;
  subject: string;
  title: string;
  count: number | null;
  loading: boolean;
  packs: JeePackGroup[];
};
type LibraryDetails = { versions: Pack[]; chapter?: Pack; jeeChapter?: JeeChapterDetails };

function questionCountLabel(count: number | null) {
  if (count === null) return "Question count unavailable";
  return `${count.toLocaleString()} question${count === 1 ? "" : "s"}`;
}

function chapterCountLabel(count: number, matching = false) {
  return `${count} ${matching ? "matching " : ""}chapter${count === 1 ? "" : "s"}`;
}

function QuestionBankPanel({ headingId, title, summary, chapters, expanded, onToggle, action, matchCount }: {
  headingId: string;
  title: string;
  summary: string;
  chapters: BankChapter[];
  expanded: boolean;
  onToggle: () => void;
  action?: React.ReactNode;
  matchCount?: number;
}) {
  const groups = [...new Set(chapters.map((chapter) => chapter.subject))].map((subject) => ({
    subject,
    chapters: chapters.filter((chapter) => chapter.subject === subject),
  }));
  return (
    <section className="library-archive" aria-labelledby={headingId}>
      <div className="library-archive-heading">
        <div>
          <span className="badge badge-meta">Online practice</span>
          <h2 id={headingId}>{title}</h2>
          <p>{summary}</p>
        </div>
        {action}
      </div>
      {matchCount !== undefined && <p>{chapterCountLabel(matchCount, true)}</p>}
      <div className="library-archive-groups">
        {groups.map(({ subject, chapters: group }) => (
          <section key={subject} aria-label={subject + " chapters"}>
            <h3>{subject}</h3>
            <ul>
              {(expanded ? group : group.slice(0, 2)).map((chapter) => {
                const label = <><span>{chapter.title}</span><small>{questionCountLabel(chapter.count)}</small></>;
                return (
                  <li key={chapter.id}>
                    {"href" in chapter ? <Link href={chapter.href}>{label}</Link> : (
                      <button type="button" className="secondary" onClick={chapter.open}>{label}</button>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>
      {groups.some((group) => group.chapters.length > 2) && (
        <button type="button" className="button secondary" aria-expanded={expanded} onClick={onToggle}>
          {expanded ? "Show fewer chapters" : `Show all ${chapters.length} chapters`}
        </button>
      )}
    </section>
  );
}

type LibraryPage = { items: Pack[]; next_offset: number | null };

export default function StudentLibrary({ personal, initialProfileId, onProfileChange }: StudentLibraryProps) {
  const router = useRouter();
  const { showToast } = useToast();
  const [requestedTab, setRequestedTab] = useState<LibraryTab | null>(null);
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [profileId, setProfileId] = useState(initialProfileId || "");
  const [catalog, setCatalog] = useState<(LibraryPage & { path: string }) | null>(null);
  const [iatPreview, setIatPreview] = useState<{ path: string; items: Pack[]; failed?: boolean } | null>(null);
  const [selections, setSelections] = useState<Selection[]>([]);
  const [links, setLinks] = useState<DeviceLink[]>([]);
  const [details, setDetails] = useState<LibraryDetails | null>(null);
  const [filter, setFilter] = useState({ search: "", subject: "", chapter: "" });
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [cardErrors, setCardErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [sendingTo, setSendingTo] = useState("");
  const [addingId, setAddingId] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [archive, setArchive] = useState<JeeMainCatalog | null>(null);
  const [archiveError, setArchiveError] = useState(false);
  const [archiveRevision, setArchiveRevision] = useState(0);
  const [showAllChapters, setShowAllChapters] = useState(false);
  const [showAllIatChapters, setShowAllIatChapters] = useState(false);

  const base = "profiles/" + profileId;
  const currentProfile = profiles.find((p) => p.id === profileId);
  const iatProfile = /\b(IAT|IISER)\b/i.test(currentProfile?.exam_context ?? "");
  const tab = requestedTab ?? (!personal && iatProfile ? "iat" : "browse");
  const iat = !personal && tab === "iat";
  const browsing = !personal && tab === "browse";
  const pageSize = iat ? 100 : 50;
  const query = new URLSearchParams({ ...filter, offset: String(offset), limit: String(pageSize) });
  if (profileId) query.set("profile_id", profileId);
  if (iat) query.set("category", "iat");
  if (browsing || (!personal && tab === "sample")) query.set("category", "general");
  if (!personal && tab === "selected") query.set("saved", "true");
  const catalogPath = "library?" + query;
  const currentCatalog = catalog?.path === catalogPath ? catalog : null;
  const next = currentCatalog?.next_offset ?? null;
  const loading = busy || (!personal && !currentCatalog);
  const iatPreviewPath = "library?" + new URLSearchParams({ ...filter, category: "iat", limit: "100" });
  const currentIatPreview = iatPreview?.path === iatPreviewPath ? iatPreview : null;

  useEffect(() => {
    if (personal) return;
    let active = true;
    studentApi<JeeMainCatalog>("jee-main")
      .then((catalog) => { if (active) setArchive(catalog); })
      .catch(() => { if (active) setArchiveError(true); });
    return () => { active = false; };
  }, [personal, archiveRevision]);

  useEffect(() => {
    if (!browsing) return;
    let active = true;
    studentApi<LibraryPage>(iatPreviewPath)
      .then(({ items }) => { if (active) setIatPreview({ path: iatPreviewPath, items }); })
      .catch(() => { if (active) setIatPreview({ path: iatPreviewPath, items: [], failed: true }); });
    return () => { active = false; };
  }, [browsing, iatPreviewPath, revision]);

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
    if (!personal && tab === "neet") return;
    let active = true;
    async function load() {
      setBusy(true);
      setError("");
      try {
        const [result, chosen, devices] = await Promise.all([
          studentApi<LibraryPage>(catalogPath),
          profileId ? studentApi<Selection[]>(base + "/library") : Promise.resolve([]),
          profileId ? studentApi<DeviceLink[]>(base + "/links") : Promise.resolve([]),
        ]);
        if (active) {
          setCatalog({ path: catalogPath, ...result });
          setSelections(previous => chosen.map(s => latestSelection(previous.find(p => p.id === s.id), s)));
          setLinks(devices.filter((d) => d.status === "linked"));
        }
      } catch (e) {
        if (active) {
          setCatalog({ path: catalogPath, items: [], next_offset: null });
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
  }, [profileId, base, catalogPath, filter, revision, tab, personal]);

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
          }
          setSelections((previous) =>
            previous
              .map((s) => latestSelection(s, updated.find((u) => u.id === s.id) || s))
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
      const selected = await studentApi<Selection>(base + "/library", "POST", { set_id: pack.set_id });
      if (selected.id) setSelections(previous => [...previous.filter(s => s.id !== selected.id), selected]);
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
    setSelections([]);
  }

  function selectTab(nextTab: LibraryTab) {
    setRequestedTab(nextTab);
    setFilter({ search: nextTab === "sample" ? "Sample" : "", subject: "", chapter: "" });
    setOffset(0);
    setDetails(null);
    setMessage("");
    setShowAllIatChapters(false);
  }

  function viewDetails(pack: Pack) {
    void act(async () => {
      const versions = await studentApi<Pack[]>("library/" + encodeURIComponent(pack.set_id) + "/versions");
      setDetails({ versions, chapter: pack });
    }, "");
  }

  function viewJeeChapter(chapter: JeeMainCatalog["chapters"][number]) {
    setError("");
    setMessage("");
    setDetails({
      versions: [],
      jeeChapter: {
        id: chapter.id, subject: chapter.subject, title: chapter.title,
        count: chapter.count, loading: true, packs: [],
      },
    });
    let historyUnavailable = false;
    void Promise.all((chapter.library_packs ?? []).map(async (pack): Promise<JeePackGroup> => {
      try {
        return {
          pack,
          versions: await studentApi<Pack[]>("library/" + encodeURIComponent(pack.set_id) + "/versions"),
        };
      } catch {
        historyUnavailable = true;
        return { pack, versions: [pack] };
      }
    })).then((packs) => {
      if (historyUnavailable) {
        setError("Some pack history could not be loaded. The latest published packs are still available.");
      }
      setDetails((current) => current?.jeeChapter?.id === chapter.id
        ? { ...current, jeeChapter: { ...current.jeeChapter, loading: false, packs } }
        : current);
    });
  }

  function toggleSaved(pack: Pack) {
    void act(async () => {
      await studentApi("collection/" + encodeURIComponent(pack.set_id), pack.saved ? "DELETE" : "PUT");
      const saved = !pack.saved;
      setArchive((current) => current && ({
        ...current,
        chapters: current.chapters.map((chapter) => ({
          ...chapter,
          library_packs: chapter.library_packs?.map((item) =>
            item.set_id === pack.set_id ? { ...item, saved } : item),
        })),
      }));
      setDetails((current) => current && ({
        ...current,
        versions: current.versions.map((item) => item.set_id === pack.set_id ? { ...item, saved } : item),
        chapter: current.chapter?.set_id === pack.set_id ? { ...current.chapter, saved } : current.chapter,
        jeeChapter: current.jeeChapter && {
          ...current.jeeChapter,
          packs: current.jeeChapter.packs.map((group) => group.pack.set_id === pack.set_id
            ? { ...group, pack: { ...group.pack, saved }, versions: group.versions.map((version) => ({ ...version, saved })) }
            : group),
        },
      }));
    }, pack.saved ? "Removed from My Library." : "Added to My Library.");
  }

  const chosenMap = new Map(selections.map((s) => [s.set_id, s]));

  const rows =
    personal
      ? selections.map((s) => s.pack).filter((p): p is Pack => p !== null)
      : currentCatalog?.items ?? [];

  const iatRows = iat ? rows : currentIatPreview?.items ?? [];
  const activeChapter = details?.chapter
    ? iatRows.find((pack) => pack.set_id === details.chapter?.set_id) ?? details.chapter
    : undefined;
  const latestVersion = details?.versions[0];
  const chapterInPractice = activeChapter && chosenMap.get(activeChapter.set_id)?.status === "active";
  const normalize = (value: string) => value.trim().toLowerCase();
  const filtered = Object.values(filter).some((value) => value.trim());
  const searchTerms = normalize(filter.search).split(/\s+/);
  const searchIncludesJee = browsing && !searchTerms.some((term) => term === "iat" || term === "iiser");
  const chapters = searchIncludesJee ? (archive?.chapters ?? []).filter((chapter) => {
    const subject = `jee main ${chapter.subject.toLowerCase()}`;
    const title = chapter.title.toLowerCase();
    return searchTerms.every((term) => `${subject} ${title}`.includes(term))
      && subject.includes(normalize(filter.subject))
      && title.includes(normalize(filter.chapter));
  }) : [];
  const archiveLoading = searchIncludesJee && !archive && !archiveError;

  const archivePanel = (
    <>
      {browsing && archiveLoading && <p role="status">Loading JEE Main chapters…</p>}
      {searchIncludesJee && archiveError && (
        <div className="empty-state">
          <p role="alert">The JEE Main question bank could not be loaded.</p>
          <button className="button secondary" type="button" onClick={() => {
            setArchiveError(false);
            setArchiveRevision((value) => value + 1);
          }}>Reload question bank</button>
        </div>
      )}
      {archive && chapters.length > 0 && (
        <QuestionBankPanel
          headingId="library-archive-title"
          title="JEE Main previous-year questions"
          summary={`${questionCountLabel(archive.total)} across ${chapterCountLabel(archive.chapters.length)} from MARKS. Choose a chapter to view its packs.`}
          matchCount={filtered ? chapters.length : undefined}
          chapters={chapters.map((chapter) => ({
            ...chapter,
            open: () => viewJeeChapter(chapter),
          }))}
          expanded={showAllChapters}
          onToggle={() => setShowAllChapters(!showAllChapters)}
          action={<Link className="button primary" href="/jee-main">JEE Main question bank</Link>}
        />
      )}
    </>
  );

  return (
    <section className="student-library-page" aria-label={personal ? "Practice & Downloads" : "Library"}>
      {/* Page Header */}
      <div className="library-header-bar">
        <div>
          <h1>
            {personal ? (
              <>
                Practice <span className="visually-hidden">&amp; Downloads</span>
              </>
            ) : (
              "Library"
            )}
          </h1>
          <p className="section-subtitle">
            {personal
              ? "Pick a question set to choose your count and difficulty, or send the full set to your Assessment Device."
              : "Discover curriculum packs and sample question sets to build your practice collection."}
          </p>
        </div>
        {!personal && (
          <button
            type="button"
            className="button primary"
            onClick={() => selectTab("uploads")}
          >
            + Create Question Set
          </button>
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
            aria-pressed={tab === "browse"}
            onClick={() => selectTab("browse")}
          >
            General
          </button>
          <button
            type="button"
            className="tab-chip"
            aria-pressed={iat}
            onClick={() => selectTab("iat")}
          >
            IAT
          </button>
          <button
            type="button"
            className={`tab-chip ${tab === "sample" ? "tab-chip-active" : ""}`}
            aria-pressed={tab === "sample"}
            onClick={() => selectTab("sample")}
          >
            Sample Content
          </button>
          <button
            type="button"
            className="tab-chip"
            aria-pressed={tab === "neet"}
            onClick={() => selectTab("neet")}
          >
            NEET · UPCOMING
          </button>
          <button
            type="button"
            className={`tab-chip ${tab === "selected" ? "tab-chip-active" : ""}`}
            aria-pressed={tab === "selected"}
            onClick={() => selectTab("selected")}
          >
            My Library
          </button>
          <button
            type="button"
            className={`tab-chip ${tab === "uploads" ? "tab-chip-active" : ""}`}
            aria-pressed={tab === "uploads"}
            onClick={() => selectTab("uploads")}
          >
            My Uploads
          </button>
        </nav>
      )}

      {/* Uploads View */}
      {!personal && tab === "uploads" ? (
        <StudentUploads profileId={profileId} />
      ) : !personal && tab === "neet" ? (
        <NeetPreview />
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
                  search: String(f.get("search") || "").trim(),
                  subject: String(f.get("subject") || "").trim(),
                  chapter: String(f.get("chapter") || "").trim(),
                });
              }}
            >
              <div className="filter-grid" key={JSON.stringify(filter)}>
                <div>
                  <label className="field-label" htmlFor="library-filter-search">Search title</label>
                  <input
                    id="library-filter-search"
                    name="search"
                    maxLength={200}
                    placeholder="Search by title (e.g. Cell)"
                    defaultValue={filter.search}
                  />
                </div>
                <div>
                  <label className="field-label" htmlFor="library-filter-subject">Subject</label>
                  {iat ? (
                    <select id="library-filter-subject" name="subject" defaultValue={filter.subject}>
                      <option value="">All subjects</option>
                      {IAT_SUBJECTS.map((subject) => <option key={subject}>{subject}</option>)}
                    </select>
                  ) : (
                    <input
                      id="library-filter-subject"
                      name="subject"
                      placeholder="For example, Biology"
                      defaultValue={filter.subject}
                    />
                  )}
                </div>
                <div>
                  <label className="field-label" htmlFor="library-filter-chapter">Chapter</label>
                  <input
                    id="library-filter-chapter"
                    name="chapter"
                    placeholder="For example, Cells"
                    defaultValue={filter.chapter}
                  />
                </div>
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

          {browsing && archivePanel}
          {(iat || browsing) && iatRows.length > 0 && (
            <QuestionBankPanel
              headingId="library-iat-title"
              title="IAT previous-year questions"
              summary={`${questionCountLabel(iatRows.reduce((total, pack) => total + pack.question_count, 0))} across ${chapterCountLabel(iatRows.length, filtered)}. Choose a chapter to start practising.`}
              chapters={iatRows.map((pack) => ({
                id: pack.set_id, title: pack.chapter || pack.title, subject: pack.subject, count: pack.question_count,
                open: () => {
                  setError("");
                  setMessage("");
                  setDetails({ versions: [pack], chapter: pack });
                },
              }))}
              expanded={showAllIatChapters}
              onToggle={() => setShowAllIatChapters(!showAllIatChapters)}
              action={browsing && <button className="button primary" type="button" onClick={() => selectTab("iat")}>
                IAT question bank
              </button>}
            />
          )}
          {browsing && currentIatPreview?.failed && (
            <div className="empty-state">
              <p role="alert">The IAT question bank could not be loaded.</p>
              <button className="button secondary" type="button" onClick={() => {
                setIatPreview(null);
                setRevision((value) => value + 1);
              }}>Reload question bank</button>
            </div>
          )}
          {browsing && (chapters.length > 0 || iatRows.length > 0) && rows.length > 0 && <h2>Practice packs</h2>}

          {/* Continue Practice in personal view */}
          {personal && profileId && !error && (
            <div className="practice-continue-container">
              <ContinuePractice key={profileId} profileId={profileId} />
            </div>
          )}

          {loading && <p role="status" className="loading-status">Updating your library...</p>}
          {((iat && loading && !rows.length) || (browsing && !currentIatPreview)) && (
            <section className="library-archive" aria-label="IAT question bank" aria-busy="true">
              <p role="status">Loading IAT chapters…</p>
            </section>
          )}
          {!iat && loading && !rows.length && <div className="student-profiles" aria-hidden="true">
            {[0, 1].map(key => <article key={key} className="content-card library-loading-card">
              <span className="badge badge-meta">Loading question set</span><h2>Preparing your library…</h2>
              <p className="card-sub">Title, subject and questions</p><div className="card-actions-row">
                <button type="button" className="button primary" disabled tabIndex={-1}>Loading…</button>
              </div>
            </article>)}
          </div>}

          {/* Empty States */}
          {!loading && !error && !rows.length && !chapters.length && !archiveLoading && !(searchIncludesJee && archiveError)
            && (!browsing || (currentIatPreview && !currentIatPreview.failed && !iatRows.length)) && (
            <div className="empty-state">
              <p>
                {personal
                  ? "No available packs in your personal library."
                  : tab === "selected"
                  ? "No saved question sets yet."
                  : tab === "sample"
                  ? "No sample question sets found."
                  : filtered
                  ? "No question sets or chapters match these filters."
                  : iat
                  ? "No IAT chapter packs are available yet."
                  : "There are no practice sets available yet."}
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
              ) : (filtered || tab !== "browse") && (
                <div className="empty-state-actions">
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => selectTab(iat && filtered ? "iat" : "browse")}
                  >
                    {iat && filtered ? "Show all IAT packs" : "Browse General"}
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
          {!iat && <div className="student-profiles">
            {rows.map((pack) => {
              const selection = chosenMap.get(pack.set_id);
              const isSelected = Boolean(selection && selection.status !== "removed");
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
                      {pack.origin === "student" ? "My upload" : isSample ? "Sample" : "Official"}
                    </span>
                    <span className="badge badge-meta">{pack.subject}</span>
                    <span className="badge badge-meta">{pack.question_count} questions</span>
                    {isSelected && <span className="badge badge-success">✓ In Practice</span>}
                  </div>

                  <h2>{pack.title}</h2>
                  <p className="card-sub">
                    {pack.subject} • {pack.chapter}
                  </p>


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
                        onClick={() => viewDetails(pack)}
                      >
                        View details
                      </button>
                      <button type="button" className="button secondary" disabled={busy}
                        onClick={() => toggleSaved(pack)}>
                        {pack.saved ? "Remove from My Library" : "Add to My Library"}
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

                      <div className="pi-delivery-box">
                        <h3>Assessment Device</h3>
                        {!links.length && !selection.deliveries.length && (
                          <Link className="button secondary" href="/account">Connect a Raspberry Pi</Link>
                        )}
                        {getDeviceRecipients(links, selection).map(({ device, delivery }) => (
                          <AssessmentDeviceStatus key={device.device_id || device.link_id}
                            device={device} delivery={delivery} selectionStatus={selection.status}
                            busy={busy} isDelivering={sendingTo === device.link_id}
                            onSendToDevice={linkId => void act(async () => {
                              setSendingTo(linkId);
                              try {
                                const updated = await studentApi<Selection>(base + "/library/" + selection.id + "/deliveries", "POST", { link_id: linkId });
                                if (updated.id) setSelections(previous => previous.map(s => s.id === updated.id ? updated : s));
                              } finally { setSendingTo(""); }
                            }, "Request saved. Preparing on device…")}
                            onRetryRemoval={() => void act(async () => {
                              await studentApi(base + "/library/" + selection.id + "/retry-removal", "POST");
                            }, "Removal retry requested.")}
                          />
                        ))}
                        {isRemoving && <button type="button" className="button secondary" disabled={busy || isAdding}
                          onClick={() => void handleAdd(pack)}>{isAdding ? "Adding…" : "Add to Practice"}</button>}
                      </div>

                      {/* Secondary Actions Row */}
                      {!isRemoving && (
                        <div className="card-secondary-actions">
                          <button
                            type="button"
                            className="button secondary btn-sm"
                            disabled={busy}
                            onClick={() => viewDetails(pack)}
                          >
                            View details
                          </button>
                          <button
                            type="button"
                            className="button danger btn-sm"
                            disabled={busy}
                            onClick={() =>
                              void act(async () => {
                                const updated = await studentApi<Selection>(base + "/library/" + selection.id, "DELETE");
                                if (updated.id) setSelections(previous => previous.map(s => s.id === updated.id ? updated : s));
                              }, "Removal requested. Waiting for device acknowledgement.")
                            }
                          >
                            Remove from Practice
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
          </div>}

          {/* Pagination Controls for Discovery */}
          {!personal && (next !== null || offset > 0) && (
            <div className="paging-actions" role="group" aria-label="Library pages">
              <button
                type="button"
                className="button secondary"
                data-paging-icon="previous"
                aria-label="Previous page"
                disabled={busy || offset === 0}
                onClick={() => setOffset(Math.max(0, offset - pageSize))}
              >
                <span className="paging-label">Previous page</span>
              </button>
              <button
                type="button"
                className="button secondary"
                data-paging-icon="next"
                aria-label="Next page"
                disabled={busy || next === null}
                onClick={() => setOffset(next || 0)}
              >
                <span className="paging-label">Next page</span>
              </button>
            </div>
          )}

          {/* Details Modal */}
          {details && (
            <dialog className="modal-card library-details-dialog" aria-labelledby="library-details-title"
              ref={(dialog) => { if (dialog && !dialog.open) dialog.showModal(); }}
              onClose={() => setDetails(null)}>
              <h2 id="library-details-title">{details.jeeChapter ? "JEE Main chapter details" : "Pack details"}</h2>
              {details.jeeChapter && (
                <>
                  <h3>{details.jeeChapter.title}</h3>
                  <p>{details.jeeChapter.subject} / {questionCountLabel(details.jeeChapter.count)}</p>
                  {details.jeeChapter.loading && <p role="status">Loading published packs.</p>}
                  {!details.jeeChapter.loading && details.jeeChapter.packs.length === 0 && (
                    <div className="empty-state">
                      <p>No published JEE pack is available for this chapter yet.</p>
                      <Link className="button primary" href={"/jee-main/" + encodeURIComponent(details.jeeChapter.id)}>
                        Browse chapter questions
                      </Link>
                    </div>
                  )}
                  {error && <p role="alert">{error}</p>}
                  <div className="pack-versions-list">
                    {details.jeeChapter.packs.map(({ pack, versions }) => {
                      const selection = chosenMap.get(pack.set_id);
                      const selected = Boolean(selection && selection.status !== "removed");
                      const isAdding = addingId === pack.set_id;
                      const cardError = cardErrors[pack.set_id];
                      return (
                        <article key={pack.set_id} className="version-item">
                          <h3>{pack.title}</h3>
                          <p>{pack.subject} / {pack.chapter} / {pack.question_count} questions</p>
                          {pack.size_bytes > 0 && <p>Size: {Math.round(pack.size_bytes / 1024)} KB</p>}
                          {versions.length > 1 && <details>
                            <summary>Previous published versions ({versions.length - 1})</summary>
                            <ul>{versions.slice(1).map((version) => (
                              <li key={version.version}>{version.question_count} questions</li>
                            ))}</ul>
                          </details>}
                          {cardError && <p role="alert">{cardError}</p>}
                          <div className="modal-actions">
                            {profileId && <Link
                              href={"/web-practice/setup/" + profileId + "/" + encodeURIComponent(pack.set_id)}
                              className="button primary btn-sm">
                              Start browser practice
                            </Link>}
                            {selected ? (
                              <Link className="button secondary btn-sm" href={"/practice/" + profileId}>
                                Open Practice &amp; Downloads to send to Pi
                              </Link>
                            ) : (
                              <button className="button secondary btn-sm" type="button"
                                disabled={busy || !profileId || isAdding}
                                onClick={() => void handleAdd(pack)}>
                                {isAdding ? "Adding." : "Add to Practice"}
                              </button>
                            )}
                            <button className="button secondary btn-sm" type="button" disabled={busy}
                              onClick={() => toggleSaved(pack)}>
                              {pack.saved ? "Remove from My Library" : "Add to My Library"}
                            </button>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                </>
              )}
              {!details.jeeChapter && latestVersion && <div className="pack-versions-list">
                  <article className="version-item">
                    <h3>{latestVersion.title}</h3>
                    <p>
                      {latestVersion.subject} · {latestVersion.chapter} · {latestVersion.question_count} questions
                    </p>
                    {latestVersion.size_bytes > 0 && <p>Size: {Math.round(latestVersion.size_bytes / 1024)} KB</p>}
                    {details.versions.length > 1 && <details>
                      <summary>Previous published versions ({details.versions.length - 1})</summary>
                      <ul>{details.versions.slice(1).map((version) => (
                        <li key={version.version}>{version.title} · {version.question_count} questions</li>
                      ))}</ul>
                    </details>}
                    {profileId && (
                      <p>
                        <Link
                          href={"/web-practice/setup/" + profileId + "/" + encodeURIComponent(latestVersion.set_id)}
                          className="button primary btn-sm"
                        >
                          Start browser practice
                        </Link>
                      </p>
                    )}
                  </article>
              </div>}
              {activeChapter && (
                <>
                  {(error || cardErrors[activeChapter.set_id]) && (
                    <p role="alert">{error || cardErrors[activeChapter.set_id]}</p>
                  )}
                  {message && <p role="status">{message}</p>}
                  <div className="modal-actions">
                    {chapterInPractice ? (
                      <Link className="button secondary" href={"/practice/" + profileId}>Open Practice &amp; Downloads</Link>
                    ) : (
                      <button className="button secondary" type="button" disabled={busy || !profileId || addingId === activeChapter.set_id}
                        onClick={() => void handleAdd(activeChapter)}>
                        {addingId === activeChapter.set_id ? "Adding…" : "Add to Practice"}
                      </button>
                    )}
                    <button className="button secondary" type="button" disabled={busy} onClick={() => toggleSaved(activeChapter)}>
                      {activeChapter.saved ? "Remove from My Library" : "Add to My Library"}
                    </button>
                  </div>
                </>
              )}
              <div className="modal-actions">
                <button
                  type="button"
                  className="button secondary"
                  onClick={(event) => event.currentTarget.closest("dialog")?.close()}
                >
                  Close details
                </button>
              </div>
            </dialog>
          )}
        </>
      )}
    </section>
  );
}
