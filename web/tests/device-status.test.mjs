import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import { test } from "node:test";
import ts from "typescript";

const require = createRequire(import.meta.url);
const React = require("react");

function compile(file, imports = {}) {
  const code = ts.transpileModule(readFileSync(new URL(file, import.meta.url), "utf8"), {
    compilerOptions: {
      target: ts.ScriptTarget.ES2022,
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      esModuleInterop: true,
    },
  }).outputText;
  const output = { exports: {} };
  new Function("require", "module", "exports", code)(
    (id) => imports[id] || require(id),
    output,
    output.exports
  );
  return output.exports;
}

const DeviceStatusModule = compile("../components/assessment-device-status.tsx", { react: React });
const AssessmentDeviceStatus = DeviceStatusModule.default;

const mockDevice = {
  link_id: "link-pi-1",
  device_name: "Alex's Raspberry Pi",
  status: "linked",
  local_profile_id: "local-1",
};

function nodes(tree) {
  if (tree == null || typeof tree === "boolean") return [];
  if (Array.isArray(tree)) return tree.flatMap(nodes);
  if (typeof tree !== "object") return [tree];
  return [tree, ...nodes(tree.props?.children)];
}

function text(tree) {
  return nodes(tree)
    .filter((n) => typeof n === "string" || typeof n === "number")
    .join(" ")
    .replace(/\s+/g, " ");
}

function button(tree, label) {
  return nodes(tree).find((n) => n?.type === "button" && text(n).includes(label));
}

test("AssessmentDeviceStatus: Not on device state shows Send to Pi action and device name", () => {
  const tree = AssessmentDeviceStatus({
    device: mockDevice,
    delivery: null,
    onSendToDevice: () => {},
  });
  const t = text(tree);
  assert.ok(t.includes("Alex's Raspberry Pi"));
  assert.ok(t.includes("Not on device") || t.includes("Ready to send"));
  assert.ok(button(tree, "Send to Pi") !== undefined);
  assert.equal(button(tree, "Ready on Pi"), undefined);
});

test("AssessmentDeviceStatus: Queued state shows Queued and no Send to Pi button", () => {
  const delivery = { id: "d1", link_id: "link-pi-1", status: "queued", last_seen_at: new Date().toISOString() };
  const tree = AssessmentDeviceStatus({
    device: mockDevice,
    delivery,
  });
  const t = text(tree);
  assert.ok(t.includes("Queued"));
  const btn = button(tree, "Send to Pi");
  assert.equal(btn, undefined, "Send to Pi must not be active when queued");
});

test("AssessmentDeviceStatus: Device received, Downloading, and Installing states", () => {
  for (const [status, label, expectedProgress] of [
    ["device_seen", "Device received", 1],
    ["downloading", "Downloading", 2],
    ["downloaded", "Installing", 3],
  ]) {
    const delivery = { id: "d1", link_id: "link-pi-1", status, last_seen_at: new Date().toISOString() };
    const tree = AssessmentDeviceStatus({
      device: mockDevice,
      delivery,
    });
    const t = text(tree);
    assert.ok(t.includes(label), `Expected label ${label} for status ${status}`);
    const progress = nodes(tree).find((n) => n?.type === "progress");
    assert.equal(progress?.props?.value, expectedProgress);
    assert.equal(button(tree, "Send to Pi"), undefined);
  }
});

test("AssessmentDeviceStatus: Installed state renders ✓ Ready on Pi and NEVER Send to Pi", () => {
  const delivery = { id: "d1", link_id: "link-pi-1", status: "installed", last_seen_at: new Date().toISOString() };
  const tree = AssessmentDeviceStatus({
    device: mockDevice,
    delivery,
  });
  const t = text(tree);
  assert.ok(t.includes("Ready on Pi"));
  assert.equal(button(tree, "Send to Pi"), undefined, "Must NOT render Send to Pi when installed");
  // Completion is one current status, with no lingering operation timeline.
  const progress = nodes(tree).find((n) => n?.type === "progress");
  assert.equal(progress, undefined);
  assert.equal((t.match(/Ready on Pi/g) || []).length, 1);
});

test("AssessmentDeviceStatus: Removal lifecycle states disable conflicting actions", () => {
  for (const [status, step] of [
    ["removal_requested", 1],
    ["device_seen", 2],
    ["removing", 3],
    ["removed", 4],
  ]) {
    const delivery = {
      id: "d1",
      link_id: "link-pi-1",
      status,
      operation: "remove",
      last_seen_at: new Date().toISOString(),
    };
    const tree = AssessmentDeviceStatus({
      device: mockDevice,
      delivery,
      selectionStatus: "removed",
    });
    const t = text(tree);
    assert.ok(t.includes(status === "removed" ? "Removed from Pi" : "Removing from device"));
    if (status === "removed") assert.ok(!t.includes("Removing"));
    assert.equal(button(tree, "Send to Pi"), undefined, "Must never offer Send to Pi during removal");
    const progress = nodes(tree).find((n) => n?.type === "progress");
    assert.equal(progress?.props?.value, status === "removed" ? undefined : step);
  }
});

test("latest selected intent cannot render an old removal as current", () => {
  const state = DeviceStatusModule.getContentDeviceState("active", { operation: "remove", status: "removed" });
  assert.equal(state.label, "Not on device");
  assert.equal(state.active, false);
  assert.equal(state.removal, false);
  const tree = AssessmentDeviceStatus({ device: mockDevice, selectionStatus: "active", delivery: { operation: "remove", status: "removed" } });
  assert.ok(!text(tree).includes("Removed from Pi"));
});

test("device identity deduplicates historical links and old polls cannot overwrite re-add", () => {
  const previous = { id: "s", status: "active", deliveries: [{ id: "d", link_id: "new", device_id: "pi", revision: 12, operation: "install", status: "queued" }] };
  const stale = { id: "s", status: "removed", deliveries: [{ id: "d", link_id: "old", device_id: "pi", revision: 11, operation: "remove", status: "removed" }] };
  assert.equal(DeviceStatusModule.latestSelection(previous, stale), previous);
  assert.equal(DeviceStatusModule.getDeviceRecipients([{ ...mockDevice, device_id: "pi", link_id: "new" }], stale).length, 1);
});

test("AssessmentDeviceStatus: Failed states offer Retry", () => {
  let retried = false;
  const delivery = {
    id: "d1",
    link_id: "link-pi-1",
    status: "failed",
    operation: "remove",
    last_seen_at: new Date().toISOString(),
  };
  const tree = AssessmentDeviceStatus({
    device: mockDevice,
    delivery,
    selectionStatus: "removed",
    onRetryRemoval: () => {
      retried = true;
    },
  });
  const retryBtn = button(tree, "Retry");
  assert.ok(retryBtn !== undefined);
  retryBtn.props.onClick();
  assert.equal(retried, true);
});
