# Deployment

## Components

| Component | Notes |
|---|---|
| Postgres 16 | The only system of record: data, the job queue and the event log. Back it up. |
| Redis 7 | Live event fan-out, frame cache and rate limits. Can be lost without losing data. |
| API | `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --loop asyncio --proxy-headers --forwarded-allow-ips <proxy IP>` behind a reverse proxy (see below) |
| Worker | `python -m app.workers.runner`. Needs Chromium (`python -m playwright install --with-deps chromium`). Scale horizontally. |
| Web | `npm run build && npm run start` (Next.js). Set `API_INTERNAL_URL` to the API's internal address. |
| Storage | `backend/data/` (screenshots, recordings, PDFs, logos). Use a persistent volume shared by API and workers. |

## Required production settings

```
ENVIRONMENT=production
SECRET_KEY=<random, 48+ chars>      # startup fails without it
COOKIE_SECURE=true                  # startup fails without it
WEB_BASE_URL=https://app.example.com
API_BASE_URL=https://app.example.com
CORS_ORIGINS=["https://app.example.com"]
DATABASE_URL=postgresql+asyncpg://…
REDIS_URL=redis://…
```

## Reverse proxy

Rate limits (sign-up, login, password reset, new investigations) count per client IP. Behind a proxy, uvicorn
only sees the proxy's address, so every visitor would share one counter. Have the proxy set `X-Forwarded-For`, and
start uvicorn with `--proxy-headers --forwarded-allow-ips <the proxy's IP>` so it uses the real client address.
Never trust forwarded headers from arbitrary sources (`*`) when the API is reachable directly.

Serve web and API from one origin:

- `/` → web
- `/api/` → API

For SSE (`/api/investigations/*/stream` and `/browser/stream`), disable proxy buffering (`proxy_buffering off;` in
nginx) and allow long read timeouts. When web and API share an origin, set `NEXT_PUBLIC_API_URL` to that origin, so the
browser opens event streams there instead of on `:8000`.

## Migrations

```
cd backend && alembic upgrade head
```

Run this before starting new API or worker versions.

## Operations

- **Admin → System health** shows database and Redis latency, live workers, queue depth, disk, and LLM chain state.
- Worker logs go to stdout. Failed jobs and LLM errors are listed under **Admin → Logs**.
- Recordings take about 30 MB per standard investigation. Prune `backend/data/recordings` according to your retention
  policy.
