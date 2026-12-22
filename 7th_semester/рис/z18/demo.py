"""Демонстрация прототипа: сценарии S1–S9 через API Gateway. Вывод каждого сценария – demo/sN.txt,
ответы HTTP сохраняются в demo/http_log.json для проверки по openapi.yaml (check_contracts.py)."""
import json
import os
import re
import subprocess
import sys
import time
import uuid

import httpx

sys.path.insert(0, "services")
from common import jwt_encode, KAFKA  # noqa: E402

GW, ORD, BANK = "http://127.0.0.1:8080/api/v1", "http://127.0.0.1:8081", "http://127.0.0.1:8090"
os.makedirs("demo", exist_ok=True)
HTTP_LOG, OUT = [], []


def tok(sub="cust_ivan", scope="orders:read orders:write", ttl=3600):
    return jwt_encode({"sub": sub, "scope": scope, "iat": int(time.time()), "exp": int(time.time()) + ttl})


TOKEN = tok()


def p(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    OUT.append(s)


def flush(name):
    open(f"demo/{name}.txt", "w", encoding="utf-8").write("\n".join(OUT) + "\n")
    OUT.clear()


def order_body(rest="rest_pizza_1", qty=2, token="tok_TESTCARD0001"):
    return {"restaurantId": rest, "items": [{"sku": "sku_margherita", "name": "Пицца Маргарита",
                                             "quantity": qty, "price": 550}],
            "deliveryAddress": "Красноярск, ул. Киренского, 26", "paymentToken": token}


def call(method, path, body=None, key=None, token=TOKEN, raw=None, op=None, headers=None):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    if key:
        h["Idempotency-Key"] = key
    h.update(headers or {})
    t0 = time.perf_counter()
    if raw is not None:
        h["Content-Type"] = "application/json"
        r = httpx.request(method, GW + path, content=raw, headers=h, timeout=30)
    else:
        r = httpx.request(method, GW + path, json=body, headers=h, timeout=30)
    ms = (time.perf_counter() - t0) * 1000
    try:
        js = r.json()
    except Exception:  # noqa: BLE001
        js = None
    if op:
        HTTP_LOG.append({"op": op, "status": r.status_code, "content_type": r.headers.get("content-type"),
                         "body": js})
    return r, js, ms


def short(js):
    if not isinstance(js, dict):
        return str(js)
    if "title" in js:
        return f"{js['title']}: {js.get('detail')}"
    keys = ("id", "status", "transactionId", "courierId", "cancelReason")
    return ", ".join(f"{k}={js[k]}" for k in keys if js.get(k) is not None)


def wait_status(oid, want, limit=20):
    for _ in range(limit * 5):
        js = httpx.get(f"{GW}/orders/{oid}", headers={"Authorization": f"Bearer {TOKEN}"}).json()
        if js["status"] in want:
            return js
        time.sleep(0.2)
    return js


def notes(oid):
    lines = [ln.rstrip() for ln in open("logs/notifications.log", encoding="utf-8") if oid in ln]
    return [re.sub(r"^\S+T(\S+)Z (\S+)\s+\S+ corr=(\S+) \| .*", r"\1  \2  corr=\3", ln) for ln in lines]


def bank_mode(m):
    httpx.post(f"{BANK}/admin/mode?m={m}")


def metric(name):
    txt = httpx.get(f"{ORD}/metrics").text
    return [ln for ln in txt.splitlines() if ln.startswith(name)]


# ---------------- S1: основной сценарий ----------------
p("S1. Основной сценарий: создание, оплата, Saga ресторан -> курьер -> доставка")
key1 = str(uuid.uuid4())
r, js, ms = call("POST", "/orders", order_body(), key1, op="createOrder")
oid1 = js["id"]
p(f"POST /orders -> {r.status_code} за {ms:.0f} мс; Location: {r.headers.get('location')}")
p(f"   {short(js)}, total={js['total']}")
p(f"   X-Correlation-ID: {r.headers['x-correlation-id']}")
js = wait_status(oid1, {"DELIVERED"})
r2, js2, _ = call("GET", f"/orders/{oid1}", op="getOrder")
p(f"GET /orders/{oid1} -> {r2.status_code}: {short(js2)}")
p("События заказа (журнал Notification Service):")
for ln in notes(oid1):
    p("   " + ln)
flush("s1")

# ---------------- S2: идемпотентность ----------------
p("S2. Идемпотентность POST /orders по Idempotency-Key")
r, js, ms = call("POST", "/orders", order_body(), key1, op="createOrder")
p(f"повтор с тем же ключом и телом -> {r.status_code}, Idempotent-Replayed: {r.headers.get('idempotent-replayed')}, "
  f"id={js['id']} (тот же: {js['id'] == oid1}), {ms:.0f} мс")
r, js, ms = call("POST", "/orders", order_body(qty=5), key1, op="createOrder")
p(f"тот же ключ, другое тело (quantity=5) -> {r.status_code}: {short(js)}")
with httpx.Client() as c:
    import sqlite3
    db = sqlite3.connect("data/orders.db")
    n = db.execute("SELECT COUNT(*) FROM orders WHERE id=?", (oid1,)).fetchone()[0]
    n_all = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
p(f"заказов с id {oid1} в БД: {n}; всего заказов в БД: {n_all}")
flush("s2")

# ---------------- S3: ошибки и коды ответов ----------------
p("S3. Ошибки в формате RFC 7807 (application/problem+json)")
cases = [
    ("без токена", dict(method="POST", path="/orders", body=order_body(), key=str(uuid.uuid4()), token=None, op="createOrder")),
    ("просроченный токен", dict(method="GET", path=f"/orders/{oid1}", token=tok(ttl=-10), op="getOrder")),
    ("подделанная подпись", dict(method="GET", path=f"/orders/{oid1}", token=TOKEN[:-4] + "AAAA")),
    ("scope только orders:read", dict(method="POST", path="/orders", body=order_body(), key=str(uuid.uuid4()),
                                      token=tok(scope="orders:read"), op="createOrder")),
    ("нет Idempotency-Key", dict(method="POST", path="/orders", body=order_body(), op="createOrder")),
    ("тело не JSON", dict(method="POST", path="/orders", raw="{order:", key=str(uuid.uuid4()), op="createOrder")),
    ("quantity=0, плохой токен карты", dict(method="POST", path="/orders",
                                            body=order_body(qty=0, token="4111111111111111"),
                                            key=str(uuid.uuid4()), op="createOrder")),
    ("несуществующий заказ", dict(method="GET", path="/orders/ord_000000000000", op="getOrder")),
    ("отмена доставленного", dict(method="POST", path=f"/orders/{oid1}/cancel", op="cancelOrder")),
]
for name, kw in cases:
    r, js, _ = call(**kw)
    p(f"{name:<32} -> {r.status_code} {r.headers.get('content-type', '')[:24]:<24} {short(js)[:70]}")
    if r.status_code == 422:
        for e in js["errors"]:
            p(f"{'':<36}{e['field']}: {e['message'][:60]}")
flush("s3")

# ---------------- S4: rate limiting ----------------
p("S4. Rate limiting в API Gateway (token bucket: 5 запросов/с, всплеск 10)")
codes, last429 = [], None
rl_token = tok(sub="cust_rate_test")
for i in range(15):
    r, js, _ = call("GET", f"/orders/{oid1}", token=rl_token, op="getOrder")
    codes.append(r.status_code)
    if r.status_code == 429:
        last429 = r
p("15 запросов подряд:", " ".join(map(str, codes)))
p(f"200: {codes.count(200)}, 429: {codes.count(429)}")
p(f"ответ 429: Retry-After={last429.headers.get('retry-after')}, "
  f"X-RateLimit-Limit={last429.headers.get('x-ratelimit-limit')}, {short(last429.json())}")
time.sleep(1.2)
r, _, _ = call("GET", f"/orders/{oid1}", token=rl_token)
p(f"через 1,2 с -> {r.status_code}")
flush("s4")

# ---------------- S5: отказ банка, Circuit Breaker, fallback ----------------
p("S5. Банк недоступен: Retry -> Circuit Breaker -> fallback PAYMENT_PENDING -> дооплата")
bank_mode("down")
pend = []
for i in range(4):
    r, js, ms = call("POST", "/orders", order_body(), str(uuid.uuid4()), op="createOrder")
    pend.append(js["id"])
    p(f"POST /orders #{i + 1} -> {r.status_code} {js['status']:<16} {ms:5.0f} мс   "
      f"{metric('bank_circuit_state ')[0]}")
p("вызовы банка:", "; ".join(ln.split("{")[1].replace('"', "").rstrip("}").replace("} ", " = ")
                             for ln in metric("bank_calls_total")))
bank_mode("ok")
p("банк восстановлен; ждём фоновую дооплату (reset_timeout 5 с)...")
t0 = time.time()
final = [wait_status(o, {"DELIVERED"}, 30)["status"] for o in pend]
p(f"через {time.time() - t0:.1f} с статусы: {', '.join(final)}; {metric('bank_circuit_state ')[0]}")
flush("s5")
for ln in open("logs/order_service.log", encoding="utf-8"):
    if any(k in ln for k in ("circuit bank", "fallback", "retry 1", "retry 2", "pending payment")):
        OUT.append(json.loads(ln)["ts"] + "  " + json.loads(ln)["msg"][:105])
flush("s5_log")

# ---------------- S6: медленный банк, тайм-аут ----------------
p("S6. Банк отвечает дольше тайм-аута (2 с)")
bank_mode("slow")
r, js, ms = call("POST", "/orders", order_body(), str(uuid.uuid4()), op="createOrder")
p(f"POST /orders -> {r.status_code} {js['status']} за {ms / 1000:.1f} с (3 попытки по 2 с + паузы, затем fallback)")
bank_mode("ok")
oid6 = js["id"]
p(f"после восстановления: {wait_status(oid6, {'DELIVERED'}, 30)['status']}")
flush("s6")

# ---------------- S7: компенсация Saga ----------------
p("S7. Saga: ресторан отклоняет оплаченный заказ -> компенсация (Refund) -> order.cancelled")
r, js, ms = call("POST", "/orders", order_body(rest="rest_closed"), str(uuid.uuid4()), op="createOrder")
oid7 = js["id"]
p(f"POST /orders (rest_closed) -> {r.status_code} {js['status']}, {js['transactionId']}")
js = wait_status(oid7, {"CANCELLED"})
p(f"итог: status={js['status']}, cancelReason={js['cancelReason']}")
time.sleep(1)
for ln in notes(oid7):
    p("   " + ln)
for ln in open("logs/bank_stub.log", encoding="utf-8"):
    if js["transactionId"] in ln:
        p("   банк: " + json.loads(ln)["msg"])
p("Отмена клиентом оплаченного заказа:")
r, js, _ = call("POST", "/orders", order_body(), str(uuid.uuid4()), op="createOrder")
oid8 = js["id"]
r, js, _ = call("POST", f"/orders/{oid8}/cancel", op="cancelOrder")
p(f"POST /orders/{oid8}/cancel -> {r.status_code}: {short(js)}")
r, js, _ = call("POST", f"/orders/{oid8}/cancel", op="cancelOrder")
p(f"повторная отмена -> {r.status_code}: {short(js)}")
time.sleep(3)
p("   курьер: " + "; ".join(json.loads(ln)["msg"] for ln in open("logs/courier_service.log", encoding="utf-8")
                            if oid8 in ln))
flush("s7")

# ---------------- S8: DLQ и дубликаты ----------------
p("S8. Ручной ack, retry, DLQ и идемпотентность потребителей")
from confluent_kafka import Consumer, Producer, TopicPartition  # noqa: E402
prod = Producer({"bootstrap.servers": KAFKA})
prod.produce("order.paid", key=b"ord_poison00000", value=b"not-a-json{",
             headers={"message_id": str(uuid.uuid4()), "correlation_id": "demo-poison"})
prod.flush()
p("в order.paid отправлено битое сообщение 'not-a-json{'")
# дубль: повторно отправить настоящее order.paid из S1 с теми же заголовками
c = Consumer({"bootstrap.servers": KAFKA, "group.id": f"demo-{uuid.uuid4()}", "auto.offset.reset": "earliest",
              "enable.auto.commit": False})
c.subscribe(["order.paid"])
dup = None
t_end = time.time() + 15
while time.time() < t_end and dup is None:
    m = c.poll(1.0)
    if m and not m.error() and oid1.encode() == m.key():
        dup = m
c.close()
prod.produce("order.paid", key=dup.key(), value=dup.value(), headers=dup.headers())
prod.flush()
p(f"в order.paid повторно отправлено событие заказа {oid1} (тот же messageId)")
time.sleep(4)
for ln in open("logs/restaurant_service.log", encoding="utf-8"):
    d = json.loads(ln) if ln.startswith("{") else None
    if d and ("attempt" in d["msg"] or "moved" in d["msg"] or "duplicate" in d["msg"]):
        p(f"   restaurant {d['ts']} {d['level']:<7} {d['msg'][:80]}")
c = Consumer({"bootstrap.servers": KAFKA, "group.id": f"demo-{uuid.uuid4()}", "auto.offset.reset": "earliest"})
c.subscribe(["restaurant.dlq"])
t_end = time.time() + 10
while time.time() < t_end:
    m = c.poll(1.0)
    if m and not m.error():
        h = {k: v.decode() for k, v in m.headers()}
        p(f"restaurant.dlq: value={m.value().decode()!r}")
        for k in ("dlq_reason", "dlq_source_topic", "dlq_source_offset", "dlq_attempts"):
            p(f"   {k} = {h[k]}")
        break
c.close()
cnt = sum(1 for ln in open("logs/notifications.log", encoding="utf-8") if oid1 in ln and "order.paid" in ln)
p(f"уведомлений «оплачен» по заказу {oid1}: {cnt} (дубль не отправлен повторно)")
flush("s8")

# ---------------- S9: наблюдаемость ----------------
p("S9. Наблюдаемость: /health, /metrics, сквозной correlation ID")
h = httpx.get(f"{ORD}/health").json()
p("GET /health ->", json.dumps(h, ensure_ascii=False))
txt = httpx.get(f"{ORD}/metrics").text
for ln in txt.splitlines():
    if re.match(r"(orders_created_total|orders_by_status|outbox_pending_events|outbox_published_total|bank_circuit_state |"
                r"idempotent_replays_total|http_requests_total\{method=\"POST\",path=\"/api/v1/orders\")", ln):
        p("   " + ln)
flush("s9")
cid = None
r, js, _ = call("POST", "/orders", order_body(), str(uuid.uuid4()), headers={"X-Correlation-ID": "demo-trace-0001"})
wait_status(js["id"], {"DELIVERED"})
time.sleep(0.5)
for f in ("gateway", "order_service", "restaurant_service", "courier_service", "notification_service"):
    for ln in open(f"logs/{f}.log", encoding="utf-8"):
        if "demo-trace-0001" in ln or (js["id"] in ln and f != "gateway"):
            d = json.loads(ln)
            p(f"{d['ts']} {d['svc']:<10} {d['msg'][:70]}")
OUT.sort()
flush("s9_trace")
json.dump(HTTP_LOG, open("demo/http_log.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("done")
