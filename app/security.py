"""Local-first API protection and conservative HTTP security headers.

ATLAS_API_TOKEN enables single-operator Bearer authentication. Deployment with
ATLAS_REQUIRE_TOKEN=1 fails closed when a token is missing or too short.
This is not multi-tenant authentication or RBAC.
"""
import hmac
import json
import logging
import os
import time
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Histogram

logger = logging.getLogger("atlas.http")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.propagate = False
REQUESTS = Counter("atlas_http_requests_total", "Atlas HTTP responses", ["method", "route", "status"])
DURATION = Histogram("atlas_http_request_seconds", "Atlas HTTP duration", ["method", "route"])


def auth_config() -> str:
    token = os.environ.get("ATLAS_API_TOKEN", "")
    if os.environ.get("ATLAS_REQUIRE_TOKEN", "0") == "1" and len(token) < 24:
        raise RuntimeError("ATLAS_REQUIRE_TOKEN=1 requires ATLAS_API_TOKEN of at least 24 characters")
    if token.startswith("replace_with_") or token.startswith("your_optional_"):
        raise RuntimeError("ATLAS_API_TOKEN is a placeholder, not a secret")
    if token and len(token) < 24:
        raise RuntimeError("ATLAS_API_TOKEN must be at least 24 characters")
    return token


def secure_response(response, request_id: str):
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cache-Control"] = "no-store"
    # v0.5's original inline canvas implementation requires inline JS/CSS.
    # A nonce-based CSP is a future hardening task; never claim strict CSP here.
    return response


async def security_middleware(request: Request, call_next):
    start = time.perf_counter()
    request_id = uuid.uuid4().hex
    token = auth_config()
    path = request.url.path
    response = None
    try:
        origin = request.headers.get("origin")
        # Cross-origin writes are rejected even in local no-token mode.
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin:
            expected = f"{request.url.scheme}://{request.headers.get('host', '')}"
            permitted = {expected} | set(filter(None, os.environ.get("ATLAS_ALLOWED_ORIGINS", "").split(",")))
            if origin not in permitted:
                response = JSONResponse({"detail": "Cross-origin changes are disabled"}, status_code=403)
        if response is None and path.startswith("/api/") and path not in {"/api/health", "/api/ready"} and token:
            auth = request.headers.get("authorization", "")
            supplied = auth[7:] if auth.startswith("Bearer ") else ""
            if not hmac.compare_digest(supplied, token):
                response = JSONResponse({"detail": "API token required"}, status_code=401,
                                        headers={"WWW-Authenticate": "Bearer"})
        if response is None:
            response = await call_next(request)
    except Exception:
        logger.exception("atlas_request_failed", extra={"atlas_request_id": request_id})
        raise
    finally:
        duration = time.perf_counter() - start
        route = request.scope.get("route")
        template = getattr(route, "path", "other")
        status = str(response.status_code) if response else "500"
        if path != "/api/metrics":
            REQUESTS.labels(request.method, template, status).inc()
            DURATION.labels(request.method, template).observe(duration)
        logger.info(json.dumps({"event": "http_request", "request_id": request_id,
                                "method": request.method, "route": template,
                                "status": int(status), "duration_ms": round(duration * 1000, 1)}))
    return secure_response(response, request_id)
