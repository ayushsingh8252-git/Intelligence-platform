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
| **SerpAPI** | `SERPAPI_API_KEY` | Key can be saved and tested. **Not yet used by agents** | Rankings are never shown |
| **DataForSEO** | `DATAFORSEO_LOGIN/PASSWORD` | **Not yet used** | Keyword volumes and backlinks are never shown |
| **Search Console / GA4 / Business Profile** | `GOOGLE_CLIENT_ID/SECRET` | **OAuth connection flow not built yet** | Shown as *pending credentials* |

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
