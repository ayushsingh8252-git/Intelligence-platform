# Integrations

Status for each workspace is shown at **Settings → Integrations**, where every source can be tested. Server keys
come from `.env`. Workspace owners can add their own keys for `key`-type sources; these are stored encrypted with
Fernet, using a key derived from `SECRET_KEY`.

| Source | Config | Used by | Without it |
|---|---|---|---|
| **Groq** | `GROQ_API_KEY` | All AI agents (fallback chain) | Router uses Gemini only |
| **Google Gemini** | `GEMINI_API_KEY` | AI agents; Google Search grounding for competitor discovery, GEO checks, AI-visibility prompts | No grounded search: competitor discovery and AI visibility show *unavailable* |
| **PageSpeed Insights** | `PAGESPEED_API_KEY` (optional) | Technical SEO: Core Web Vitals (lab and field) | Keyless calls at a very low shared quota; often rate-limited and then reported as unavailable |
| **Google Places (New)** | `GOOGLE_PLACES_API_KEY` | Local SEO: rating, review count, nearby competitors | Local analysis uses on-site signals only. Ratings and reviews are *unavailable*, never estimated |
| **OpenStreetMap Nominatim** | none | Geocoding for maps | n/a (public, rate-limited to 1 request/s) |
| **SMTP** | `SMTP_*` | Invitations, password reset | Invitation links are shown to the inviting owner. Reset links are written to the API log |
| **SerpApi** | `SERPAPI_API_KEY` (+ `SERPAPI_*` limits) | SERP intelligence, keyword discovery, SERP competitors, local pack, rank tracker. See [SerpApi](#serpapi) | SERP data, rankings and discovered keywords show *unavailable* with the reason. Nothing is estimated |
| **DataForSEO** | `DATAFORSEO_LOGIN/PASSWORD` | **Not yet used** | Keyword volumes and backlinks are never shown |
| **Search Console / GA4 / Business Profile** | `GOOGLE_CLIENT_ID/SECRET` | **OAuth connection flow not built yet** | Shown as *pending credentials* |

## SerpApi

Google results pages come from [SerpApi](https://serpapi.com) (`engine=google`) through
`backend/app/integrations/serpapi.py`. Only the server key in `.env` is used. A key saved per workspace under
Settings → Integrations is only connection-tested. The free plan has about 250 searches a month, shared by every
workspace on the server, so every call goes through these guards:

| Guard | Setting (default) | Behaviour |
|---|---|---|
| Defaults | `SERPAPI_DEFAULT_COUNTRY` (`in`), `SERPAPI_DEFAULT_LANGUAGE` (`en`), `SERPAPI_DEFAULT_LOCATION` (none) | Sent as `gl`, `hl` and `location` unless a caller overrides them |
| Cache | `SERPAPI_CACHE_TTL_S` (86400) | Redis, keyed by a SHA-256 of the normalized request (query lowercased, whitespace collapsed). Hits are free and use no budget. Results always carry their original `fetched_at` |
| De-duplication | none | Identical concurrent requests share one HTTP call |
| Per-audit cap | `SERPAPI_AUDIT_CAP_QUICK/STANDARD/DEEP` (3/8/14) | Live searches per audit by depth. Redis counter `gi:serp:inv:{id}` |
| Daily budget | `SERPAPI_DAILY_BUDGET` (40) | Live searches per UTC day across all workspaces. Redis counter `gi:serp:day:{yyyymmdd}`. Scheduled rank checks use at most half of it |
| Monthly reserve | `SERPAPI_MONTHLY_RESERVE` (20) | Live searches stop when `account.json` reports this many searches left, or fewer. The account check is free and cached for 5 minutes |
| Retries | `SERPAPI_RETRIES` (2), `SERPAPI_TIMEOUT_S` (25) | Exponential backoff with jitter on 429, 5xx, timeouts and connection errors. A rejected key (401/403) is not retried |

Budgets are checked before the HTTP call. A slot is only kept when SerpApi returns results: failed calls give theirs
back. If Redis is down, live searches are paused rather than run without budget tracking.
`"Google hasn't returned any results"` is treated as an empty result, not an error.

Every call writes a `usage_records` row (`kind=api`, `provider=serpapi`, status `ok`, `cached`, `error` or
`budget`). When the caller passes a workspace, the normalized result is stored in `serp_snapshots`. Stored snapshots
keep the top 20 organic results. The API key never reaches stored JSON, usage rows, error messages or logs: raw
`search_metadata` and `search_parameters` are dropped, and a filter on the `httpx` logger redacts `api_key=` from
request lines.

**Usage** is available at `GET /api/serp/usage`. It returns the account plan and searches left, today's global usage
against the daily budget, this workspace's live calls, cache hits and errors this month, and the per-audit caps.

**Rank tracker** (`/api/rank-tracker/keywords`, workspace-scoped). Each check is one search with `num=100`. SerpApi
charges one search per request, whatever `num` is. The position is the first organic result on the tracked domain,
including subdomains. If a `target_url` is set, only that exact page counts. A keyword that isn't in the top 100 is
stored as such (`position: null`), never estimated. If a check gets the same cached results as the previous one, it is
not counted as a new data point. The worker scheduler enqueues due keywords (`rank_check` jobs, a few per tick).
Keywords are never checked more often than `interval_days`. Scheduled failures are stored on the check with their
error text and retried 6 hours later.

To run the live test, which uses 3 real searches, run `RUN_SERPAPI_LIVE=1 ./.venv/Scripts/python -m pytest -q tests/test_serpapi_live.py -s`.

## Rate limits and free tiers

On free tiers, Groq and Gemini return frequent 429s during a standard investigation. The router rotates through the
chain and cools models down, so investigations still complete. Some AI-interpretation steps may be skipped, and the
investigation's **Data availability** panel and the agent warnings say exactly which. Every call, including failed
ones, is visible under **Settings → Usage** and **Admin → AI usage**.

## Adding a provider

1. Add an entry to `INTEGRATIONS` in `backend/app/api/routes/admin.py`, with a connection test in `test_integration`.
2. Add a client in `backend/app/integrations/`. Return an explicit availability status, never default values.
3. Call it from the relevant agent and record `data_availability[<source>]` so the UI can show what was and wasn't
   measured.
