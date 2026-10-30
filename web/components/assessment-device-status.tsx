"use client";
import React from "react";
import type { Delivery, DeviceLink } from "@/lib/student-api";

export interface AssessmentDeviceStatusProps {
  device: DeviceLink;
  delivery?: Delivery | null;
  selectionStatus?: string;
  isDelivering?: boolean;
  busy?: boolean;
  currentTime?: number;
  onSendToDevice?: (linkId: string) => void | Promise<void>;
  onRetryRemoval?: () => void | Promise<void>;
}

export const deliveryLabels: Record<string, string> = {
  unsent: "Not on device",
  queued: "Queued",
  device_seen: "Device received",
  downloading: "Downloading",
  downloaded: "Installing",
  installed: "Ready on Pi",
  failed: "Delivery failed",
  removal_requested: "Waiting for Raspberry Pi",
  removing: "Removing locally",
  removed: "Removed from Pi",
};

export default function AssessmentDeviceStatus({
  device,
  delivery,
  selectionStatus,
  isDelivering = false,
  busy = false,
  currentTime,
  onSendToDevice,
  onRetryRemoval,
}: AssessmentDeviceStatusProps) {
  const isRemoving = selectionStatus === "removed" || delivery?.operation === "remove";

  // Case 1: Removal lifecycle
  if (isRemoving) {
    const steps = ["Request sent", "Pi received", "Removing locally", "Complete"];
    const step =
      delivery?.status === "removed"
        ? 4
        : delivery?.status === "removing"
        ? 3
        : delivery?.status === "device_seen"
        ? 2
        : 1;

    return (
      <div className="pi-device-status-canonical removal-state" role="status" aria-label="Device removal status">
        <div className="device-header">
          <span className="device-name"><strong>{device.device_name}</strong></span>
          <span className="status-badge status-removing">Removing…</span>
        </div>
        <p className="delivery-status-label">
          {delivery?.status ? deliveryLabels[delivery.status] || delivery.status : "Waiting for Raspberry Pi"}
        </p>
        <p className="status-help-text">
          Content will become unavailable to this profile when the Pi reconnects. Retained history is safe.
        </p>
        <p className="last-seen-meta">
          Last seen: {delivery?.last_seen_at ? new Date(delivery.last_seen_at).toLocaleString() : "Awaiting heartbeat"}
        </p>
        <progress max={4} value={step} aria-label="Removal lifecycle steps" className="progress-bar-lifecycle" />
        <p className="step-breadcrumbs">{steps.slice(0, step).join(" → ")}</p>
        {delivery?.status === "failed" && onRetryRemoval && (
          <button
            type="button"
            className="button secondary btn-sm"
            disabled={busy}
            onClick={() => void onRetryRemoval()}
          >
            Retry
          </button>
        )}
      </div>
    );
  }

  // Case 2: Delivery lifecycle / Normal state
  const isQueuedOffline =
    delivery?.status === "queued" &&
    (!delivery.last_seen_at ||
      (currentTime ? currentTime - new Date(delivery.last_seen_at).getTime() >= 180000 : false));

  const statusText = isQueuedOffline
    ? "Queued - device is offline. It will download when the Pi reconnects."
    : delivery?.status
    ? deliveryLabels[delivery.status] || delivery.status
    : "Ready to send";

  const progressStep =
    delivery?.status === "installed"
      ? 4
      : delivery?.status === "downloaded"
      ? 3
      : delivery?.status === "downloading"
      ? 2
      : delivery?.status === "device_seen"
      ? 1
      : 0;

  const isInstalled = delivery?.status === "installed";
  const isPending = delivery?.status && ["queued", "device_seen", "downloading", "downloaded"].includes(delivery.status);

  return (
    <div className="pi-device-status-canonical link-delivery-row" role="region" aria-label={`Device delivery status for ${device.device_name}`}>
      <div className="device-header">
        <p className="device-name-heading"><strong>{device.device_name}</strong></p>
        {isInstalled && (
          <span className="status-pill status-ready" aria-label="Installed on device">
            ✓ Ready on Pi
          </span>
        )}
      </div>

      <p className={`delivery-status-label status-${delivery?.status || "unsent"}`}>
        {statusText}
        {delivery?.update_available && " / Update available"}
      </p>

      {delivery && (
        <progress
          max={4}
          value={progressStep}
          aria-label="Delivery lifecycle steps"
          className="progress-bar-lifecycle"
        />
      )}

      {/* Action Area: Exactly ONE action button or state indicator */}
      <div className="device-action-area">
        {(!delivery || isDelivering) && (
          <button
            type="button"
            className="button primary"
            disabled={busy || isDelivering}
            onClick={() => onSendToDevice?.(device.link_id)}
          >
            {isDelivering ? "Sending..." : "Send to Pi"}
          </button>
        )}
        {delivery?.status === "failed" && (
          <button
            type="button"
            className="button secondary btn-sm"
            disabled={busy}
            onClick={() => onSendToDevice?.(device.link_id)}
          >
            Retry
          </button>
        )}
      </div>
    </div>
  );
}
