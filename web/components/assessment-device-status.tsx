"use client";
import React from "react";
import type { Delivery, DeviceLink, Selection } from "@/lib/student-api";

export interface AssessmentDeviceStatusProps {
  device: DeviceLink;
  delivery?: Delivery | null;
  selectionStatus?: string;
  isDelivering?: boolean;
  busy?: boolean;
  currentTime?: number;
  className?: string;
  actionError?: string;
  onSendToDevice?: (linkId: string) => void | Promise<void>;
  onRetryRemoval?: () => void | Promise<void>;
}

export function getContentDeviceState(selectionStatus: string | undefined, delivery?: Delivery | null, now = Date.now()) {
  const selected = selectionStatus !== "removed";
  const online = Boolean(delivery?.last_seen_at && now - Date.parse(delivery.last_seen_at) < 180000);
  if (selected && delivery?.operation === "remove") return { label: "Not on device", step: 0, active: false, removal: false, retry: false, send: true };
  const removal = !selected || delivery?.operation === "remove";
  if (removal) {
    const removed = delivery?.status === "removed";
    const failed = delivery?.status === "failed";
    return { label: removed ? "Removed from Pi" : failed ? "Removal failed" : online ? "Removing from device…" : "Waiting for device",
      step: removed ? 4 : delivery?.status === "removing" ? 3 : delivery?.status === "device_seen" ? 2 : 1,
      active: !removed && !failed, removal: true, retry: failed, send: false };
  }
  const status = delivery?.status;
  const labels: Record<string, string> = { queued: online ? "Queued" : "Waiting for device", device_seen: "Device received",
    downloading: "Downloading", downloaded: "Installing", installed: "Ready on Pi", failed: "Delivery failed",
    revoked: "Device access unavailable", unavailable: "Content unavailable", removed: "Not on device" };
  return { label: status ? labels[status] || "Preparing on device…" : "Not on device",
    step: status === "installed" ? 4 : status === "downloaded" ? 3 : status === "downloading" ? 2 : status === "device_seen" ? 1 : 0,
    active: Boolean(status && ["queued", "device_seen", "downloading", "downloaded"].includes(status)),
    removal: false, retry: status === "failed", send: !delivery || status === "removed" };
}

export function getDeviceRecipients(links: DeviceLink[], selection: Selection) {
  const recipients = new Map<string, { device: DeviceLink; delivery?: Delivery }>();
  for (const device of links) {
    const delivery = selection.deliveries.find(d => d.link_id === device.link_id);
    if (!delivery && (selection.status === "removed" || selection.pack === null)) continue;
    const key = device.device_id || device.link_id;
    const existing = recipients.get(key);
    if (existing?.delivery && (!delivery || (existing.delivery.revision || 0) > (delivery.revision || 0))) continue;
    recipients.set(key, { device, delivery });
  }
  for (const delivery of selection.deliveries) {
    if (links.some(link => link.link_id === delivery.link_id)) continue;
    const key = delivery.device_id || delivery.link_id;
    if (recipients.has(key)) continue;
    recipients.set(key, { device: { link_id: delivery.link_id, device_id: delivery.device_id || undefined,
      device_name: "Assessment Device", status: "linked", local_profile_id: "" }, delivery });
  }
  return [...recipients.values()];
}

export function latestSelection(previous: Selection | undefined, incoming: Selection) {
  if (!previous) return incoming;
  const revision = (selection: Selection) => Math.max(0, ...selection.deliveries.map(d => d.revision || 0));
  if (revision(previous) > revision(incoming)) return previous;
  const modified = (selection: Selection) => Math.max(0, Date.parse(selection.updated_at || "") || 0,
    ...selection.deliveries.map(d => Date.parse(d.updated_at || "") || 0));
  if (revision(previous) === revision(incoming) && modified(previous) > modified(incoming)) return previous;
  return incoming;
}

export default function AssessmentDeviceStatus({ device, delivery, selectionStatus, isDelivering = false,
  busy = false, currentTime, className = "", actionError, onSendToDevice, onRetryRemoval }: AssessmentDeviceStatusProps) {
  const state = getContentDeviceState(selectionStatus, delivery, currentTime);
  // Pure status view: parent owns geometry-matched loading/empty states.
  return (
    <div className={`pi-device-status-canonical ${className}`} role="region" aria-label={`Device status for ${device.device_name}`}>
      <p className="device-name-heading"><strong>{device.device_name}</strong></p>
      <p className="delivery-status-label" role="status">{state.label}</p>
      {actionError && <p className="card-error-state" role="alert">{actionError}</p>}
      {state.active && <progress max={4} value={state.step} aria-label={state.removal ? "Removal lifecycle steps" : "Delivery lifecycle steps"} className="progress-bar-lifecycle" />}
      {state.removal && <p className="status-help-text">{delivery?.status === "removed" ? "Removed from this profile. Retained history is safe." : "Retained history is safe."}</p>}
      {state.send && onSendToDevice && <button type="button" className="button secondary" disabled={busy || isDelivering}
        onClick={() => void onSendToDevice(device.link_id)}>{isDelivering ? "Sending…" : "Send to Pi"}</button>}
      {state.retry && (state.removal ? onRetryRemoval : onSendToDevice) && <button type="button" className="button secondary" disabled={busy}
        onClick={() => void (state.removal ? onRetryRemoval?.() : onSendToDevice?.(device.link_id))}>Retry</button>}
    </div>
  );
}
