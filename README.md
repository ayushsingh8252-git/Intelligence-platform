# Growth Intelligence

A multi-agent platform that investigates a business website across **SEO, AEO, GEO, Local SEO, competitors,
conversion and AI automation**. Agencies use it to turn evidence into white-label reports, phased roadmaps and priced
proposals.

Eleven agents (orchestrator, crawler and browser, technical SEO, on-page and content, AEO, GEO, local, competitor,
conversion, automation, strategist) run as a dependency graph. They exchange messages and challenge each other's
findings. You can watch all of this live in the **Agent collaboration studio**, alongside a real Chromium session that is
streamed and recorded.

**No invented data.** Every finding carries its evidence type: *verified check*, *provider measurement* or *AI
interpretation*, with quotes checked against the crawled page. If a source isn't configured or fails, it shows as
**unavailable** or **pending credentials** rather than as an estimate. This applies to rankings, traffic, reviews and
AI-visibility numbers.

---

## Quick start (local)

Requirements: Docker, Python 3.12, Node 20+.

```bash
# 1. Infrastructure: Postgres 16 on :5442 and Redis 7 on :6392, bound to 127.0.0.1
docker compose up -d

# 2. Configuration
cp .env.example .env          # add GROQ_API_KEY and/or GEMINI_API_KEY at minimum

# 3. Backend
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python -m playwright install chromium
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000 --loop asyncio   # API
python -m app.workers.runner                                        # worker (second terminal)

# 4. Frontend (third terminal)
cd frontend
npm install
npm run dev
```

| What | URL |
|---|---|
| Web app | http://localhost:3000 |
| API docs (OpenAPI) | http://localhost:8000/api/docs |
| Health | http://localhost:8000/api/health |

The **first account you register becomes the platform admin**. Each registration creates its own agency workspace,
seeded with an editable service catalogue.

## What's inside

| Area | Where |
|---|---|
| Investigations, live studio, findings, crawl data, screenshots and recording, competitors, roadmap | `/investigations` |
| AI visibility projects: prompts asked of Gemini with Search grounding, mentions and citations | `/visibility` |
| Cross-client findings, competitors, local and maps, monitoring with schedules and run compare | sidebar |
| Clients, tasks (kanban), reports (white-label PDF), proposals (builder, PDF, share links with online accept) | sidebar |
| Workspace branding, team and roles, integrations, usage | `/settings` |
| Platform admin: workspaces, users, AI usage, system health, logs | `/admin` |
| Client portal (client viewers) | `/portal` |
| Public share page (passcode, expiry, revocable) | `/share/<token>` |

More detail:

- [docs/architecture.md](docs/architecture.md): components, agent graph, event model, streaming
- [docs/integrations.md](docs/integrations.md): every data source, what it unlocks and what happens without it
- [docs/security.md](docs/security.md): tenancy, RBAC, SSRF, CSRF, secrets, share links
- [docs/deployment.md](docs/deployment.md): production setup
- [docs/known-limitations.md](docs/known-limitations.md): what is not built or only partly built

## Tests

### Backend (111 tests, about 30 seconds)

```bash
cd backend
python -m pytest -q
```

- **SSRF**: schemes, ports, private, loopback, metadata and IPv6 hosts, DNS answers pointing to private addresses,
  redirects to private targets, IP pinning, redirect caps, size caps.
- **Auth and CSRF**: login and logout-everywhere.
- **Isolation and RBAC**: tenant isolation across workspaces, client-viewer scoping, member restrictions, invitations
  bound to an email address, task references checked against the caller's workspace.
- **Share links**: passcodes, expiry, revocation, accepting a proposal only once, only client-visible findings shared.
- **Workflows**: clients, services, findings (filters, notes, CSV export, latest-run scope), tasks, proposals (catalogue
  matching, totals, milestones that must add up to 100%, frozen once decided), branding and logo validation,
  schedules, AI visibility projects, an empty dashboard that shows zeros rather than invented numbers.
- **Live event stream**: replay from `Last-Event-ID`, gap filling when a live message skips ahead, and refusal of
  unauthenticated clients (needs the API on :8000; skipped otherwise), plus recovery when Redis drops a slow
  subscriber: missed events are refilled from Postgres, and the browser view skips stale frames.
- **Units**: HTML parsing, link and page matching, scoring, roadmap fallback, proposal totals, citation stripping, the
  LLM router's fallback, cooldown and structured-output repair (with a fake provider), JSON extraction.

API tests run in-process against the database in `.env`, use throwaway accounts, and remove them afterwards.

### Browser end-to-end (22 tests, about 10 minutes)

With the full stack running (Postgres, Redis, API, worker and web), from the repository root:

```bash
backend/.venv/Scripts/python -m pytest e2e -q     # Windows
backend/.venv/bin/python -m pytest e2e -q         # macOS / Linux
```

The suite drives Chromium through the real product:
1. The public pages: landing page, links, login errors, the 404 page and the mobile layout.
2. A fresh agency signs up and adds a client, a service and a task.
3. It brands the workspace, including a rejected fake logo, and invites a client viewer.
4. It runs a quick investigation of example.com and watches it live.
5. It opens a finding using only the keyboard, then downloads the report PDF.
6. It creates a proposal and shares it with a passcode. The client opens the link, accepts the proposal and lands in the portal.
7. It checks the theme toggle, mobile navigation and sign-out.

Every page is checked for console errors. The run uses its own throwaway accounts and deletes them at the end.
The investigation step calls the configured LLM providers.

## Repository layout

```
backend/   FastAPI app, agents, crawler, Playwright browser, LLM router, reports, worker, Alembic, tests
frontend/  Next.js (App Router) web app
docs/      Architecture, integrations, security, deployment, limitations
docker-compose.yml  Postgres + Redis for local development
```
