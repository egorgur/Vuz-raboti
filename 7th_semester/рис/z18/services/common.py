"""Общий код сервисов прототипа «Доставка еды»: конфигурация, логирование с correlation ID,
конверт событий, Kafka-клиенты, JWT (HS256), ошибки RFC 7807 и метрики Prometheus."""
import base64
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone

KAFKA = os.getenv("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
DATA_DIR = os.getenv("DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "data"))
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-secret-change-me")  # тестовый секрет прототипа
EVENT_VERSION = 1

TOPICS = ["order.created", "order.paid", "order.confirmed", "order.rejected",
          "order.courier.assigned", "order.delivered", "order.cancelled"]


# ---------- логирование ----------
class JsonFormatter(logging.Formatter):
    def format(self, r):
        d = {"ts": datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3], "svc": r.name,
             "level": r.levelname, "msg": r.getMessage()}
        for k in ("correlation_id", "order_id", "event", "message_id"):
            if hasattr(r, k):
                d[k] = getattr(r, k)
        return json.dumps(d, ensure_ascii=False)


def get_logger(name):
    log = logging.getLogger(name)
    if not log.handlers:
        h = logging.StreamHandler()
        h.setFormatter(JsonFormatter())
        log.addHandler(h)
        log.setLevel(logging.INFO)
        log.propagate = False
    return log


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ---------- события ----------
def make_event(event_type, order_id, data, correlation_id, producer):
    """Конверт события по контракту asyncapi.yaml (EventEnvelope)."""
    return {"messageId": str(uuid.uuid4()), "type": event_type, "version": EVENT_VERSION,
            "occurredAt": now_iso(), "producer": producer, "correlationId": correlation_id,
            "orderId": order_id, "data": data}


def producer(client_id):
    from confluent_kafka import Producer
    return Producer({"bootstrap.servers": KAFKA, "client.id": client_id, "acks": "all",
                     "enable.idempotence": True, "linger.ms": 5})


def publish(p, topic, event):
    """Синхронная публикация: ждём подтверждения брокера (acks=all)."""
    err = []
    p.produce(topic, key=event["orderId"].encode(), value=json.dumps(event, ensure_ascii=False).encode(),
              headers={"correlation_id": event["correlationId"], "message_id": event["messageId"],
                       "event_version": str(event["version"])},
              on_delivery=lambda e, m: err.append(e))
    p.flush(10)
    if not err or err[0] is not None:
        raise RuntimeError(f"publish to {topic} failed: {err}")


def consumer(group, topics):
    from confluent_kafka import Consumer
    c = Consumer({"bootstrap.servers": KAFKA, "group.id": group, "enable.auto.commit": False,
                  "auto.offset.reset": "earliest", "session.timeout.ms": 10000})
    c.subscribe(topics)
    return c


def headers_dict(msg):
    return {k: (v.decode() if isinstance(v, bytes) else v) for k, v in (msg.headers() or [])}


# ---------- идемпотентность потребителей ----------
class ProcessedStore:
    """Таблица обработанных message_id: повторная доставка (at-least-once) не обрабатывается дважды."""

    def __init__(self, name):
        os.makedirs(DATA_DIR, exist_ok=True)
        self.db = sqlite3.connect(os.path.join(DATA_DIR, f"{name}.db"), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS processed(message_id TEXT PRIMARY KEY, at TEXT)")
        self.lock = threading.Lock()

    def seen(self, mid):
        with self.lock:
            return self.db.execute("SELECT 1 FROM processed WHERE message_id=?", (mid,)).fetchone() is not None

    def mark(self, mid):
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO processed VALUES(?,?)", (mid, now_iso()))


def retry_then_dlq(handle, msg, p, dlq_topic, log, attempts=3, base=0.2):
    """Ручной ack: обработка с повторами (экспоненциальная задержка), после исчерпания – в DLQ."""
    last = None
    for n in range(attempts):
        try:
            return handle(msg)
        except Exception as e:  # noqa: BLE001
            last = e
            delay = base * 2 ** n
            log.warning(f"attempt {n + 1}/{attempts} failed: {e}; retry in {delay:.1f}s")
            time.sleep(delay)
    h = headers_dict(msg)
    h.update({"dlq_reason": str(last)[:200], "dlq_source_topic": msg.topic(),
              "dlq_source_offset": str(msg.offset()), "dlq_attempts": str(attempts)})
    p.produce(dlq_topic, key=msg.key(), value=msg.value(), headers=h)
    p.flush(10)
    log.error(f"moved to {dlq_topic} after {attempts} attempts: {last}")
    return None


# ---------- JWT HS256 ----------
def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def jwt_encode(claims, secret=JWT_SECRET):
    h = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    p = _b64(json.dumps(claims).encode())
    sig = _b64(hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest())
    return f"{h}.{p}.{sig}"


def jwt_decode(token, secret=JWT_SECRET):
    try:
        h, p, s = token.split(".")
    except ValueError:
        raise ValueError("malformed token")
    if json.loads(_unb64(h)).get("alg") != "HS256":
        raise ValueError("unsupported alg")
    good = _b64(hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(good, s):
        raise ValueError("bad signature")
    claims = json.loads(_unb64(p))
    if claims.get("exp", 0) < time.time():
        raise ValueError("token expired")
    return claims


# ---------- RFC 7807 ----------
def problem(status, title, detail, instance=None, correlation_id=None, type_=None, **extra):
    body = {"type": type_ or f"https://api.food.example/problems/{title.lower().replace(' ', '-')}",
            "title": title, "status": status, "detail": detail}
    if instance:
        body["instance"] = instance
    if correlation_id:
        body["correlationId"] = correlation_id
    body.update(extra)
    return body


# ---------- метрики Prometheus (текстовый формат 0.0.4) ----------
class Metrics:
    def __init__(self):
        self.counters, self.gauges, self.hist, self.lock = {}, {}, {}, threading.Lock()
        self.help = {}

    @staticmethod
    def _key(name, labels):
        return name, tuple(sorted((labels or {}).items()))

    def inc(self, name, labels=None, v=1, help_=""):
        with self.lock:
            k = self._key(name, labels)
            self.counters[k] = self.counters.get(k, 0) + v
            self.help.setdefault(name, (help_, "counter"))

    def set(self, name, v, labels=None, help_=""):
        with self.lock:
            self.gauges[self._key(name, labels)] = v
            self.help.setdefault(name, (help_, "gauge"))

    def observe(self, name, v, labels=None, help_=""):
        with self.lock:
            k = self._key(name, labels)
            s = self.hist.setdefault(k, {"sum": 0.0, "count": 0})
            s["sum"] += v
            s["count"] += 1
            self.help.setdefault(name, (help_, "summary"))

    def render(self):
        out = []
        with self.lock:
            def lbl(t):
                return "{" + ",".join(f'{a}="{b}"' for a, b in t) + "}" if t else ""
            for name, (h, typ) in sorted(self.help.items()):
                out += [f"# HELP {name} {h}", f"# TYPE {name} {typ}"]
                for (n, t), v in sorted(self.counters.items()):
                    if n == name:
                        out.append(f"{n}{lbl(t)} {v}")
                for (n, t), v in sorted(self.gauges.items()):
                    if n == name:
                        out.append(f"{n}{lbl(t)} {v}")
                for (n, t), s in sorted(self.hist.items()):
                    if n == name:
                        out.append(f"{n}_sum{lbl(t)} {s['sum']:.4f}")
                        out.append(f"{n}_count{lbl(t)} {s['count']}")
        return "\n".join(out) + "\n"
