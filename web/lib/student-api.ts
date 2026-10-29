import { ApiError } from "./api";
export type StudyProfile = {
  id: string; account_id: string; name: string; exam_context: string; status: string;
};
export type StudentAccount = { id: string; email: string; display_name: string };
export async function studentApi<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch('/api/student/' + path, {
    method, credentials: "same-origin", cache: "no-store",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const value = await response.json();
  if (!response.ok) throw new ApiError(response.status,
    typeof value.detail === "string" ? value.detail : value.detail?.errors ? value.detail.message + ": " + value.detail.errors.map((e: {path: string; message: string}) => e.path + " " + e.message).join("; ") : value.detail?.message || "Please check your details and try again.");
  return value as T;
}
