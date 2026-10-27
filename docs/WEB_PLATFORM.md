# Web administration

Next.js App Router + TypeScript + Tailwind; all domain data comes from FastAPI. The shared route renderer supports `/login`, `/dashboard`, `/devices`, `/devices/[id]`, `/content`, `/content/subjects/[id]`, `/content/question-sets/[id]`, `/assignments`, `/results`, `/results/[attemptId]`, `/updates`, `/settings`.

Login uses an HttpOnly cookie, never browser localStorage. The Next.js route handler forwards only admin API requests to `NEXT_PUBLIC_API_URL`, checks mutation Origin, forwards session cookies and prevents path traversal. Configure WEB_ORIGIN identically in Next.js and FastAPI. Authorization is enforced in FastAPI on every protected operation. A failed data request shows an error instead of sample data. Empty states reflect real empty tables.

Content: create subjects/chapters; select a JSON pack; check schema; upload draft; preview; validate saved draft; publish; assign all/selected devices; archive. Create a new version by uploading the same set_id with an incremented version. A published set cannot change subject/chapter. Published content has no edit action. Pack bytes are validated on the server regardless of browser checks.

Dashboard: total/online/offline devices, active published packs, attempts accepted over seven days, pending device-reported attempts, diagnostic attention count. Failed attempts cannot be separated from pending in the current device contract and are explicitly described as combined. Unreported heartbeat fields remain unknown.

Results show the latest 500 records; FastAPI supports offset/limit up to 500 per request. Detail exposes correctness, confidence, sure-but-wrong, guessed-right, timing and response rows. Profile identifiers are device-local IDs; the contract deliberately excludes names/PINs. Scores and correctness reflect device-uploaded results, not independent server regrading.

Updates accept a JSON envelope `{manifest, signature, artifact_base64}`. Sign externally using the device updater tooling. Configure trusted public keys first. The total 25 MiB JSON envelope cap means the base64 artifact must be smaller than 18.75 MiB. No private signing key is accepted. Account creation and pairing approval require administrator role.

Official implementation references: [Route handlers](https://nextjs.org/docs/app/getting-started/route-handlers), [authentication](https://nextjs.org/docs/app/guides/authentication). NEXT_PUBLIC_API_URL is server-only. NEXT_PUBLIC_API_URL is an optional public reference, never a database URL.
