export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await fetch(`/api/admin/${path}`, {
    method,
    credentials: "same-origin",
    cache: "no-store",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const value = await response.json();
  if (!response.ok)
    throw new ApiError(
      response.status,
      typeof value.detail === "string"
        ? value.detail
        : JSON.stringify(value.detail || value),
    );
  return value as T;
}
export type Device = {
  id: number;
  device_id: string;
  display_name: string | null;
  online: boolean;
  status: string;
  last_seen: string | null;
  last_heartbeat: string | null;
  software_version: string | null;
  installed_pack_count: number | null;
  pending_attempt_count: number | null;
  free_storage_bytes: number | null;
  diagnostic_summary: string | null;
  assignments?: Assignment[];
  pairing_sessions?: { id: string; status: string; expires_at: string }[];
};
export type Version = {
  id: number;
  set_id: string;
  version: number;
  state: string;
  pack_id: number | null;
  title: string;
  subject: string;
  chapter: string;
  question_count: number;
  sha256: string;
  size_bytes: number;
  published_at: string | null;
  pack?: unknown;
};
export type Subject = {
  id: number;
  name: string;
  chapters: { id: number; name: string }[];
};
export type Assignment = {
  id: number;
  pack_id: number;
  device_id: number | null;
  created_at: string;
};
export type Result = {
  attempt_id: string;
  profile: string;
  device_id: string;
  set_id: string;
  version: number;
  subject: string | null;
  title: string | null;
  score: number;
  accuracy: number;
  duration_ms: number;
  submitted_at: string;
  correct: number;
  wrong: number;
  skipped: number;
  confidence: Record<string, number>;
  sure_but_wrong: number;
  guessed_right: number;
  responses?: {
    question_id: string;
    selected_key: string | null;
    confidence: string | null;
    is_correct: boolean | null;
    response_time_ms: number;
    marked_review: boolean;
  }[];
};
export type Release = {
  version: string;
  manifest: unknown;
  signature: string;
  published_at: string;
};

export async function apiRaw<T>(path: string, body: File): Promise<T> {
  const response = await fetch(`/api/admin/${path}`, {
    method: "POST",
    credentials: "same-origin",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body,
  });
  const value = await response.json();
  if (!response.ok)
    throw new ApiError(
      response.status,
      typeof value.detail === "string"
        ? value.detail
        : JSON.stringify(value.detail || value),
    );
  return value as T;
}
