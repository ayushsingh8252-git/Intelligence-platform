# Known limitations

This list is kept honest on purpose. If something is not here, it was built and exercised.

## Data sources

- **No ranking, traffic, keyword-volume or backlink data.**
  - SerpAPI and DataForSEO keys can be stored and tested, but no agent calls them yet.
  - Search Console, GA4 and Business Profile need an owner OAuth flow that is not built.
  - The product never shows these numbers. It says they are unavailable.
- **PageSpeed without a key** is often rate-limited, in which case Core Web Vitals are reported as unavailable.
- **Google reviews and ratings** need a Places API key. Without one, Local SEO relies on on-site signals only.
- **AI visibility** uses Gemini with Google Search grounding as its answer engine. Other assistants (ChatGPT,
  Perplexity and similar) are not queried.

## AI

- On free Groq and Gemini tiers, many calls are rate-limited. In a verification run against seowebplanet.com, 8 calls
  succeeded and about 35 were rate-limited, yet the investigation still completed. The router falls back between
  models, but some AI-interpretation checks can be skipped. Affected areas are marked *partial*, and every call is
  logged.
- AI interpretations are labelled as such. Quotes are verified against crawled text, but judgement-based findings can
  still be wrong. The validation pass dismisses contradicted claims, but it is not infallible.
- A standard crawl fetches 25 pages. Larger sites are covered partially. Sitemap URLs are used to verify that pages
  exist, but they are not analysed.

## Product

- Email delivery requires SMTP. Without it, invitation links are shown to the owner, and reset links go to the API log.
- There is no billing or payments. Plan limits are set by a platform admin.
- Session recordings start on a blank page for a couple of seconds, while the first navigation loads.
- The share page and client portal are in English only.
- The frontend has no automated tests. It was checked with type-checking, lint, route compilation and screenshot QA in
  light and dark mode.
