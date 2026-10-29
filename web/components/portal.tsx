"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  api,
  apiRaw,
  ApiError,
  type Device,
  type Version,
  type Subject,
  type Assignment,
  type Result,
  type Release,
} from "@/lib/api";
type User = { email: string; role: string };
const sections = [
  "dashboard",
  "devices",
  "content",
  "assignments",
  "results",
  "updates",
  "settings",
];
const date = (value: string | null | undefined) =>
  value ? new Date(value).toLocaleString() : "Not reported";
function Badge({ value, good = false }: { value: string; good?: boolean }) {
  return <span className={`badge ${good ? "good" : ""}`}>{value}</span>;
}
function Empty({ text }: { text: string }) {
  return <div className="empty">{text}</div>;
}
function Json({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value, null, 2)}</pre>;
}
export default function Portal({ route }: { route: string[] }) {
  const section = route[0] || "dashboard";
  const [user, setUser] = useState<User | null>(null),
    [ready, setReady] = useState(false),
    [error, setError] = useState(""),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false),
    [revision, setRevision] = useState(0);
  const [devices, setDevices] = useState<Device[]>([]),
    [versions, setVersions] = useState<Version[]>([]),
    [subjects, setSubjects] = useState<Subject[]>([]),
    [assignments, setAssignments] = useState<Assignment[]>([]),
    [results, setResults] = useState<Result[]>([]),
    [releases, setReleases] = useState<Release[]>([]),
    [metrics, setMetrics] = useState<Record<string, number | string>>({}),
    [settings, setSettings] = useState<Record<string, unknown>>({});
  const [device, setDevice] = useState<Device | null>(null),
    [result, setResult] = useState<Result | null>(null),
    [preview, setPreview] = useState<Version | null>(null),
    [file, setFile] = useState<File | null>(null),
    [targetAll, setTargetAll] = useState(true),
    [selected, setSelected] = useState<number[]>([]),
    [packId, setPackId] = useState("");
  const load = useCallback(async () => {
    try {
      const account = await api<User>("auth/me");
      setUser(account);
      if (section === "login") {
        window.location.replace("/dashboard");
        return;
      }
      if (section === "dashboard") {
        const [m, d, r] = await Promise.all([
          api<Record<string, number | string>>("dashboard"),
          api<Device[]>("devices"),
          api<Result[]>("results?limit=5"),
        ]);
        setMetrics(m);
        setDevices(d);
        setResults(r);
      }
      if (section === "devices") {
        setDevices(await api<Device[]>("devices"));
        if (route[1])
          setDevice(
            await api<Device>(`devices/${encodeURIComponent(route[1])}`),
          );
      }
      if (section === "content" || section === "assignments") {
        const [v, s, d, a] = await Promise.all([
          api<Version[]>("content"),
          api<Subject[]>("content/subjects"),
          api<Device[]>("devices"),
          api<Assignment[]>("assignments"),
        ]);
        setVersions(v);
        setSubjects(s);
        setDevices(d);
        setAssignments(a);
      }
      if (section === "results") {
        setResults(await api<Result[]>("results?limit=500"));
        if (route[1])
          setResult(
            await api<Result>(`results/${encodeURIComponent(route[1])}`),
          );
      }
      if (section === "updates") setReleases(await api<Release[]>("releases"));
      if (section === "settings")
        setSettings(await api<Record<string, unknown>>("settings"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setUser(null);
        if (section !== "login") window.location.replace("/staff/login");
      } else setError(e instanceof Error ? e.message : "Unable to load data");
    } finally {
      setReady(true);
    }
  }, [section, route]);
  useEffect(() => {
    // Hydrate from the external API; state updates occur after network requests settle.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load, revision]);
  async function action(operation: () => Promise<unknown>, success: string) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await operation();
      setMessage(success);
      setRevision((n) => n + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  function field(form: FormData, name: string) {
    return String(form.get(name) || "");
  }
  async function login(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await action(async () => {
      await api("auth/login", "POST", {
        email: field(form, "email"),
        password: field(form, "password"),
      });
      window.location.replace("/dashboard");
    }, "Signed in");
  }
  if (section === "login")
    return (
      <div className="login">
        <div className="login-story">
          <div className="brand">
            assessment<span>CLOUD PLATFORM</span>
          </div>
          <h1>
            Learning continues.
            <br />
            Connection follows.
          </h1>
          <p>
            Manage your assessment devices, publish learning content, and bring
            every result together.
          </p>
          <small>Built for classrooms. Designed for offline learning.</small>
        </div>
        <div className="login-form">
          <form onSubmit={login}>
            <div className="eyebrow">Welcome back</div>
            <h1>
              Your classroom,
              <br />
              connected.
            </h1>
            <p>Sign in with your administrator or teacher account.</p>
            <label>
              Email
              <input
                name="email"
                type="email"
                autoComplete="username"
                required
              />
            </label>
            <label>
              Password
              <input
                name="password"
                type="password"
                autoComplete="current-password"
                required
                maxLength={256}
              />
            </label>
            {error && (
              <div className="notice error" role="alert">
                {error}
              </div>
            )}
            <button disabled={busy}>
              {" "}
              {busy ? "Signing in…" : "Sign in"}{" "}
            </button>
            <p>
              <small>
                Need access? Ask your administrator to create an account.
              </small>
            </p>
          </form>
        </div>
      </div>
    );
  const visibleVersions = versions.filter((v) =>
    route[1] === "question-sets"
      ? v.set_id === route[2]
      : route[1] === "subjects"
        ? v.subject === subjects.find((s) => String(s.id) === route[2])?.name
        : true,
  );
  const title =
    section === "dashboard"
      ? "Classroom overview"
      : section === "updates"
        ? "Software releases"
        : section === "content" && route[1] === "question-sets"
          ? route[2]
          : section.charAt(0).toUpperCase() + section.slice(1);
  const deviceTable = (rows: Device[]) => (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Device</th>
            <th>Connection</th>
            <th>Last seen</th>
            <th>Software</th>
            <th>Packs</th>
            <th>Pending</th>
            <th>Pairing</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((d) => (
            <tr key={d.id}>
              <td>
                <Link href={`/devices/${d.id}`}>
                  {d.display_name || d.device_id}
                </Link>
              </td>
              <td>
                <Badge
                  value={d.online ? "Online" : "Offline"}
                  good={d.online}
                />
              </td>
              <td>{date(d.last_seen)}</td>
              <td>{d.software_version || "—"}</td>
              <td>{d.installed_pack_count ?? "—"}</td>
              <td>{d.pending_attempt_count ?? "—"}</td>
              <td>{d.status}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && (
        <Empty text="No devices yet. Request pairing from a device to get started." />
      )}
    </div>
  );
  const resultTable = (rows: Result[]) => (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Profile</th>
            <th>Assessment</th>
            <th>Device</th>
            <th>Score</th>
            <th>Accuracy</th>
            <th>Duration</th>
            <th>Submitted</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.attempt_id}>
              <td>
                <Link href={`/results/${r.attempt_id}`}>{r.profile}</Link>
              </td>
              <td>
                {r.subject || ""} / {r.title || r.set_id} · v{r.version}
              </td>
              <td>{r.device_id || "—"}</td>
              <td>{r.score}</td>
              <td>{Math.round(r.accuracy * 100)}%</td>
              <td>{Math.round(r.duration_ms / 1000)}s</td>
              <td>{date(r.submitted_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && (
        <Empty text="No synchronized attempts yet. Results appear after a device uploads." />
      )}
    </div>
  );
  return (
    <div className="shell">
      <aside className="sidebar">
        <Link href="/dashboard" className="brand">
          assessment<span>CLOUD PLATFORM</span>
        </Link>
        <nav>
          {sections.map((s, i) => (
            <Link
              key={s}
              className={section === s ? "active" : ""}
              href={`/${s}`}
            >
              <span className="muted">0{i + 1} </span>{" "}
              {s.charAt(0).toUpperCase() + s.slice(1)}
            </Link>
          ))}
        </nav>
        <footer>
          <span>
            {user?.email}
            <br />
            {user?.role}
          </span>
          <button
            className="secondary"
            disabled={busy}
            onClick={() =>
              void action(async () => {
                await api("auth/logout", "POST");
                window.location.replace("/staff/login");
              }, "Signed out")
            }
          >
            Sign out
          </button>
        </footer>
      </aside>
      <main className="main">
        <div className="topbar">
          <span>Workspace / {section}</span>
          <span>Offline learning · Connected insights</span>
        </div>
        <div className="eyebrow">Assessment workspace</div>
        <div className="heading">
          <div>
            <h1>{title}</h1>
            <p>
              {section === "dashboard"
                ? "A clear view of your devices, learning content, and synchronized results."
                : "Manage your classroom with data from the cloud."}
            </p>
          </div>
          <button
            className="secondary"
            disabled={busy}
            onClick={() => setRevision((n) => n + 1)}
          >
            Refresh data
          </button>
        </div>
        {error && (
          <div className="notice error" role="alert">
            {error}
          </div>
        )}
        {message && (
          <div className="notice" role="status">
            {message}
          </div>
        )}
        {!ready ? (
          <div className="card">Loading workspace…</div>
        ) : (
          <>
            {section === "dashboard" && (
              <>
                <div className="grid">
                  {[
                    ["Total devices", "total_devices"],
                    ["Online now", "online_devices"],
                    ["Offline devices", "offline_devices"],
                    ["Published packs", "published_packs"],
                    ["Attempts · 7 days", "recent_attempts"],
                    ["Pending attempts", "pending_attempts"],
                  ].map(([label, key]) => (
                    <div className="card" key={key}>
                      <small>{label}</small>
                      <div className="stat">{metrics[key] ?? "—"}</div>
                      <small>
                        {key === "pending_attempts"
                          ? "Reported by devices"
                          : "Live cloud data"}
                      </small>
                    </div>
                  ))}
                </div>
                <div className="card">
                  <h2>Device fleet</h2>
                  {deviceTable(devices)}
                </div>
                <div className="card">
                  <h2>Recent results</h2>
                  {resultTable(results)}
                </div>
                <p>
                  {metrics.sync_information} Devices needing attention:{" "}
                  {metrics.devices_needing_attention ?? 0}.
                </p>
              </>
            )}
            {section === "devices" && (
              <>
                {user?.role === "admin" && (
                  <div className="card">
                    <h2>Approve a device</h2>
                    <p>
                      Enter the six-digit code displayed on the assessment
                      device.
                    </p>
                    <form
                      className="row"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const f = new FormData(e.currentTarget);
                        void action(
                          () =>
                            api("pairing/approve", "POST", {
                              code: field(f, "code"),
                            }),
                          "Pairing approved. The device can now claim its credential.",
                        );
                      }}
                    >
                      <label>
                        Pairing code
                        <input
                          name="code"
                          pattern="[0-9]{6}"
                          maxLength={6}
                          required
                          placeholder="000000"
                        />
                      </label>
                      <button disabled={busy}>Approve pairing</button>
                    </form>
                  </div>
                )}
                {device && route[1] ? (
                  <>
                    <div className="card">
                      <h2>{device.display_name || device.device_id}</h2>
                      <Badge
                        value={device.online ? "Online" : "Offline"}
                        good={device.online}
                      />
                      <div className="grid">
                        {[
                          ["Last heartbeat", date(device.last_heartbeat)],
                          ["Software", device.software_version || "Unknown"],
                          [
                            "Installed packs",
                            device.installed_pack_count ?? "Unknown",
                          ],
                          [
                            "Pending attempts",
                            device.pending_attempt_count ?? "Unknown",
                          ],
                          [
                            "Free storage",
                            device.free_storage_bytes == null
                              ? "Unknown"
                              : `${Math.round(device.free_storage_bytes / 1024 / 1024)} MiB`,
                          ],
                          [
                            "Diagnostics",
                            device.diagnostic_summary || "Not reported",
                          ],
                        ].map(([k, v]) => (
                          <div key={k}>
                            <small>{k}</small>
                            <p>{v}</p>
                          </div>
                        ))}
                      </div>
                      <code>{device.device_id}</code>
                      <p>Pairing status: {device.status}</p>
                      {user?.role === "admin" && device.status === "active" && (
                        <button
                          className="danger"
                          disabled={busy}
                          onClick={() => {
                            if (
                              window.confirm(
                                "Revoke this device credential? Re-pairing will be required.",
                              )
                            )
                              void action(
                                () =>
                                  api(`devices/${device.id}/revoke`, "POST"),
                                "Device credential revoked",
                              );
                          }}
                        >
                          Revoke credential
                        </button>
                      )}
                    </div>
                    <div className="card">
                      <h2>Assigned content</h2>
                      <Json value={device.assignments} />
                      <h2>Pairing history</h2>
                      <Json value={device.pairing_sessions} />
                    </div>
                  </>
                ) : (
                  <div className="card">{deviceTable(devices)}</div>
                )}
              </>
            )}
            {section === "content" && (
              <>
                <div className="grid">
                  <div className="card">
                    <h2>Subjects & chapters</h2>
                    {subjects.map((s) => (
                      <div key={s.id}>
                        <Link href={`/content/subjects/${s.id}`}>
                          <strong>{s.name}</strong>
                        </Link>
                        <p>
                          {s.chapters.map((c) => c.name).join(" · ") ||
                            "No chapters yet"}
                        </p>
                      </div>
                    ))}
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const f = new FormData(e.currentTarget);
                        void action(
                          () =>
                            api("content/subjects", "POST", {
                              name: field(f, "name"),
                            }),
                          "Subject created",
                        );
                      }}
                    >
                      <label>
                        New subject
                        <input name="name" required maxLength={64} />
                      </label>
                      <button disabled={busy}>Create subject</button>
                    </form>
                    <details>
                      <summary>Create chapter</summary>
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          const f = new FormData(e.currentTarget);
                          void action(
                            () =>
                              api("content/chapters", "POST", {
                                subject_id: Number(field(f, "subject")),
                                name: field(f, "name"),
                              }),
                            "Chapter created",
                          );
                        }}
                      >
                        <label>
                          Subject
                          <select name="subject" required>
                            <option value="">Select subject</option>
                            {subjects.map((s) => (
                              <option key={s.id} value={s.id}>
                                {s.name}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          Chapter name
                          <input name="name" required maxLength={200} />
                        </label>
                        <button disabled={busy}>Create chapter</button>
                      </form>
                    </details>
                  </div>
                  <div className="card">
                    <h2>Upload a question pack</h2>
                    <p>
                      Use the device JSON format. New versions must increment
                      the pack version; published versions are immutable.
                    </p>
                    <label>
                      JSON pack
                      <input
                        type="file"
                        accept=".json,application/json"
                        onChange={(e) => setFile(e.target.files?.[0] || null)}
                      />
                    </label>
                    <div className="row">
                      <button
                        className="secondary"
                        disabled={busy || !file}
                        onClick={() =>
                          void action(async () => {
                            if (file!.size > 25 * 1024 * 1024)
                              throw new Error("Pack exceeds 25 MiB");
                            const report = await apiRaw<{
                              question_count: number;
                            }>("content/validate", file!);
                            setMessage(
                              `Valid pack: ${report.question_count} questions`,
                            );
                          }, "Pack validation passed")
                        }
                      >
                        Check file
                      </button>
                      <button
                        disabled={busy || !file}
                        onClick={() =>
                          void action(async () => {
                            if (file!.size > 25 * 1024 * 1024)
                              throw new Error("Pack exceeds 25 MiB");
                            await apiRaw("content/upload", file!);
                          }, "Draft uploaded. Validate the saved draft before publishing.")
                        }
                      >
                        Upload draft
                      </button>
                    </div>
                  </div>
                </div>
                <div className="card">
                  <h2>Question set versions</h2>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Question set</th>
                          <th>Subject / chapter</th>
                          <th>Version</th>
                          <th>Questions</th>
                          <th>State</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {visibleVersions.map((v) => (
                          <tr key={v.id}>
                            <td>
                              <Link
                                href={`/content/question-sets/${encodeURIComponent(v.set_id)}`}
                              >
                                {v.title}
                              </Link>
                            </td>
                            <td>
                              {v.subject} / {v.chapter}
                            </td>
                            <td>v{v.version}</td>
                            <td>{v.question_count}</td>
                            <td>
                              <Badge
                                value={v.state}
                                good={v.state === "PUBLISHED"}
                              />
                            </td>
                            <td>
                              <div className="row">
                                <button
                                  className="secondary"
                                  disabled={busy}
                                  onClick={() =>
                                    void action(
                                      async () =>
                                        setPreview(
                                          await api<Version>(
                                            `content/versions/${v.id}`,
                                          ),
                                        ),
                                      "Preview loaded",
                                    )
                                  }
                                >
                                  Preview
                                </button>
                                {(v.state === "DRAFT" ||
                                  v.state === "VALIDATED" ||
                                  v.state === "PUBLISHED") && (
                                  <button
                                    disabled={busy}
                                    onClick={() =>
                                      void action(
                                        () =>
                                          api(
                                            `content/versions/${v.id}/${v.state === "DRAFT" ? "validate" : v.state === "VALIDATED" ? "publish" : "archive"}`,
                                            "POST",
                                          ),
                                        "Version updated",
                                      )
                                    }
                                  >
                                    {v.state === "DRAFT"
                                      ? "Validate"
                                      : v.state === "VALIDATED"
                                        ? "Publish"
                                        : "Archive"}
                                  </button>
                                )}
                                {v.state === "PUBLISHED" && <>
                                  <button disabled={busy} onClick={() => void action(
                                    () => api("content/versions/" + v.id + "/student-library", "PUT", { enabled: true }),
                                    "Available in student library",
                                  )}>Show in student library</button>
                                  <button disabled={busy} onClick={() => void action(
                                    () => api("content/versions/" + v.id + "/student-library", "PUT", { enabled: false }),
                                    "Hidden from student library",
                                  )}>Hide from student library</button>
                                </>}
                                {v.state === "PUBLISHED" && (
                                  <Link
                                    className="button secondary"
                                    href="/assignments"
                                  >
                                    Assign
                                  </Link>
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {!visibleVersions.length && (
                      <Empty text="No question packs in this view. Upload your first JSON pack." />
                    )}
                  </div>
                </div>
                {preview && (
                  <div className="card">
                    <div className="row">
                      <h2>
                        {preview.title} · v{preview.version} preview
                      </h2>
                      <button
                        className="secondary"
                        onClick={() => setPreview(null)}
                      >
                        Close
                      </button>
                    </div>
                    <p>
                      {preview.question_count} questions · {preview.size_bytes}{" "}
                      bytes
                    </p>
                    <code>SHA-256 {preview.sha256}</code>
                    <Json value={preview.pack} />
                  </div>
                )}
              </>
            )}
            {section === "assignments" && (
              <>
                <div className="card">
                  <h2>Assign published content</h2>
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      void action(
                        () =>
                          api("assignments", "POST", {
                            pack_id: Number(packId),
                            all_devices: targetAll,
                            device_ids: targetAll ? [] : selected,
                          }),
                        "Content assigned",
                      );
                    }}
                  >
                    <label>
                      Question pack
                      <select
                        required
                        value={packId}
                        onChange={(e) => setPackId(e.target.value)}
                      >
                        <option value="">Select published version</option>
                        {versions
                          .filter((v) => v.state === "PUBLISHED")
                          .map((v) => (
                            <option value={v.pack_id!} key={v.id}>
                              {v.title} · v{v.version} · {v.subject}
                            </option>
                          ))}
                      </select>
                    </label>
                    <label>
                      Audience
                      <select
                        value={targetAll ? "all" : "selected"}
                        onChange={(e) => setTargetAll(e.target.value === "all")}
                      >
                        <option value="all">All devices</option>
                        <option value="selected">Selected devices</option>
                      </select>
                    </label>
                    {!targetAll &&
                      devices.map((d) => (
                        <label key={d.id}>
                          <span>
                            <input
                              type="checkbox"
                              checked={selected.includes(d.id)}
                              onChange={(e) =>
                                setSelected((s) =>
                                  e.target.checked
                                    ? [...s, d.id]
                                    : s.filter((id) => id !== d.id),
                                )
                              }
                            />{" "}
                            {d.display_name || d.device_id}
                          </span>
                        </label>
                      ))}
                    <button disabled={busy || (!targetAll && !selected.length)}>
                      Save assignment
                    </button>
                  </form>
                </div>
                <div className="card">
                  <h2>Current assignments</h2>
                  {assignments.map((a) => (
                    <div className="row" key={a.id}>
                      <p>
                        {versions.find((v) => v.pack_id === a.pack_id)?.title ||
                          `Pack ${a.pack_id}`}{" "}
                        →{" "}
                        {a.device_id == null
                          ? "All devices"
                          : devices.find((d) => d.id === a.device_id)
                              ?.display_name || `Device ${a.device_id}`}
                      </p>
                      <button
                        className="secondary"
                        disabled={busy}
                        onClick={() =>
                          void action(
                            () => api(`assignments/${a.id}`, "DELETE"),
                            "Assignment removed",
                          )
                        }
                      >
                        Remove
                      </button>
                    </div>
                  ))}
                  {!assignments.length && (
                    <Empty text="No content assigned yet." />
                  )}
                </div>
              </>
            )}
            {section === "results" &&
              (result && route[1] ? (
                <>
                  <div className="card">
                    <h2>{result.title || result.set_id}</h2>
                    <p>
                      Profile {result.profile} · Device {result.device_id} ·{" "}
                      {date(result.submitted_at)}
                    </p>
                    <div className="grid">
                      {[
                        ["Score", result.score],
                        ["Accuracy", `${Math.round(result.accuracy * 100)}%`],
                        ["Correct", result.correct],
                        ["Wrong", result.wrong],
                        ["Skipped", result.skipped],
                        [
                          "Duration",
                          `${Math.round(result.duration_ms / 1000)}s`,
                        ],
                        ["Sure but wrong", result.sure_but_wrong],
                        ["Guessed right", result.guessed_right],
                      ].map(([k, v]) => (
                        <div key={k}>
                          <small>{k}</small>
                          <div className="stat">{v}</div>
                        </div>
                      ))}
                    </div>
                    <h2>Confidence breakdown</h2>
                    <div className="row">
                      {Object.entries(result.confidence).map(([k, v]) => (
                        <Badge key={k} value={`${k}: ${v}`} />
                      ))}
                    </div>
                  </div>
                  <div className="card">
                    <h2>Question responses</h2>
                    <div className="table-wrap">
                      <table>
                        <thead>
                          <tr>
                            <th>Question</th>
                            <th>Answer</th>
                            <th>Outcome</th>
                            <th>Confidence</th>
                            <th>Response time</th>
                          </tr>
                        </thead>
                        <tbody>
                          {result.responses?.map((r) => (
                            <tr key={r.question_id}>
                              <td>{r.question_id}</td>
                              <td>{r.selected_key || "Skipped"}</td>
                              <td>
                                {r.is_correct == null
                                  ? "Skipped"
                                  : r.is_correct
                                    ? "Correct"
                                    : "Wrong"}
                              </td>
                              <td>{r.confidence || "—"}</td>
                              <td>{r.response_time_ms} ms</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </>
              ) : (
                <div className="card">
                  <h2>Synchronized attempts</h2>
                  <p>
                    Most recent 500 attempts. Student identifiers come from the
                    device; names and PINs are never uploaded.
                  </p>
                  {resultTable(results)}
                </div>
              ))}
            {section === "updates" && (
              <>
                <div className="card">
                  <h2>Published releases</h2>
                  {releases.map((r) => (
                    <details key={r.version}>
                      <summary>
                        {r.version} · {date(r.published_at)}
                      </summary>
                      <Json value={r.manifest} />
                    </details>
                  ))}
                  {!releases.length && (
                    <Empty text="No software releases published." />
                  )}
                </div>
                {user?.role === "admin" && (
                  <div className="card">
                    <h2>Publish a signed release</h2>
                    <p>
                      Upload a release JSON envelope containing manifest,
                      signature, and artifact_base64. The server verifies the
                      preconfigured Ed25519 key and artifact integrity. Total
                      envelope limit: 25 MiB.
                    </p>
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const f = new FormData(e.currentTarget);
                        const release = f.get("release") as File;
                        void action(async () => {
                          if (release.size > 25 * 1024 * 1024)
                            throw new Error("Envelope exceeds 25 MiB");
                          await api(
                            "releases",
                            "POST",
                            JSON.parse(await release.text()),
                          );
                        }, "Signed release published");
                      }}
                    >
                      <label>
                        Release envelope
                        <input
                          name="release"
                          type="file"
                          required
                          accept=".json"
                        />
                      </label>
                      <button disabled={busy}>Verify & publish release</button>
                    </form>
                  </div>
                )}
              </>
            )}
            {section === "settings" && (
              <>
                <div className="card">
                  <h2>Workspace configuration</h2>
                  <p>
                    Signed in as {user?.email} · {user?.role}
                  </p>
                  <Json value={settings} />
                </div>
                {user?.role === "admin" && (
                  <div className="card">
                    <h2>Create an account</h2>
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const f = new FormData(e.currentTarget);
                        void action(
                          () =>
                            api("users", "POST", {
                              email: field(f, "email"),
                              password: field(f, "password"),
                              role: field(f, "role"),
                            }),
                          "Account created",
                        );
                      }}
                    >
                      <label>
                        Email
                        <input
                          name="email"
                          required
                          type="email"
                          autoComplete="off"
                        />
                      </label>
                      <label>
                        Initial password
                        <input
                          name="password"
                          required
                          type="password"
                          minLength={12}
                          maxLength={256}
                          autoComplete="new-password"
                        />
                      </label>
                      <label>
                        Role
                        <select name="role">
                          <option value="teacher">Teacher</option>
                          <option value="admin">Administrator</option>
                        </select>
                      </label>
                      <button disabled={busy}>Create account</button>
                    </form>
                  </div>
                )}
              </>
            )}
            {!sections.includes(section) && (
              <div className="card">
                <h2>Page not found</h2>
                <Link href="/dashboard">Return to dashboard</Link>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
