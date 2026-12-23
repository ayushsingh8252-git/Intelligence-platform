# Security

## Authentication and sessions

- Passwords are hashed with argon2. The minimum is 10 characters, with letters and numbers.
- Sessions are JWTs in an `httpOnly`, `SameSite=Lax` cookie (`gi_session`), and `Secure` in production.
- Each user has a `token_version`. Changing the password, **Sign out everywhere**, or an admin deactivating the account
  revokes all existing sessions.
- Login returns the same error for an unknown email and for a wrong password. Login, registration, password reset and
  share access are rate-limited per IP in Redis.
- **CSRF:** any cookie-authenticated request that isn't GET, HEAD or OPTIONS must send
  `X-Requested-With: growth-intelligence`. Cross-site forms can't set that header. Public share endpoints don't use
  cookies.

## Tenancy and roles

- Every request names a workspace (`X-Workspace-Id`, or `?ws=` for GET-only consumers like `<img>` and
  `EventSource`). Membership is checked on every request. A non-member gets the same 404 whether or not the workspace
  exists.
- All lookups by ID are additionally filtered by `workspace_id`, so IDs from another tenant return 404.
- Roles:
  - **Platform admin**: `/admin` across all workspaces.
  - **Owner**: branding, team, integrations, deletions.
  - **Member**: client work. Starting investigations can be turned off per member.
  - **Client viewer**: read-only portal, limited to their client, reports shared with the client, and proposals that
    are not drafts.

## SSRF (crawler, browser, integrations)

Implemented in `backend/app/crawler/safe_http.py`:

- Only http and https, on ports 80, 443, 8080 and 8443. URLs containing credentials are rejected.
- Blocked hostnames: `localhost`, `*.local`, `*.internal`, metadata hosts, single-label hosts, numeric and hex hosts.
- DNS is resolved by us. If **any** resolved address is private, loopback, link-local, CGNAT, reserved, multicast,
  IPv4-mapped private, or ULA, the URL is rejected.
- The connection goes to the **validated IP** (pinned), with the original Host header and SNI. This defeats DNS
  rebinding.
- Redirects are never followed automatically. Each hop is re-validated, with a cap on the number of hops.
- Response size is capped, and connect and read timeouts apply.
- Playwright routes every request through the same validation, blocks non-HTTP schemes, and runs in a fresh, isolated
  context for each investigation.

## Secrets

- `.env` is git-ignored. Workspace integration keys are encrypted at rest and only ever returned masked.
- In production, startup fails unless `SECRET_KEY` is a random value of at least 32 characters and `COOKIE_SECURE=true`.

## Share links

- 32-byte random tokens. Only a SHA-256 hash is stored, so the link is shown once.
- Optional passcode (argon2-hashed), expiry, and revocation that takes effect immediately.
- Download and accept/decline permissions can be turned off per link. A decision can be made only once, and it is
  written to the audit log.
- Report shares show only findings marked *client-visible* that have not been dismissed. Internal IDs and finding
  citations are not exposed.

## Audit

Logins, investigations, reports, downloads, proposals, shares, role changes, integration changes and admin actions are
all written to `audit_logs`, which you can view under **Admin → Logs**.
