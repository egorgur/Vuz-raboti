"""Order Service: REST API заказов (идемпотентный POST), Transactional Outbox -> Kafka,
оплата через SOAP-банк с Circuit Breaker / Retry / тайм-аутом / fallback, оркестрация Saga
по событиям ресторана и курьера, /health и /metrics (Prometheus)."""
import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from typing import List

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

import soap
from common import (DATA_DIR, Metrics, consumer, get_logger, headers_dict, make_event, now_iso, problem,
                    producer, ProcessedStore)
from resilience import CircuitBreaker, CircuitOpen, retry

log = get_logger("order")
BANK_URL = os.getenv("BANK_URL", "http://127.0.0.1:8090/bank/v1/soap")
BANK_USER = os.getenv("BANK_USER", "food-platform")
BANK_PASSWORD = os.getenv("BANK_PASSWORD", "test-bank-pass")
BANK_TIMEOUT = float(os.getenv("BANK_TIMEOUT", "2.0"))
M = Metrics()
PROBLEM = "application/problem+json"

os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "orders.db")
DB_LOCK = threading.RLock()
db = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
db.row_factory = sqlite3.Row
db.executescript("""
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, customer_id TEXT, restaurant_id TEXT, items TEXT,
  delivery_address TEXT, payment_token TEXT, total REAL, status TEXT, transaction_id TEXT, courier_id TEXT,
  cancel_reason TEXT, correlation_id TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS idempotency(key TEXT, customer_id TEXT, request_hash TEXT, status_code INT,
  response TEXT, created_at TEXT, PRIMARY KEY(key, customer_id));
CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT, event TEXT,
  created_at TEXT, published_at TEXT);
""")
processed = ProcessedStore("order-consumer")


@contextmanager
def tx():
    with DB_LOCK:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise


def add_outbox(c, topic, order, data):
    """Событие пишется в outbox в той же транзакции, что и изменение заказа."""
    ev = make_event(topic, order["id"], data, order["correlation_id"], "order-service")
    c.execute("INSERT INTO outbox(topic, event, created_at) VALUES(?,?,?)",
              (topic, json.dumps(ev, ensure_ascii=False), now_iso()))


def get_order(oid):
    with DB_LOCK:
        r = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    return dict(r) if r else None


def order_json(o):
    return {"id": o["id"], "status": o["status"], "customerId": o["customer_id"],
            "restaurantId": o["restaurant_id"], "items": json.loads(o["items"]),
            "deliveryAddress": o["delivery_address"], "total": round(o["total"], 2), "currency": "RUB",
            "transactionId": o["transaction_id"], "courierId": o["courier_id"],
            "cancelReason": o["cancel_reason"], "createdAt": o["created_at"], "updatedAt": o["updated_at"]}


def set_status(c, oid, status, **fields):
    sets = ", ".join([f"{k}=?" for k in fields] + ["status=?", "updated_at=?"])
    c.execute(f"UPDATE orders SET {sets} WHERE id=?", (*fields.values(), status, now_iso(), oid))
    M.inc("orders_status_transitions_total", {"to": status}, help_="Order status transitions")


# ---------------- банк: Circuit Breaker + Retry + тайм-аут ----------------
breaker = CircuitBreaker("bank", failure_threshold=3, reset_timeout=5.0,
                         on_change=lambda a, b: (log.warning(f"circuit bank: {a} -> {b}"),
                                                 M.set("bank_circuit_state", CircuitBreaker.STATES[b],
                                                       help_="0=CLOSED 1=OPEN 2=HALF_OPEN")))
M.set("bank_circuit_state", 0, help_="0=CLOSED 1=OPEN 2=HALF_OPEN")


def _bank_call(body_xml, action):
    xml = soap.envelope(body_xml, BANK_USER, BANK_PASSWORD)
    t0 = time.perf_counter()
    try:
        r = httpx.post(BANK_URL, content=xml.encode(), timeout=BANK_TIMEOUT,
                       headers={"Content-Type": "text/xml; charset=utf-8",
                                "SOAPAction": f"http://bank.example/payments/v1/{action}"})
    except httpx.TimeoutException:
        M.inc("bank_calls_total", {"op": action, "result": "timeout"}, help_="SOAP calls to bank")
        raise
    finally:
        M.observe("bank_call_seconds", time.perf_counter() - t0, {"op": action}, help_="Bank call latency")
    try:
        res = soap.parse_response(r.content)
    except soap.SoapFault as f:
        M.inc("bank_calls_total", {"op": action, "result": "fault"}, help_="SOAP calls to bank")
        raise
    M.inc("bank_calls_total", {"op": action, "result": "ok"}, help_="SOAP calls to bank")
    return res


def transient(e):
    return isinstance(e, (httpx.TransportError, httpx.TimeoutException)) or \
        (isinstance(e, soap.SoapFault) and e.retryable)


def bank(body_xml, action, oid):
    """Retry внутри Circuit Breaker: серия повторов считается одной неудачей автомата."""
    return breaker.call(retry, lambda: _bank_call(body_xml, action), transient, attempts=3, base=0.2,
                        on_retry=lambda n, e, d: log.warning(f"bank {action} retry {n}: {type(e).__name__} {e}; "
                                                             f"sleep {d:.2f}s", extra={"order_id": oid}))


def try_charge(o):
    """Оплата заказа. Возвращает новый статус. Fallback при недоступности банка: PAYMENT_PENDING."""
    body = soap.charge_body(o["id"], o["total"], o["payment_token"], f"charge-{o['id']}", "food order")
    try:
        res = bank(body, "Charge", o["id"])
    except CircuitOpen as e:
        log.warning(f"fallback: {e}; order stays PAYMENT_PENDING", extra={"order_id": o["id"]})
        return "PAYMENT_PENDING"
    except (httpx.HTTPError, soap.SoapFault) as e:
        if isinstance(e, soap.SoapFault) and not e.retryable:
            with tx() as c:
                set_status(c, o["id"], "CANCELLED", cancel_reason=f"payment error {e.code}")
                add_outbox(c, "order.cancelled", o, {"reason": "PAYMENT_ERROR", "refunded": False})
            return "CANCELLED"
        log.warning(f"fallback: bank unavailable ({type(e).__name__}); PAYMENT_PENDING", extra={"order_id": o["id"]})
        return "PAYMENT_PENDING"
    with tx() as c:
        if res["status"] == "APPROVED":
            set_status(c, o["id"], "PAID", transaction_id=res["transactionId"])
            add_outbox(c, "order.paid", o, {"transactionId": res["transactionId"], "amount": round(o["total"], 2),
                                            "currency": "RUB", "restaurantId": o["restaurant_id"],
                                            "items": json.loads(o["items"])})
            return "PAID"
        set_status(c, o["id"], "CANCELLED", cancel_reason="payment declined")
        add_outbox(c, "order.cancelled", o, {"reason": "PAYMENT_DECLINED", "refunded": False})
        return "CANCELLED"


def refund(o, reason):
    """Компенсирующая операция Saga."""
    if not o["transaction_id"]:
        return False
    body = soap.refund_body(o["transaction_id"], o["total"], reason, f"refund-{o['id']}")
    bank(body, "Refund", o["id"])
    log.info(f"compensation: refund {o['transaction_id']}", extra={"order_id": o["id"]})
    return True


# ---------------- REST API ----------------
class Item(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, le=50)
    price: float = Field(gt=0, le=100000)


class OrderIn(BaseModel):
    restaurantId: str = Field(pattern=r"^rest_[a-z0-9_]{2,30}$")
    items: List[Item] = Field(min_length=1, max_length=30)
    deliveryAddress: str = Field(min_length=5, max_length=200)
    paymentToken: str = Field(pattern=r"^tok_[A-Za-z0-9]{8,32}$")


app = FastAPI(title="Order Service", version="1.0.0")


def corr(request):
    return request.headers.get("X-Correlation-ID") or str(uuid.uuid4())


@app.middleware("http")
async def metrics_mw(request: Request, call_next):
    t0 = time.perf_counter()
    resp = await call_next(request)
    route = request.scope.get("route")
    path = route.path if route else "unmatched"
    M.inc("http_requests_total", {"method": request.method, "path": path, "status": str(resp.status_code)},
          help_="HTTP requests")
    M.observe("http_request_seconds", time.perf_counter() - t0, {"path": path}, help_="HTTP latency")
    resp.headers["X-Correlation-ID"] = corr(request)
    return resp


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    errs = exc.errors()
    if any(e["type"] in ("json_invalid", "model_attributes_type") or e["loc"] == ("body",) for e in errs):
        return JSONResponse(problem(400, "Bad Request", "request body is not a valid JSON object",
                                    request.url.path, corr(request)), 400, media_type=PROBLEM)
    fields = [{"field": ".".join(str(x) for x in e["loc"][1:]), "message": e["msg"]} for e in errs]
    return JSONResponse(problem(422, "Validation Failed", "order data violates business rules",
                                request.url.path, corr(request), errors=fields), 422, media_type=PROBLEM)


@app.exception_handler(Exception)
async def internal_handler(request: Request, exc: Exception):
    log.exception("unhandled error")
    return JSONResponse(problem(500, "Internal Server Error", "unexpected error, see logs by correlationId",
                                request.url.path, corr(request)), 500, media_type=PROBLEM)


@app.post("/api/v1/orders")
def create_order(body: OrderIn, request: Request):
    cid = corr(request)
    key = request.headers.get("Idempotency-Key")
    customer = request.headers.get("X-User-Id", "anonymous")
    if not key or not (8 <= len(key) <= 64):
        return JSONResponse(problem(400, "Bad Request", "header Idempotency-Key (8-64 chars) is required",
                                    request.url.path, cid), 400, media_type=PROBLEM)
    rhash = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True).encode()).hexdigest()
    with tx() as c:
        row = c.execute("SELECT * FROM idempotency WHERE key=? AND customer_id=?", (key, customer)).fetchone()
        if row:
            if row["request_hash"] != rhash:
                return JSONResponse(problem(409, "Conflict", "Idempotency-Key was already used with another body",
                                            request.url.path, cid), 409, media_type=PROBLEM)
            if row["status_code"] is None:
                return JSONResponse(problem(409, "Conflict", "request with this Idempotency-Key is in progress",
                                            request.url.path, cid), 409, media_type=PROBLEM)
            M.inc("idempotent_replays_total", help_="POST /orders answered from idempotency store")
            log.info(f"idempotent replay key={key}", extra={"correlation_id": cid})
            return JSONResponse(json.loads(row["response"]), row["status_code"],
                                headers={"Idempotent-Replayed": "true"})
        oid = "ord_" + uuid.uuid4().hex[:12]
        total = sum(i.quantity * i.price for i in body.items)
        now = now_iso()
        c.execute("INSERT INTO idempotency(key, customer_id, request_hash, created_at) VALUES(?,?,?,?)",
                  (key, customer, rhash, now))
        c.execute("INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (oid, customer, body.restaurantId, json.dumps([i.model_dump() for i in body.items], ensure_ascii=False),
                   body.deliveryAddress, body.paymentToken, total, "CREATED", None, None, None, cid, now, now))
        o = dict(c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone())
        add_outbox(c, "order.created", o, {"customerId": customer, "restaurantId": body.restaurantId,
                                           "items": [i.model_dump() for i in body.items],
                                           "total": round(total, 2), "currency": "RUB",
                                           "deliveryAddress": body.deliveryAddress})
    M.inc("orders_created_total", help_="Orders created")
    log.info(f"order created total={total:.2f}", extra={"correlation_id": cid, "order_id": oid})
    status = try_charge(o)
    if status == "PAYMENT_PENDING":
        with tx() as c:
            set_status(c, oid, "PAYMENT_PENDING")
    o = get_order(oid)
    code = 202 if status == "PAYMENT_PENDING" else 201
    payload = order_json(o)
    with tx() as c:
        c.execute("UPDATE idempotency SET status_code=?, response=? WHERE key=? AND customer_id=?",
                  (code, json.dumps(payload, ensure_ascii=False), key, customer))
    return JSONResponse(payload, code, headers={"Location": f"/api/v1/orders/{oid}"})


@app.get("/api/v1/orders/{order_id}")
def read_order(order_id: str, request: Request):
    o = get_order(order_id)
    if not o:
        return JSONResponse(problem(404, "Not Found", f"order {order_id} not found", request.url.path,
                                    corr(request)), 404, media_type=PROBLEM)
    return order_json(o)


CANCELLABLE = {"CREATED", "PAYMENT_PENDING", "PAID", "CONFIRMED"}


@app.post("/api/v1/orders/{order_id}/cancel")
def cancel_order(order_id: str, request: Request):
    o = get_order(order_id)
    if not o:
        return JSONResponse(problem(404, "Not Found", f"order {order_id} not found", request.url.path,
                                    corr(request)), 404, media_type=PROBLEM)
    if o["status"] not in CANCELLABLE:
        return JSONResponse(problem(409, "Conflict", f"order in status {o['status']} cannot be cancelled",
                                    request.url.path, corr(request), currentStatus=o["status"]), 409,
                            media_type=PROBLEM)
    refunded = refund(o, "cancelled by customer") if o["status"] in ("PAID", "CONFIRMED") else False
    with tx() as c:
        set_status(c, order_id, "CANCELLED", cancel_reason="cancelled by customer")
        add_outbox(c, "order.cancelled", o, {"reason": "CUSTOMER_CANCELLED", "refunded": refunded})
    return order_json(get_order(order_id))


@app.get("/health")
def health():
    checks = {}
    try:
        with DB_LOCK:
            db.execute("SELECT 1")
        checks["database"] = "up"
    except Exception:  # noqa: BLE001
        checks["database"] = "down"
    checks["outboxRelay"] = "up" if relay_thread.is_alive() else "down"
    checks["eventConsumer"] = "up" if consumer_thread.is_alive() else "down"
    checks["bankCircuit"] = breaker.state
    ok = checks["database"] == "up" and checks["outboxRelay"] == "up"
    return JSONResponse({"status": "UP" if ok else "DOWN", "checks": checks}, 200 if ok else 503)


@app.get("/metrics", response_class=PlainTextResponse)
def metrics():
    with DB_LOCK:
        pending = db.execute("SELECT COUNT(*) FROM outbox WHERE published_at IS NULL").fetchone()[0]
        by_status = db.execute("SELECT status, COUNT(*) FROM orders GROUP BY status").fetchall()
    M.set("outbox_pending_events", pending, help_="Events in outbox not yet published")
    counts = dict(by_status)
    for s in ("CREATED", "PAYMENT_PENDING", "PAID", "CONFIRMED", "COURIER_ASSIGNED", "DELIVERED", "CANCELLED"):
        M.set("orders_by_status", counts.get(s, 0), {"status": s}, help_="Orders by current status")
    return M.render()


# ---------------- фоновые процессы ----------------
def outbox_relay():
    """Transactional Outbox: читает неопубликованные события и публикует в Kafka (at-least-once)."""
    p = producer("order-outbox")
    while True:
        with DB_LOCK:
            rows = db.execute("SELECT * FROM outbox WHERE published_at IS NULL ORDER BY id LIMIT 50").fetchall()
        for r in rows:
            ev = json.loads(r["event"])
            try:
                from common import publish
                publish(p, r["topic"], ev)
            except Exception as e:  # noqa: BLE001
                log.warning(f"outbox publish failed, will retry: {e}")
                break
            with DB_LOCK:
                db.execute("UPDATE outbox SET published_at=? WHERE id=?", (now_iso(), r["id"]))
            M.inc("outbox_published_total", {"topic": r["topic"]}, help_="Events published from outbox")
            log.info(f"published {r['topic']}", extra={"order_id": ev["orderId"], "message_id": ev["messageId"]})
        time.sleep(0.3)


def pending_payments():
    """Повтор оплаты для заказов PAYMENT_PENDING, когда банк снова доступен."""
    while True:
        time.sleep(3)
        if breaker.state == "OPEN" and time.monotonic() - breaker.opened_at < breaker.reset_timeout:
            continue
        with DB_LOCK:
            rows = db.execute("SELECT * FROM orders WHERE status='PAYMENT_PENDING'").fetchall()
        for r in rows:
            st = try_charge(dict(r))
            log.info(f"pending payment retry -> {st}", extra={"order_id": r["id"]})
            if st == "PAYMENT_PENDING":
                break


TRANSITIONS = {"order.confirmed": ({"PAID"}, "CONFIRMED"),
               "order.courier.assigned": ({"CONFIRMED"}, "COURIER_ASSIGNED"),
               "order.delivered": ({"COURIER_ASSIGNED"}, "DELIVERED")}


def handle_event(ev):
    o = get_order(ev["orderId"])
    if not o:
        return
    t = ev["type"]
    if t in TRANSITIONS:
        allowed, new = TRANSITIONS[t]
        if o["status"] not in allowed:
            log.info(f"ignore {t} in status {o['status']}", extra={"order_id": o["id"]})
            return
        with tx() as c:
            extra = {"courier_id": ev["data"]["courierId"]} if t == "order.courier.assigned" else {}
            set_status(c, o["id"], new, **extra)
    elif t == "order.rejected" and o["status"] in ("PAID", "CONFIRMED"):
        refunded = refund(o, f"restaurant rejected: {ev['data'].get('reason')}")
        with tx() as c:
            set_status(c, o["id"], "CANCELLED", cancel_reason=f"restaurant rejected: {ev['data'].get('reason')}")
            add_outbox(c, "order.cancelled", o, {"reason": "RESTAURANT_REJECTED", "refunded": refunded})


def event_consumer():
    c = consumer("order-service", ["order.confirmed", "order.rejected", "order.courier.assigned", "order.delivered"])
    while True:
        msg = c.poll(1.0)
        if msg is None or msg.error():
            continue
        h = headers_dict(msg)
        mid = h.get("message_id")
        if mid and processed.seen(mid):
            c.commit(msg)
            continue
        try:
            ev = json.loads(msg.value())
            handle_event(ev)
            processed.mark(ev["messageId"])
        except Exception as e:  # noqa: BLE001
            log.error(f"event handling failed: {e}")
            time.sleep(1)
            continue  # без commit: событие будет прочитано повторно
        c.commit(msg)


relay_thread = threading.Thread(target=outbox_relay, daemon=True, name="outbox")
consumer_thread = threading.Thread(target=event_consumer, daemon=True, name="consumer")
pending_thread = threading.Thread(target=pending_payments, daemon=True, name="pending")


@app.on_event("startup")
def start_background():
    for t in (relay_thread, consumer_thread, pending_thread):
        t.start()
