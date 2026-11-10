// Give isolated browser workflows one selectable stream without changing the Library fixtures.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";

export function seedJeeMainStream(root, python, env) {
  const seeded = spawnSync(python, ["-c", [
    "from fastapi.testclient import TestClient",
    "from backend.app.main import app",
    "from backend.app.services.library import JEE_MAIN_INDEX_KEY",
    "with TestClient(app):",
    " app.state.storage.put(JEE_MAIN_INDEX_KEY, b'{\"total\":1,\"chapters\":[{\"id\":\"aaaaaaaaaaaaaaaaaaaaaaaa\",\"title\":\"Motion\",\"subject\":\"Physics\",\"count\":1,\"years\":[2026]}]}')",
  ].join("\n")], { cwd: root, env, encoding: "utf8" });
  assert.equal(seeded.status, 0, seeded.stderr);
}
