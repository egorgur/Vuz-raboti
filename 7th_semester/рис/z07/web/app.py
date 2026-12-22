"""Веб-приложение (Django, один файл): принимает заказы и публикует их в Kafka.

Запуск: python app.py runserver 127.0.0.1:8007 --noreload
"""
import json
import os
import sys
import threading
import time
import uuid

import django
from confluent_kafka import Consumer, Producer
from django.conf import settings
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt

settings.configure(DEBUG=False, ROOT_URLCONF=__name__, ALLOWED_HOSTS=["127.0.0.1", "localhost"],
                   SECRET_KEY=os.environ.get("DJANGO_SECRET", "dev-only-not-a-secret"),
                   MIDDLEWARE=[], INSTALLED_APPS=[], LOGGING_CONFIG=None)
django.setup()

BROKER = os.environ.get("KAFKA", "127.0.0.1:9092")
# Guaranteed Delivery на стороне отправителя: подтверждение от всех реплик, идемпотентный продюсер
producer = Producer({"bootstrap.servers": BROKER, "acks": "all", "enable.idempotence": True,
                     "linger.ms": 2, "message.timeout.ms": 5000})


def log(level: str, msg: str, **extra):
    print(json.dumps({"ts": time.strftime("%H:%M:%S"), "level": level, "service": "web", "msg": msg, **extra},
                     ensure_ascii=False), flush=True)


def _poll_loop():
    while True:
        producer.poll(0.05)


threading.Thread(target=_poll_loop, daemon=True).start()


def publish(topic: str, key: str, value: dict, headers=None) -> threading.Event:
    done, result = threading.Event(), {}

    def cb(err, msg):
        result["err"] = err
        done.set()
    producer.produce(topic, key=key, value=json.dumps(value, ensure_ascii=False).encode(),
                     headers=headers, on_delivery=cb)
    done.result = result
    return done


# ---------- Request-Reply: ответы ждём в web.replies по correlation id ----------
REPLY_TOPIC = "web.replies"
pending: dict[str, dict] = {}


def _reply_loop():
    c = Consumer({"bootstrap.servers": BROKER, "group.id": f"web-replies-{uuid.uuid4()}",
                  "auto.offset.reset": "latest", "enable.auto.commit": False})
    c.subscribe([REPLY_TOPIC])
    while True:
        m = c.poll(0.5)
        if m is None or m.error():
            continue
        corr = dict(m.headers() or []).get("kafka_correlationId")
        slot = pending.get(corr.decode() if corr else "")
        if slot:
            slot["value"] = json.loads(m.value())
            slot["event"].set()


threading.Thread(target=_reply_loop, daemon=True).start()


@csrf_exempt
def create_order(request):
    if request.method != "POST":
        return JsonResponse({"detail": "только POST"}, status=405)
    try:
        body = json.loads(request.body or b"{}")
        amount = float(body["amount"])
    except (ValueError, KeyError):
        return JsonResponse({"detail": "нужно поле amount"}, status=400)
    order_id = body.get("orderId") or f"ORD-{uuid.uuid4().hex[:10]}"
    now = int(time.time() * 1000)
    order = {"orderId": order_id, "amount": amount, "createdMs": now}
    a = publish("legacy.orders", order_id, order)                                     # паттерн 1
    b = publish("order.events", order_id, {"eventId": str(uuid.uuid4()), "type": "OrderCreated",
                                           "orderId": order_id, "createdMs": now})    # паттерн 2
    if not (a.wait(6) and b.wait(6)) or a.result["err"] or b.result["err"]:
        log("error", "брокер не подтвердил запись", orderId=order_id)
        return JsonResponse({"detail": "брокер недоступен, повторите запрос"}, status=503)
    return JsonResponse({"orderId": order_id, "status": "accepted"}, status=202)


def check_customer(request, customer_id: str):
    corr = str(uuid.uuid4())
    slot = pending[corr] = {"event": threading.Event()}
    publish("legacy.requests", customer_id, {"customerId": customer_id},             # паттерн 3
            headers=[("kafka_correlationId", corr.encode()), ("kafka_replyTopic", REPLY_TOPIC.encode())])
    ok = slot["event"].wait(float(request.GET.get("timeout", 5)))
    pending.pop(corr, None)
    if not ok:
        return JsonResponse({"detail": "legacy-система не ответила вовремя"}, status=504)
    return JsonResponse(slot["value"])


def health(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [path("orders", create_order), path("customers/<str:customer_id>/check", check_customer),
               path("health", health)]

if __name__ == "__main__":
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
