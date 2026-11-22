"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import StudentUploads from "@/components/student-uploads";
import LibraryResources from "@/components/library-resources";
import { ContinuePractice } from "@/components/student-history";
import AssessmentDeviceStatus, { getDeviceRecipients, latestSelection } from "@/components/assessment-device-status";
import { studentApi, type Pack, type Selection, type StudyProfile, type DeviceLink } from "@/lib/student-api";

type Page = { items: Pack[]; next_offset: number | null };
type Facet = { exam: string; subject: string; chapter: string; source: string; sets: number; questions: number };
type Filters = { exam: string; subject: string; chapter: string; search: string; source: string; saved: string; selected: string; sort: string };
const emptyFilters: Filters = { exam: "", subject: "", chapter: "", search: "", source: "", saved: "", selected: "", sort: "grouped" };
const PAGE_SIZE = 24;

function QuestionSetCard({ pack, selection, primary, children, onDetails }: {
  pack: Pack; selection?: Selection; primary: ReactNode; children?: ReactNode; onDetails: () => void;
}) {
  return <article className="content-card">
    <div className="card-badges">
      <span className="badge badge-meta">{pack.source || "Question bank"}</span>
      {pack.exam && pack.exam !== "Other" && <span className="badge badge-meta">{pack.exam}</span>}
      {pack.saved && <span className="badge badge-success">Saved</span>}
      {selection?.status !== "removed" && (selection || pack.selection_id) && <span className="badge badge-success">In Practice</span>}
    </div>
    <h2>{pack.title}</h2>
    <p>{pack.display_subject || pack.subject} · {pack.chapter || "Chapter not specified"}</p>
    <p>{pack.question_count} questions</p>
    {pack.availability === "unavailable" && <p className="warning-banner">Unavailable for new practice. Your history is retained.</p>}
    <div className="card-actions-row">{primary}<button type="button" className="button secondary" onClick={onDetails}>View details</button></div>
    {children}
  </article>;
}

export default function StudentLibrary({ personal, initialProfileId, onProfileChange }: {
  personal: boolean; initialProfileId?: string; onProfileChange?: (id: string) => void;
}) {
  const router = useRouter();
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [profileId, setProfileId] = useState(initialProfileId || "");
  const [view, setView] = useState("explore");
  const [editing, setEditing] = useState(false);
  const [filters, setFilters] = useState<Filters>(emptyFilters);
  const [offset, setOffset] = useState(0);
  const [catalog, setCatalog] = useState<(Page & { key: string }) | null>(null);
  const [facets, setFacets] = useState<{ key: string; items: Facet[]; next: number | null } | null>(null);
  const [selections, setSelections] = useState<Selection[]>([]);
  const [links, setLinks] = useState<DeviceLink[]>([]);
  const [details, setDetails] = useState<Pack | null>(null);
  const [versions, setVersions] = useState<Pack[] | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadedKey, setLoadedKey] = useState("");
  const [revision, setRevision] = useState(0);
  const base = `profiles/${profileId}`;
  const query = new URLSearchParams({ offset: String(offset), limit: String(PAGE_SIZE) });
  Object.entries(filters).forEach(([k, v]) => { if (v) query.set(k, v); });
  if (profileId) query.set("profile_id", profileId);
  if (view === "mine") query.set("collection", "true");
  const path = "library?" + query;
  const loadKey = `${personal}:${profileId}:${path}`;
  const loading = loadedKey !== loadKey;
  const facetPath = "library/facets?" + new URLSearchParams(view === "mine" ? { collection: "true" } : {});
  const facetKey = `${view}:${revision}`;
  const currentFacets = facets?.key === facetKey ? facets.items : [];
  const currentPage = catalog?.key === path ? catalog : null;

  useEffect(() => {
    let active = true;
    studentApi<StudyProfile[]>("profiles").then(rows => {
      if (!active) return;
      const available = rows.filter(p => p.status === "active");
      setProfiles(available);
      const remembered = localStorage.getItem("study-profile");
      setProfileId(initialProfileId || available.find(p => p.id === remembered)?.id || available[0]?.id || "");
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [initialProfileId]);

  useEffect(() => {
    if (personal || editing) return;
    let active = true;
    studentApi<{ items: Facet[]; next_offset: number | null }>(facetPath).then(result => {
      if (active) setFacets({ key: facetKey, items: result.items, next: result.next_offset });
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [facetKey, facetPath, personal, editing]);

  useEffect(() => {
    let active = true;
    const load = personal
      ? Promise.all([profileId ? studentApi<Selection[]>(base + "/library") : Promise.resolve([]),
          profileId ? studentApi<DeviceLink[]>(base + "/links") : Promise.resolve([])])
        .then(([chosen, devices]) => { if (active) {
          setError(""); setSelections(chosen); setLinks(devices.filter(d => d.status === "linked"));
        } })
      : studentApi<Page>(path).then(result => { if (active) { setError(""); setCatalog({ ...result, key: path }); } });
    load.catch(e => { if (active) { setError(e.message); setCatalog(null); setSelections([]); setLinks([]); } })
      .finally(() => { if (active) setLoadedKey(loadKey); });
    return () => { active = false; };
  }, [path, base, profileId, revision, personal, loadKey]);

  const activeIds = selections.filter(s => s.deliveries.some(d => !["installed", "removed", "failed", "revoked", "unavailable"].includes(d.status))).map(s => s.id).join(",");
  useEffect(() => {
    if (!personal || !profileId || !activeIds) return;
    let active = true;
    const timer = setInterval(() => {
      if (document.hidden) return;
      void studentApi<Selection[]>(base + "/library/operations?ids=" + encodeURIComponent(activeIds)).then(updated => {
        if (active) setSelections(previous => previous.map(s => latestSelection(s, updated.find(u => u.id === s.id) || s))
          .filter(s => s.status !== "removed" || s.deliveries.some(d => d.status !== "removed")));
      }).catch(() => { if (active) setError("Device status could not refresh. Reconnect and retry."); });
    }, 3000);
    return () => { active = false; clearInterval(timer); };
  }, [personal, profileId, base, activeIds]);

  async function act(action: () => Promise<void>, success: string, refresh = true) {
    setBusy(true); setError(""); setMessage("");
    try { await action(); setMessage(success); if (refresh) setRevision(v => v + 1); }
    catch (e) { setError(e instanceof Error ? e.message : "Unable to update. Reconnect and retry."); }
    finally { setBusy(false); }
  }
  function setFilter(name: keyof Filters, value: string) {
    setFilters(previous => ({ ...previous, [name]: value, ...(name === "exam" ? { subject: "", chapter: "" } : name === "subject" ? { chapter: "" } : {}) }));
    setOffset(0);
  }
  function save(pack: Pack) {
    void act(async () => {
      await studentApi("collection/" + encodeURIComponent(pack.set_id), pack.saved ? "DELETE" : "PUT");
      setDetails(d => d?.set_id === pack.set_id ? { ...d, saved: !pack.saved } : d);
      setCatalog(current => current ? { ...current, items: current.items
        .map(p => p.set_id === pack.set_id ? { ...p, saved: !pack.saved } : p)
        .filter(p => view !== "mine" || p.saved || p.source === "My upload") } : current);
    }, pack.saved ? "Removed from My Library. Practice is unchanged." : "Saved to My Library for your account.");
  }
  function add(pack: Pack) {
    void act(async () => {
      const selected = await studentApi<Selection>(base + "/library", "POST", { set_id: pack.set_id });
      setDetails(d => d?.set_id === pack.set_id ? { ...d, selection_id: selected.id } : d);
      setCatalog(current => current ? { ...current, items: current.items.map(p => p.set_id === pack.set_id ? { ...p, selection_id: selected.id } : p) } : current);
      if (selected.pack) setSelections(current => [...current.filter(s => s.id !== selected.id), selected]);
    }, "Added to Practice for this study profile.");
  }
  function showDetails(pack: Pack) {
    setDetails(null); setVersions(null);
    void act(async () => {
      setDetails(await studentApi<Pack>("library/" + encodeURIComponent(pack.set_id) + (profileId ? "?profile_id=" + profileId : "")));
    }, "", false);
  }
  function primary(pack: Pack) {
    if (pack.availability === "unavailable") return null;
    return pack.selection_id
      ? <Link className="button primary" href={"/practice/" + profileId}>Open Practice</Link>
      : <button type="button" className="button primary" disabled={busy || loading || !profileId} onClick={() => add(pack)}>{busy ? "Please wait…" : "Add to Practice"}</button>;
  }
  const selectedFacets = currentFacets.filter(f => !filters.exam || f.exam === filters.exam);
  const subjects = [...new Set(selectedFacets.map(f => f.subject))];
  const chapters = selectedFacets.filter(f => !filters.subject || f.subject === filters.subject);
  const rows = personal ? selections.filter(s => s.pack).map(s => ({ ...s.pack!, selection_id: s.status === "removed" ? null : s.id })) : currentPage?.items || [];

  return <section className="student-library-page" aria-label={personal ? "Practice & Downloads" : "Library"}>
    <h1>{personal ? "Practice" : "Library"}</h1>
    <p className="section-subtitle">{personal ? "Continue practice or prepare selected sets on your Raspberry Pi." : "Explore question banks. Save sets for your account and choose what to practice with each profile."}</p>
    <nav aria-label="Library sections" className="library-tabs-nav">
      {personal ? <Link className="tab-chip" href={"/library/" + profileId}>Explore</Link> : <>
        <button type="button" className="tab-chip" aria-pressed={view === "explore"} onClick={() => { setView("explore"); setEditing(false); setFilters(emptyFilters); setOffset(0); }}>Explore</button>
        <button type="button" className="tab-chip" aria-pressed={view === "mine"} onClick={() => { setView("mine"); setEditing(false); setFilters({ ...emptyFilters, sort: "recent" }); setOffset(0); }}>My Library</button>
      </>}
      {!personal && <Link className="tab-chip" href={profileId ? "/practice/" + profileId : "/practice"}>Practice</Link>}
      <Link className="tab-chip" href={profileId ? "/institutes/" + profileId : "/institutes"}>Assignments</Link>
    </nav>
    {profiles.length > 0 && <label className="library-profile-field">Study profile<select aria-label="Study profile" disabled={busy} value={profileId} onChange={e => {
      const id = e.target.value; setProfileId(id); setSelections([]); setLinks([]); setCatalog(null); setDetails(null); setMessage(""); setError(""); setOffset(0);
      setFilters(previous => ({ ...previous, selected: "" }));
      localStorage.setItem("study-profile", id); onProfileChange?.(id); router.push(`/${personal ? "practice" : "library"}/${id}`);
    }}>{profiles.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}
    {!loading && !profiles.length && <p><Link href="/profiles">Create a study profile</Link> to add content to Practice. Saving is available for your account.</p>}
    {error && <div className="error-banner" role="alert"><p>{error}</p><button type="button" className="button secondary" disabled={busy} onClick={() => { setLoadedKey(""); setRevision(v => v + 1); }}>Retry</button></div>}
    {message && <p role="status">{message}</p>}
    {!personal && view === "mine" && <div className="library-personal-heading"><h2>My Library</h2><p>Saved sets and your private uploads. Saving does not add a set to Practice.</p><button type="button" className="button secondary" onClick={() => { setEditing(!editing); setRevision(v => v + 1); }}>{editing ? "Back to My Library" : "Create or Import"}</button></div>}
    {!personal && view === "mine" && !editing && profileId && <LibraryResources key={profileId} profileId={profileId} />}
    {personal && <Link className="button secondary" href={"/library/" + profileId}>Create or Import in My Library</Link>}
    {editing ? <StudentUploads key={profileId} profileId={profileId} /> : <>
      {personal && profileId && <ContinuePractice profileId={profileId} />}
      {!personal && <>
        <form className="library-filter-form" onSubmit={e => { e.preventDefault(); const data = new FormData(e.currentTarget); setFilter("search", String(data.get("search") || "").trim()); }}>
          <div className="filter-grid">
            <label>Exam<select aria-label="Exam" value={filters.exam} onChange={e => setFilter("exam", e.target.value)}><option value="">All exams and categories</option>{[...new Set(currentFacets.map(f => f.exam))].map(v => <option key={v}>{v}</option>)}</select></label>
            <label>Subject<select aria-label="Subject" value={filters.subject} onChange={e => setFilter("subject", e.target.value)}><option value="">All subjects</option>{subjects.map(v => <option key={v}>{v}</option>)}</select></label>
            <label>Chapter<select aria-label="Chapter" value={filters.chapter} onChange={e => setFilter("chapter", e.target.value)}><option value="">All chapters</option>{[...new Set(chapters.map(f => f.chapter))].filter(Boolean).map(v => <option key={v}>{v}</option>)}</select></label>
            <label>Search<input name="search" aria-label="Search question sets" maxLength={200} placeholder="Title, subject or chapter" defaultValue={filters.search} key={filters.search} /></label>
            <label>Source<select aria-label="Source" value={filters.source} onChange={e => setFilter("source", e.target.value)}><option value="">All sources</option>{[...new Set(currentFacets.map(f => f.source))].map(v => <option key={v}>{v}</option>)}</select></label>
            <label>Saved status<select aria-label="Saved status" value={filters.saved} onChange={e => setFilter("saved", e.target.value)}><option value="">All sets</option><option value="true">Saved</option><option value="false">Not saved</option></select></label>
            <label>Practice status<select aria-label="Practice status" disabled={!profileId} value={filters.selected} onChange={e => setFilter("selected", e.target.value)}><option value="">All sets</option><option value="true">In Practice</option><option value="false">Not in Practice</option></select></label>
            <label>Sort<select aria-label="Sort" value={filters.sort} onChange={e => setFilter("sort", e.target.value)}><option value="grouped">Subject and chapter</option><option value="recent">{view === "mine" ? "Recently added" : "Recently published"}</option><option value="alphabetical">Alphabetical</option><option value="questions">Question count</option></select></label>
          </div><div className="card-actions-row"><button type="submit" className="button primary" disabled={loading}>Search</button><button type="button" className="button secondary" onClick={() => { setFilters(emptyFilters); setOffset(0); }}>Clear filters</button></div>
        </form>
        {filters.exam && <details className="library-chapter-browser"><summary>Browse {filters.subject || filters.exam} chapters</summary>
          <ul>{chapters.map(f => <li key={[f.exam, f.subject, f.chapter, f.source].join(":")}><button type="button" className="button secondary" onClick={() => { setFilters(p => ({ ...p, subject: f.subject, chapter: f.chapter })); setOffset(0); }}>{f.subject} · {f.chapter || "Unspecified chapter"} · {f.questions} questions in {f.sets} sets</button></li>)}</ul>
        </details>}
        {facets?.key === facetKey && facets.next !== null && <button type="button" className="button secondary" onClick={() => {
          setBusy(true);
          void studentApi<{ items: Facet[]; next_offset: number | null }>(facetPath + "&offset=" + facets.next).then(result => {
            setFacets(previous => previous?.key === facetKey ? { ...previous, items: [...previous.items, ...result.items], next: result.next_offset } : previous);
          }).catch(e => setError(e.message)).finally(() => setBusy(false));
        }} disabled={busy}>Load more subjects and chapters</button>}
      </>}
      {loading ? <div className="student-profiles" role="status" aria-label="Loading question sets">{[0, 1, 2].map(i => <div className="content-card library-skeleton" key={i}>Loading question set…</div>)}</div> : <>
        {!rows.length && !error && <div className="empty-state"><p>{personal ? "No available packs in Practice yet." : "No question sets match this view."}</p>{personal ? <Link className="button primary" href={"/library/" + profileId}>Explore question banks</Link> : <button type="button" className="button secondary" onClick={() => { setFilters(emptyFilters); setOffset(0); }}>Clear filters</button>}</div>}
        <div className="student-profiles">{rows.map(pack => {
          const selection = personal ? selections.find(s => s.set_id === pack.set_id) : undefined;
          return <QuestionSetCard key={pack.set_id} pack={pack} selection={selection} onDetails={() => showDetails(pack)} primary={personal
            ? selection?.status !== "removed" && pack.availability !== "unavailable" && <Link className="button primary" href={"/web-practice/setup/" + profileId + "/" + encodeURIComponent(pack.set_id)}>Practice on Web</Link> : primary(pack)}>
            {!personal && <details><summary>Save options</summary><button type="button" className="button secondary" disabled={busy} onClick={() => save(pack)}>{pack.saved ? "Unsave" : "Save to My Library"}</button></details>}
            {personal && selection && <details className="pi-delivery-box"><summary>Raspberry Pi and practice options</summary>
              {!links.length && !selection.deliveries.length && <Link className="button secondary" href="/account">Connect a Raspberry Pi</Link>}
              {getDeviceRecipients(links, selection).map(({ device, delivery }) => <AssessmentDeviceStatus key={device.device_id || device.link_id} device={device} delivery={delivery} selectionStatus={selection.status} busy={busy} isDelivering={false}
                onSendToDevice={pack.availability === "unavailable" ? undefined : id => void act(async () => { await studentApi(base + "/library/" + selection.id + "/deliveries", "POST", { link_id: id }); }, "Request saved. Preparing on device.")}
                onRetryRemoval={() => void act(async () => { await studentApi(base + "/library/" + selection.id + "/retry-removal", "POST"); }, "Removal retry requested.")} />)}
              {selection.status === "removed" ? <button type="button" className="button secondary" disabled={busy || pack.availability === "unavailable"} onClick={() => add(pack)}>Add to Practice</button> : <button type="button" className="button danger" disabled={busy} onClick={() => void act(async () => { await studentApi(base + "/library/" + selection.id, "DELETE"); }, "Removed from Practice. History is retained.")}>Remove from Practice</button>}
            </details>}
          </QuestionSetCard>;
        })}</div>
        {personal && selections.filter(s => !s.pack).map(s => <article className="content-card" key={s.id}><h2>Unavailable question set</h2><p>Your history is retained.</p><button type="button" className="button secondary" disabled={busy} onClick={() => void act(async () => { await studentApi(base + "/library/" + s.id, "DELETE"); }, "Removed from Practice.")}>Remove from Practice</button></article>)}
      </>}
      {!personal && <div className="paging-actions" role="group" aria-label="Library pages"><button type="button" className="button secondary" disabled={loading || offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous page</button><button type="button" className="button secondary" disabled={loading || currentPage?.next_offset == null} onClick={() => setOffset(currentPage?.next_offset || 0)}>Next page</button></div>}
    </>}
    {details && <dialog className="modal-card library-details-dialog" aria-labelledby="library-details-title" ref={dialog => { if (dialog && !dialog.open) dialog.showModal(); }} onClose={() => setDetails(null)}>
      <h2 id="library-details-title">{details.title}</h2><p>{details.exam !== "Other" ? details.exam : ""} · {details.display_subject || details.subject} · {details.chapter}</p>
      <p>{details.question_count} questions · {details.source} · Version {details.version}</p>
      <p>Web practice: {details.web_practice === "available" ? "Available online" : "Unavailable"}. Raspberry Pi: {details.pi_compatible ? "Compatible" : "Compatibility not confirmed"}.</p>
      {details.marking && <p>Marking: correct {details.marking.correct}, wrong {details.marking.wrong}, skipped {details.marking.skip}.</p>}
      <p>{details.saved ? "Saved to My Library" : "Not saved"}. {details.selection_id ? "In Practice for this profile" : "Not in Practice for this profile"}.</p>
      <h3>Topics</h3>{Object.keys(details.topics || {}).length ? <ul>{Object.entries(details.topics!).map(([topic, count]) => <li key={topic}>{topic}: {count} questions</li>)}</ul> : <p>Topic information is unavailable.</p>}
      <h3>Difficulty</h3>{Object.keys(details.difficulties || {}).length ? <ul>{Object.entries(details.difficulties!).map(([level, count]) => <li key={level}>Level {level}: {count} questions</li>)}</ul> : <p>Difficulty information is unavailable.</p>}
      {error && <p role="alert">{error}</p>}{message && <p role="status">{message}</p>}
      <div className="card-actions-row">{primary(details)}<button type="button" className="button secondary" disabled={busy} onClick={() => save(details)}>{details.saved ? "Unsave" : "Save to My Library"}</button></div>
      {details.can_edit && <p>Your private upload. <button type="button" className="button secondary" onClick={() => { setDetails(null); setView("mine"); setEditing(true); }}>Manage private uploads</button></p>}
      <details onToggle={e => { if (e.currentTarget.open && !versions) void act(async () => { setVersions(await studentApi<Pack[]>("library/" + encodeURIComponent(details.set_id) + "/versions")); }, "", false); }}><summary>Published versions</summary>{versions ? <ul>{versions.map(v => <li key={v.version}>Version {v.version} · {v.question_count} questions</li>)}</ul> : <p>Loading versions…</p>}</details>
      <button type="button" className="button secondary" onClick={e => e.currentTarget.closest("dialog")?.close()}>Close details</button>
    </dialog>}
  </section>;
}
