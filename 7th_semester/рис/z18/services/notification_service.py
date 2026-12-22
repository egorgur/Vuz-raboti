"""Notification Service: подписка на все события заказа, отправка уведомлений клиенту
(в прототипе – запись в logs/notifications.log), идемпотентность по message_id, DLQ notification.dlq."""
import json
import os

from common import TOPICS, ProcessedStore, consumer, get_logger, producer, retry_then_dlq

log = get_logger("notify")
store = ProcessedStore("notification")
p = producer("notification")
OUT = os.path.join(os.path.dirname(__file__), "..", "logs", "notifications.log")
TEXT = {"order.created": "Заказ {o} принят", "order.paid": "Заказ {o} оплачен",
        "order.confirmed": "Ресторан готовит заказ {o}",
        "order.rejected": "Ресторан не может выполнить заказ {o}",
        "order.courier.assigned": "Курьер назначен на заказ {o}",
        "order.delivered": "Заказ {o} доставлен", "order.cancelled": "Заказ {o} отменён"}


def handle(msg):
    ev = json.loads(msg.value())
    if ev.get("version") != 1:
        raise ValueError(f"unsupported event version {ev.get('version')}")
    if store.seen(ev["messageId"]):
        log.info("duplicate skipped", extra={"order_id": ev["orderId"], "message_id": ev["messageId"]})
        return
    text = TEXT[ev["type"]].format(o=ev["orderId"])
    with open(OUT, "a", encoding="utf-8") as f:
        f.write(f"{ev['occurredAt']} {ev['type']:<24} {ev['orderId']} corr={ev['correlationId'][:8]} | {text}\n")
    store.mark(ev["messageId"])
    log.info(f"notified: {text}", extra={"order_id": ev["orderId"]})


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    c = consumer("notification-service", TOPICS)
    log.info("listening all order.* topics")
    while True:
        msg = c.poll(1.0)
        if msg is None or msg.error():
            continue
        retry_then_dlq(handle, msg, p, "notification.dlq", log)
        c.commit(msg)


if __name__ == "__main__":
    main()
