"use client";
import Link from "next/link";
import StudentHome from "@/components/student-home";
import AccountDevices from "@/components/account-devices";
import StudentLibrary from "@/components/student-library";
import BrowserPractice from "@/components/browser-practice";
import StudentInstitutes from "@/components/student-institutes";
import StudentHistory from "@/components/student-history";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError } from "@/lib/api";
import { studentApi, type StudentAccount, type StudyProfile } from "@/lib/student-api";
const navigation = [
  ["", "Home"], ["profiles", "Profiles"], ["library", "Library"],
  ["practice", "Practice & Downloads"], ["history", "History"],
  ["institute", "Institute"], ["analytics", "Analytics"], ["account", "Account & Devices"],
];
export default function StudentPortal({ route }: { route: string[] }) {
  const router = useRouter();
  const section = route[0] || "";
  const profileId = section === "profiles" ? route[1] : undefined;
  const analyticsId = section === "analytics" ? route[1] : undefined;
  const authPage = section === "login" || section === "register";
  const [rememberedProfile, setRememberedProfile] = useState("");
  const routeProfile = ["profiles", "library", "practice", "analytics", "institute"].includes(section) ? route[1] :
    section === "history" && route[1] === "profile" ? route[2] : undefined;
  const navigationProfile = routeProfile || rememberedProfile;
  function studentPath(path: string) {
    if (navigationProfile && ["library", "practice", "analytics", "institute"].includes(path)) return "/" + path + "/" + navigationProfile;
    if (navigationProfile && path === "history") return "/history/profile/" + navigationProfile;
    return "/" + path;
  }
  const [account, setAccount] = useState<StudentAccount | null>(null);
  const [profiles, setProfiles] = useState<StudyProfile[]>([]);
  const [profile, setProfile] = useState<StudyProfile | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const me = await studentApi<StudentAccount>("me");
        if (!active) return;
        setAccount(me);
        if (authPage) { window.location.replace("/profiles"); return; }
        const available = await studentApi<StudyProfile[]>("profiles");
        if (!active) return;
        setProfiles(available);
        const preferred = routeProfile || localStorage.getItem("study-profile");
        const selected = available.find(p => p.id === preferred && p.status === "active") || available.find(p => p.status === "active");
        setRememberedProfile(selected?.id || "");
        if (selected) localStorage.setItem("study-profile", selected.id);
        if (section === "analytics") {
          setProfile(null); setError("");
          const list = await studentApi<StudyProfile[]>("profiles");
          if (active) setProfiles(list);
          if (analyticsId) {
            await studentApi("profiles/" + encodeURIComponent(analyticsId) + "/analytics");
            if (active) setProfile(list.find(p => p.id === analyticsId) || null);
          }
        }
        if (section === "profiles") {
          setProfile(null);
          if (profileId) {
            const detail = await studentApi<StudyProfile>("profiles/" + encodeURIComponent(profileId));
            if (active) setProfile(detail);
          } else {
            const list = await studentApi<StudyProfile[]>("profiles");
            if (active) setProfiles(list);
          }
        }
      } catch (e) {
        if (!active) return;
        if (e instanceof ApiError && e.status === 401) {
          if (!authPage) window.location.replace("/login");
        } else setError(e instanceof Error ? e.message : "Unable to load your account.");
      } finally { if (active) setLoading(false); }
    }
    void load();
    return () => { active = false; };
  }, [section, profileId, authPage, analyticsId, routeProfile]);
  async function perform(action: () => Promise<void>) {
    setError(""); setMessage(""); setBusy(true);
    try { await action(); }
    catch (e) {
      if (e instanceof ApiError && e.status === 401 && !authPage) window.location.replace("/login");
      else setError(e instanceof Error ? e.message : "Unable to save. Please try again.");
    } finally { setBusy(false); }
  }
  function authenticate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void perform(async () => {
      await studentApi("auth/" + section, "POST", {
        email: data.get("email"), password: data.get("password"),
        ...(section === "register" ? { display_name: data.get("display_name") } : {}),
      });
      window.location.replace("/profiles");
    });
  }
  function saveProfile(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void perform(async () => {
      const saved = await studentApi<StudyProfile>(
        profile ? "profiles/" + profile.id : "profiles", profile ? "PATCH" : "POST",
        { name: data.get("name"), exam_context: data.get("exam_context") },
      );
      setMessage(profile ? "Study Profile saved." : "Study Profile created.");
      if (profile) setProfile(saved);
      else router.push("/profiles/" + saved.id);
    });
  }
  return <div className="student-site"><a className="skip-link" href="#student-content">Skip to content</a>
    <header className="student-header"><Link href="/" className="brand">Assessment</Link>
      <span>Your space to study</span><Link href="/teaching">Institute teaching</Link><Link href="/staff/login">Staff portal</Link>
    </header>
    {authPage ? <main id="student-content" className="student-main">
      <h1>{section === "register" ? "Create your student account" : "Student login"}</h1>
      <p>Keep your study profiles together, wherever you learn.</p>
      {error && <p role="alert">{error}</p>}
      <form onSubmit={authenticate}>
        {section === "register" && <label>Display name<input name="display_name" required maxLength={200} autoComplete="name" /></label>}
        <label>Email<input name="email" type="email" required maxLength={255} autoComplete="email" /></label>
        <label>Password<input name="password" type="password" required minLength={section === "register" ? 12 : 1} maxLength={256} autoComplete={section === "register" ? "new-password" : "current-password"} /></label>
        <button disabled={busy}>{busy ? "Please wait..." : section === "register" ? "Create account" : "Log in"}</button>
      </form>
      <Link href={section === "register" ? "/login" : "/register"}>{section === "register" ? "Already have an account? Log in" : "Create a student account"}</Link>
    </main> : <>
      <nav className="student-nav" aria-label="Student navigation">{navigation.map(([path, label]) =>
        <Link key={path} href={studentPath(path)} aria-current={section === path ? "page" : undefined}>{label}</Link>)}</nav>
      <main id="student-content" className="student-main">
        {error && <p role="alert">{error}</p>}{message && <p role="status">{message}</p>}
        {loading ? <p role="status">Loading your account...</p> : account && <>
          <p>Signed in as: {account.display_name} ({account.email})</p>
          {navigationProfile && <p>Study Profile: {profile?.name || profiles.find(p => p.id === navigationProfile)?.name || "Selected in page below"} <Link href="/profiles">Change</Link></p>}
          {section === "" && <StudentHome account={account} onProfileChange={setRememberedProfile} />}
          {section === "profiles" && !profileId && <>
            <h1>Your Study Profiles</h1><p>{profiles.filter(p => p.status === "active").length} / 3 active Study Profiles</p>
            <div className="student-profiles">{profiles.map(p => <article key={p.id}>
              <h2>{p.name}</h2><p>{p.exam_context} / {p.status}</p><Link href={"/profiles/" + p.id}>Open</Link>
            </article>)}</div>
            {!profiles.length && <p>Create your first study profile.</p>}
            <h2>{profiles.filter(p => p.status === "active").length < 3 ? "+ Create Profile" : "3 / 3 profiles — Profile limit reached"}</h2>
          </>}
          {section === "profiles" && (!profileId || profile) && <>
            {profile && <><h1>{profile.name}</h1><p>{profile.exam_context} / {profile.status}</p></>}
            {(profile ? profile.status !== "archived" : profiles.filter(p => p.status === "active").length < 3) && <form key={profile?.id || "new"} onSubmit={saveProfile}>
              <label>Profile name<input name="name" required maxLength={200} defaultValue={profile?.name} /></label>
              <label>Exam context<input name="exam_context" required maxLength={100} placeholder="For example, NEET" defaultValue={profile?.exam_context} /></label>
              <button disabled={busy}>{busy ? "Saving..." : profile ? "Save profile" : "Create profile"}</button>
            </form>}
            {profile?.status === "active" && <button disabled={busy} onClick={() => {
              if (window.confirm("Archive this study profile? Its history will be retained.")) void perform(async () => {
                setProfile(await studentApi<StudyProfile>("profiles/" + profile.id + "/archive", "POST"));
                setMessage("Study Profile archived. History is retained.");
              });
            }}>Archive profile</button>}
            {profile?.status === "archived" && <button disabled={busy} onClick={() => void perform(async () => {
              setProfile(await studentApi<StudyProfile>("profiles/" + profile.id + "/restore", "POST"));
              setMessage("Study Profile restored.");
            })}>Restore profile</button>}
            {profile && <><p><Link href={"/practice/" + profile.id}>Practice & Downloads</Link></p><p><Link href={"/library/" + profile.id}>Browse Library</Link></p><p><Link href={"/history/profile/" + profile.id}>Study Profile History</Link></p><p><Link href="/account">Account &amp; Devices</Link> — profiles sync automatically to your connected Raspberry Pi.</p><p><Link href="/profiles">All profiles</Link></p></>}
          </>}
          {section === "analytics" && <><h1>Analytics</h1><p>Your performance analytics will appear here.</p>
            <p>Your assessment history is being preserved for future analytics. Detailed metrics have not yet been enabled.</p>
            <label>Study Profile<select value={analyticsId || ""} onChange={e => router.push("/analytics/" + e.target.value)}>
              <option value="">Choose a study profile</option>{profiles.map(p => <option key={p.id} value={p.id}>{p.name} / {p.exam_context}</option>)}
            </select></label>
            {profile && profile.id === analyticsId && !error && <><p>Selected Study Profile: {profile.name} / {profile.exam_context}</p>
              <Link href={"/history/profile/" + profile.id}>View History</Link></>}
          </>}
          {section === "library" && <StudentLibrary personal={false} initialProfileId={route[1]} />}
          {section === "practice" && <StudentLibrary personal={true} initialProfileId={route[1]} />}
          {section === "institute" && <StudentInstitutes key={route[1] || "institute"} initialProfileId={route[1]} />}
          {section === "history" && <StudentHistory route={route.slice(1)} />}
          {section === "web-practice" && <BrowserPractice route={route.slice(1)} />}
          {section === "account" && <><AccountDevices account={account} />
            <button disabled={busy} onClick={() => void perform(async () => { await studentApi("auth/logout", "POST"); window.location.replace("/login"); })}>Log out</button></>}
          {section !== "web-practice" && !navigation.some(([path]) => path === section) && <h1>Page not found</h1>}
        </>}
      </main>
    </>}
  </div>;
}
