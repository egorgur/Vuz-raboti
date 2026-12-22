"""API Gateway: проверка JWT (HS256, exp, scope), rate limiting (token bucket на клиента),
correlation ID (X-Correlation-ID), журнал доступа, проксирование в Order Service."""
import os
import threading
import time
import uuid

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from common import Metrics, get_logger, jwt_decode, problem

log = get_logger("gateway")
UPSTREAM = os.getenv("ORDER_SERVICE_URL", "http://127.0.0.1:8081")
RATE, BURST = float(os.getenv("RATE_PER_SEC", "5")), int(os.getenv("RATE_BURST", "10"))
PROBLEM = "application/problem+json"
M = Metrics()
app = FastAPI(title="API Gateway")
client = httpx.AsyncClient(base_url=UPSTREAM, timeout=10.0)


class TokenBucket:
    def __init__(self):
        self.buckets, self.lock = {}, threading.Lock()

    def take(self, who):
        with self.lock:
            tokens, ts = self.buckets.get(who, (BURST, time.monotonic()))
            now = time.monotonic()
            tokens = min(BURST, tokens + (now - ts) * RATE)
            if tokens < 1:
                self.buckets[who] = (tokens, now)
                return False, 0, (1 - tokens) / RATE
            self.buckets[who] = (tokens - 1, now)
            return True, int(tokens - 1), 0


bucket = TokenBucket()


def deny(status, title, detail, path, cid, headers=None):
    M.inc("gateway_rejected_total", {"status": str(status)}, help_="Requests rejected by gateway")
    h = {"X-Correlation-ID": cid, **(headers or {})}
    return JSONResponse(problem(status, title, detail, path, cid), status, headers=h, media_type=PROBLEM)


@app.get("/health")
def health():
    return {"status": "UP"}


@app.get("/metrics")
def metrics():
    return Response(M.render(), media_type="text/plain")


@app.api_route("/api/v1/{path:path}", methods=["GET", "POST"])
async def proxy(path: str, request: Request):
    t0 = time.perf_counter()
    cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    ctx = {"correlation_id": cid}
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        log.info(f"{request.method} {request.url.path} -> 401 (no token)", extra=ctx)
        return deny(401, "Unauthorized", "Bearer token is required", request.url.path, cid,
                    {"WWW-Authenticate": 'Bearer realm="food-api"'})
    try:
        claims = jwt_decode(auth[7:])
    except ValueError as e:
        log.info(f"{request.method} {request.url.path} -> 401 ({e})", extra=ctx)
        return deny(401, "Unauthorized", f"invalid token: {e}", request.url.path, cid,
                    {"WWW-Authenticate": 'Bearer error="invalid_token"'})
    need = "orders:write" if request.method == "POST" else "orders:read"
    if need not in claims.get("scope", "").split():
        return deny(403, "Forbidden", f"scope {need} is required", request.url.path, cid)
    ok, remaining, wait = bucket.take(claims["sub"])
    if not ok:
        log.info(f"{request.method} {request.url.path} -> 429 sub={claims['sub']}", extra=ctx)
        return deny(429, "Too Many Requests", f"limit {RATE:g} req/s, burst {BURST}", request.url.path, cid,
                    {"Retry-After": str(max(1, round(wait))), "X-RateLimit-Limit": str(BURST),
                     "X-RateLimit-Remaining": "0"})
    fwd = {k: v for k, v in request.headers.items()
           if k.lower() in ("content-type", "idempotency-key", "accept")}
    fwd.update({"X-Correlation-ID": cid, "X-User-Id": claims["sub"]})
    try:
        r = await client.request(request.method, f"/api/v1/{path}", content=await request.body(),
                                 headers=fwd, params=request.query_params)
    except httpx.HTTPError as e:
        log.error(f"upstream error: {e}", extra=ctx)
        return deny(503, "Service Unavailable", "order service is unavailable", request.url.path, cid)
    ms = (time.perf_counter() - t0) * 1000
    M.inc("gateway_requests_total", {"method": request.method, "status": str(r.status_code)},
          help_="Requests proxied by gateway")
    log.info(f"{request.method} {request.url.path} -> {r.status_code} {ms:.0f}ms sub={claims['sub']}", extra=ctx)
    keep = {k: v for k, v in r.headers.items()
            if k.lower() in ("location", "idempotent-replayed", "content-type")}
    keep.update({"X-Correlation-ID": cid, "X-RateLimit-Limit": str(BURST), "X-RateLimit-Remaining": str(remaining)})
    return Response(r.content, r.status_code, headers=keep)
