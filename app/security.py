"""Local-first API protection and conservative HTTP security headers.

ATLAS_API_TOKEN enables legacy single-operator Bearer authentication.
ATLAS_ACCESS_MODE=users enables owner-provisioned, cookie-authenticated case RBAC
and does not accept the legacy bearer token for investigation APIs.
"""
import hmac
import json
import logging
import os
import time
import uuid

from fastapi import Request
from fastapi import HTTPException
from .database import SessionLocal
from .models import AuditEvent
from .access_control import access_mode, access_identity, check_user_api, PROJECT_PATH
from fastapi.responses import JSONResponse, RedirectResponse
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


def api_body_limit() -> int:
    """Validate the operator-configured per-request API payload ceiling."""
    raw = os.getenv("ATLAS_MAX_API_BODY_BYTES", "16777216")
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError("ATLAS_MAX_API_BODY_BYTES must be an integer") from exc
    if not 65536 <= value <= 67108864:
        raise RuntimeError("ATLAS_MAX_API_BODY_BYTES must be between 65536 and 67108864")
    return value


def oversized_response() -> JSONResponse:
    return JSONResponse({"detail": "API request body exceeds configured size limit"}, status_code=413)


def secure_response(response, request_id: str):
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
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
        # v0.32.1.1: the Atlas application shell and private account/owner pages
        # must never be delivered to an unauthenticated visitor in user mode.
        # This is server-side authorization, not a CSS/JavaScript overlay.
        if (response is None and request.method in {'GET', 'HEAD'} and
                access_mode() == 'users' and
                (path in {'/', '/index.html', '/static/index.html'} or path == '/account' or path.startswith('/account/') or
                 path == '/admin' or path.startswith('/admin/') or
                 path in {'/docs', '/redoc', '/openapi.json'})):
            with SessionLocal() as portal_db:
                try:
                    access_identity(request, portal_db)
                except HTTPException:
                    response = RedirectResponse('/login', status_code=303)
        if (response is None and path.startswith('/api/') and
                path not in {'/api/health', '/api/ready', '/api/access/mode'} and
                not path.startswith('/api/admin/') and not path.startswith('/api/access/') and
                access_mode() == 'users'):
            # All investigation APIs use the individual session in users mode.
            # The legacy shared bearer token cannot bypass project grants.
            with SessionLocal() as access_db:
                try:
                    check_user_api(request, access_db)
                except HTTPException as exc:
                    # Auditable access denial: no requested project ID, query, or
                    # provider evidence is persisted in this security event.
                    actor_id = getattr(request.state, 'access_user_id', None)
                    if actor_id and exc.status_code in (403, 404) and PROJECT_PATH.match(path):
                        access_db.add(AuditEvent(operation='access_denied', project_id='system',
                            details=f'actor={actor_id} method={request.method}'))
                        access_db.commit()
                    response = JSONResponse({'detail': exc.detail}, status_code=exc.status_code)
        if (response is None and path.startswith('/api/') and
                path not in {'/api/health', '/api/ready'} and
                not path.startswith('/api/admin/') and not path.startswith('/api/access/') and
                access_mode() == 'legacy' and token):
            auth = request.headers.get("authorization", "")
            supplied = auth[7:] if auth.startswith("Bearer ") else ""
            if not hmac.compare_digest(supplied, token):
                response = JSONResponse({"detail": "API token required"}, status_code=401,
                                        headers={"WWW-Authenticate": "Bearer"})
        if response is None and path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            maximum = api_body_limit()
            declared = request.headers.get("content-length")
            if declared is not None:
                try:
                    length = int(declared)
                except ValueError:
                    response = JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)
                else:
                    if length < 0:
                        response = JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)
                    elif length > maximum:
                        response = oversized_response()
            if response is None:
                # Count streamed bodies too: Content-Length can be absent or misleading.
                # Reattach the bounded body for FastAPI / Starlette downstream parsers.
                chunks = []
                received = 0
                async for chunk in request.stream():
                    received += len(chunk)
                    if received > maximum:
                        response = oversized_response()
                        break
                    chunks.append(chunk)
                if response is None:
                    request._body = b"".join(chunks)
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
