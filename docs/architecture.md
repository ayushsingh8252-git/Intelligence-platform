# Architecture

```
 Browser ──▶ Next.js (3000) ──/api/* rewrite──▶ FastAPI (8000) ──▶ Postgres (jobs, data, events)
    │                                               │   ▲
    └──── EventSource (SSE, direct to :8000) ───────┘   │ Redis pub/sub (live events, frames, rate limits)
                                                        │
                                   Worker process ──────┘  (agents, crawler, Playwright, PDFs, scheduler)
```

## Processes

| Process | Command | Responsibility |
|---|---|---|
| API | `uvicorn app.main:app` | Auth, REST, SSE streams, file serving. Never runs agents. |
| Worker | `python -m app.workers.runner` | Claims jobs from Postgres (`SELECT … FOR UPDATE SKIP LOCKED`), runs investigations, visibility runs and PDF rendering, recovers stale jobs, runs monitoring schedules, sends heartbeats. |
| Web | `next dev` / `next start` | UI. `/api/*` goes through a same-origin rewrite so the session cookie stays first-party. |

You can run more than one worker. Jobs carry a heartbeat, and a job whose worker dies is re-queued until `max_attempts`.

## Investigation pipeline

1. **Validation.** The URL is normalised and resolved. Private, loopback, link-local or metadata targets are rejected
   before any row is created (see [security.md](security.md)).
2. **Orchestrator.** Builds a plan from the requested depth and modules, then runs agents as a DAG:
   - `crawler` (HTTP crawl, sitemap, robots, `llms.txt`, plus a Playwright browser session) runs first.
   - Then, in parallel: `technical`, `content`, `aeo`, `geo`, `local`, `competitor`, `conversion`, `automation`.
   - `strategist` runs last, synthesising, scoring and building the roadmap.
3. **Shared state.** Agents read crawl data and the list of *known URLs* (crawl plus sitemap), and talk through typed
   messages (`agent.message_sent`). For example, Content asks for verification before claiming a page is missing.
   AI-claimed "missing page" findings are withdrawn when the URL actually exists.
4. **Validation pass.** The orchestrator re-checks findings: quotes against page text, duplicates merged, contradictions
   dismissed, severities downgraded where the evidence is weak.
5. **Synthesis.**
   - Scores are deterministic, computed from validated findings weighted by severity and confidence. They are not
     predictions of traffic or rankings.
   - The executive summary is written by an LLM from validated findings only and cites finding IDs. The UI shows the
     citations as links; PDFs and share pages strip them.
6. **Report.** A Jinja2 template is printed to PDF by Chromium, white-labelled with the workspace's logo, colour and
   footer.

## LLM router (`app/llm/router.py`)

- Three tiers (`fast`, `smart`, `grounded`), each an ordered fallback chain of `provider:model` (Groq, Gemini).
- On 429 or 5xx, the model enters a cooldown and the next model is tried, within a wait budget.
- Per-provider semaphores. Every call, including failures, is written to `usage_records` (tokens, latency, estimated
  cost).
- Structured output is validated with Pydantic. If no model is available, the agent records a warning, and the
  affected area is marked *partial* rather than being filled with guesses.

## Events and streaming

- Every agent, browser, crawler and report action is an `InvestigationEvent` with a per-investigation sequence number.
  Events are persisted in Postgres and published on Redis.
- `GET /api/investigations/{id}/events?after=` is the paginated history. `GET /api/investigations/{id}/stream` is SSE:
  it replays from `Last-Event-ID`, fills gaps from the database, then goes live. Completed runs replay identically.
- `GET /api/investigations/{id}/browser/stream` carries live Chromium screencast frames (JPEG, CDP
  `Page.startScreencast`, capped at about 6 fps). The last frame is cached so late joiners see the current page.
- Playwright `record_video` produces the full-session `.webm`. Screenshots are taken at each step (desktop and mobile).
- The frontend derives the agent graph, comms feed, status strip and browser panel purely from this event stream
  (`frontend/src/lib/studio.ts`). Nothing in the studio is simulated.

## Data model (main tables)

`users`, `workspaces`, `workspace_members` (role, client_id for viewers), `invitations`, `clients`, `investigations`,
`agent_runs`, `investigation_events`, `pages`, `findings` (+ notes), `artifacts` (screenshots, recordings),
`competitors`, `roadmap_items`, `tasks`, `services`, `reports`, `proposals` (+ items), `share_links`,
`visibility_projects` / `visibility_runs` / `visibility_results`, `monitoring_schedules`, `integration_configs`
(encrypted), `usage_records`, `jobs`, `worker_heartbeats`, `audit_logs`.

Every tenant-owned row carries `workspace_id`, and every query is scoped by it.
