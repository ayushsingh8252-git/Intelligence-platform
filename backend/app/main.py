from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import admin, assistant, auth, clients, findings, intel, investigations, sales, serp, serp_audit, workspaces
from app.core.config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title=f"{settings.product_name} API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-Workspace-Id", "X-Requested-With", "X-Share-Passcode", "Last-Event-ID"],
)

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def security(request: Request, call_next):
    # CSRF: cookie-authenticated state changes must carry a custom header, which cross-site forms cannot set
    # and cross-origin scripts cannot send without passing the CORS allow-list.
    if request.method in UNSAFE and request.url.path.startswith("/api/") and not request.url.path.startswith("/api/public/"):
        if request.cookies.get(settings.cookie_name) and request.headers.get("x-requested-with") != "growth-intelligence":
            return JSONResponse({"detail": "Missing CSRF header"}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
    if not request.url.path.startswith("/api/docs"):
        resp.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; img-src 'self' data:; media-src 'self'")
    if settings.cookie_secure:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return resp


for r in (auth.router, workspaces.router, clients.router, investigations.router, investigations.artifacts_router, findings.router,
          sales.router, sales.public, intel.router, admin.router, admin.admin, serp.router, serp_audit.router, assistant.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
async def health():
    return {"ok": True, "product": settings.product_name}
