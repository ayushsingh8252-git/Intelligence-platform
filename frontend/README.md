# Growth Intelligence: web app

Next.js (App Router), React 19, Tailwind 4, TanStack Query, React Flow, Recharts and Leaflet.

```bash
npm install
npm run dev        # http://localhost:3000, with /api/* proxied to API_INTERNAL_URL (default http://127.0.0.1:8000)
npm run build && npm run start
```

| Path | Purpose |
|---|---|
| `src/app/(auth)` | Login, register, password reset, invitation acceptance |
| `src/app/(app)` | Signed-in product: dashboard, investigations (live studio), findings, visibility, clients, reports, proposals, settings, admin, client portal |
| `src/app/share/[token]` | Public, passcode-aware share page for reports and proposals |
| `src/lib/stream.ts` | SSE hooks: investigation events (with history and resume) and live browser frames |
| `src/lib/studio.ts` | Derives the agent graph, feed and status purely from the event stream |
| `src/components/ui.tsx` | Design-system primitives |

Event streams connect directly to the API origin (`NEXT_PUBLIC_API_URL`, otherwise `<host>:8000`) with credentials,
because the dev-server proxy buffers SSE.
