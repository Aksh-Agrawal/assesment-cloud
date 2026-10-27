# Vercel preparation

No deployment performed.

Root directory: web
Framework: Next.js
Node: 22 or 24; locally verified on 24.16.0.
Install: npm ci (package-lock.json committed).
Build: npm run build
Output: standard .next including Node server routes; no static export.
Local production command: npm start -- --hostname 127.0.0.1 --port 3000
Environment: NEXT_PUBLIC_API_URL (future HTTPS FastAPI origin), WEB_ORIGIN (exact HTTPS web origin).

The browser uses web/lib/api.ts at same-origin /api/admin. The server proxy uses NEXT_PUBLIC_API_URL as its single upstream. HttpOnly cookies remain first-party across hosting domains. Missing configuration returns a safe 503. Rebuild when changing a NEXT_PUBLIC variable.
Never configure DATABASE_URL, ADMIN_AUTH_SECRET, Supabase server keys or private signing keys on the web project. Preview origins need explicit matching backend policy. Verify TLS and Secure/HttpOnly cookies after hosting. Hosting upload limits may be below the application 25 MiB cap; test representative packs and use an authenticated operator client for larger packs if needed.
