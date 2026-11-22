import { ApiError } from "./api";

export type StudyProfile = {
  id: string;
  account_id: string;
  name: string;
  exam_context: string;
  status: string;
  created_at?: string;
  updated_at?: string;
};

export type StudentAccount = {
  id: string;
  email: string;
  display_name: string;
  status?: string;
};

export type StudentDevice = {
  name: string;
  connection_state: string;
  last_seen_at: string | null;
  online: boolean;
};

export function deviceConnectionLabel(device: StudentDevice): string {
  switch (device.connection_state) {
    case "connected":
      return device.online ? "Online" : "Offline";
    case "pairing":
      return "Waiting for Raspberry Pi to finish connecting";
    default:
      return "Reconnection required";
  }
}

export type Pack = {
  exam?: string;
  display_subject?: string;
  source?: string;
  topics?: Record<string, number>;
  difficulties?: Record<string, number>;
  marking?: { correct: number; wrong: number; skip: number };
  can_edit?: boolean;
  pi_compatible?: boolean;
  published_at?: string;
  available?: boolean;
  set_id: string;
  version: number;
  title: string;
  subject: string;
  chapter: string;
  question_count: number;
  size_bytes: number;
  selection_id?: string | null;
  availability?: string;
  platforms?: string[];
  web_practice?: string;
  is_sample?: boolean;
  saved?: boolean;
  origin?: "official" | "student";
};

export type Delivery = {
  device_id?: string | null;
  operation?: "install" | "remove";
  revision?: number;
  last_seen_at?: string | null;
  id: string;
  link_id: string;
  status: string;
  update_available?: boolean;
  updated_at?: string;
};

export type Selection = {
  updated_at?: string;
  id: string;
  set_id: string;
  pack: Pack | null;
  deliveries: Delivery[];
  study_profile_id?: string;
  version_policy?: string;
  status?: string;
};

export type DeviceLink = {
  device_id?: string;
  link_id: string;
  status: string;
  device_name: string;
  local_profile_id: string;
};

export async function studentApi<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch('/api/student/' + path, {
    method,
    credentials: "same-origin",
    cache: "no-store",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const value = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(
      response.status,
      typeof value?.detail === "string"
        ? value.detail
        : value?.detail?.errors
        ? value.detail.message +
          ": " +
          value.detail.errors.map((e: { path: string; message: string }) => e.path + " " + e.message).join("; ")
        : value?.detail?.message || (response.status >= 500
          ? "Cloud API is temporarily unavailable. Please try again shortly."
          : "Please check your details and try again."),
    );
  }
  if (value === null) throw new ApiError(502, "Cloud API returned an unreadable response. Please try again.");
  return value as T;
}
