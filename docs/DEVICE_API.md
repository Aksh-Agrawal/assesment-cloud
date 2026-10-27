# Stable device API

See [DEVICE_CLOUD_CONTRACT.md](DEVICE_CLOUD_CONTRACT.md) for exact payloads, retry rules, signatures and acknowledgements. Configure device `ASSESS_API_URL` to the FastAPI origin, not the web origin.

| Capability | Canonical endpoint | Optional alias |
|---|---|---|
| Pair request | POST /api/v1/pairing/request | /api/v1/device/pairing/request |
| Pair status | GET /api/v1/pairing/{id}/status | /api/v1/device/pairing/{id}/status |
| Pair claim | POST /api/v1/pairing/{id}/claim | /api/v1/device/pairing/{id}/claim |
| Heartbeat | POST /api/v1/devices/heartbeat | /api/v1/device/heartbeat |
| Catalogue | GET /api/v1/content/catalog | /api/v1/device/content/catalog |
| Private pack | GET /api/v1/content/packs/{set_id}/{version} | /api/v1/device/content/packs/{set_id}/{version} |
| Attempt/ack | PUT /api/v1/attempts/{uuid} | /api/v1/device/attempts/{uuid} |
| Latest update | GET /api/v1/device-updates/latest | /api/v1/device/updates/latest |
| Artifact | GET /api/v1/device-updates/{version}/artifact | /api/v1/device/updates/{version}/artifact |

Bearer device credentials are required except for pairing request/status/claim; status/claim require X-Pairing-Claim. Human sessions cannot substitute for device credentials. Revocation invalidates subsequent bearer requests. Heartbeat diagnostics are a fixed enum and counts cannot be negative. Online state derives from active pairing state plus authenticated device activity in the last 900 seconds.

Catalogue contains only active versions assigned to that device or all devices. No storage keys or credentials appear. Downloads return exact bytes with hash headers; the existing device verifies hash, length and schema. Repeated attempt UUID uploads store exactly one row; altered payloads or another device cannot take over an existing UUID. Successful upload responses acknowledge durable storage. Existing compatibility returns 201 on initial and duplicate uploads, with duplicate code `already_uploaded`.

Release envelopes must pass the existing update JSON schema, trusted Ed25519 signature and artifact hash/size checks. Trusted public keys are configured by the operator and independently provisioned on devices. Cloud never supplies new trust roots or executes remote commands.

## Future hosted connection

After hosted FastAPI is verified, inject ASSESS_API_URL=https://<future-backend-host> into device configuration. Do not configure it earlier. No Pi repository change is part of this task. Devices receive pairing credentials only, never database or Supabase server credentials.
