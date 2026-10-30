/**
 * Human-readable relative date and duration formatters.
 */

export function formatRelativeTime(
  isoString: string | null | undefined,
  baseTime?: number
): string {
  if (!isoString) return "Never";
  try {
    const date = new Date(isoString);
    if (isNaN(date.getTime())) return "Unknown";

    const now = baseTime ?? Date.now();
    const diffSec = Math.floor((now - date.getTime()) / 1000);

    if (diffSec < 45) return "Just now";
    if (diffSec < 90) return "1 minute ago";
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)} minutes ago`;
    if (diffSec < 7200) return "1 hour ago";
    if (diffSec < 86400) {
      const hours = Math.floor(diffSec / 3600);
      return `${hours} hour${hours > 1 ? "s" : ""} ago`;
    }
    if (diffSec < 172800) return "Yesterday";
    if (diffSec < 604800) {
      const days = Math.floor(diffSec / 86400);
      return `${days} days ago`;
    }

    return date.toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: date.getFullYear() !== new Date(now).getFullYear() ? "numeric" : undefined,
    });
  } catch {
    return String(isoString);
  }
}

export function formatGreeting(hour?: number): string {
  const h = hour ?? new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  return "Good evening";
}
