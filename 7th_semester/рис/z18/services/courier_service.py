"""Courier Service: подписка на order.confirmed и order.cancelled, назначение курьера (order.courier.assigned),
имитация доставки (order.delivered). Идемпотентность по message_id, ручной commit."""
import itertools
import json
import os
import threading
import time

from common import (ProcessedStore, consumer, get_logger, make_event, producer, publish, retry_then_dlq)

log = get_logger("courier")
COURIERS = itertools.cycle(["cour_017", "cour_042", "cour_105"])
DELIVERY_SECONDS = float(os.getenv("DELIVERY_SECONDS", "2"))
store = ProcessedStore("courier")
CANCELLED = set()  # заказы, отменённые до назначения курьера
p = producer("courier")


def deliver_later(ev, courier):
    time.sleep(DELIVERY_SECONDS)
    if ev["orderId"] in CANCELLED:
        return
    publish(p, "order.delivered", make_event("order.delivered", ev["orderId"], {"courierId": courier},
                                             ev["correlationId"], "courier-service"))
    log.info("delivered", extra={"order_id": ev["orderId"]})


def handle(msg):
    ev = json.loads(msg.value())
    if ev["type"] == "order.cancelled":
        CANCELLED.add(ev["orderId"])
        return
    if ev["orderId"] in CANCELLED:
        log.info("order already cancelled, courier not assigned", extra={"order_id": ev["orderId"]})
        store.mark(ev["messageId"])
        return
    if store.seen(ev["messageId"]):
        log.info("duplicate message skipped", extra={"order_id": ev["orderId"]})
        return
    courier = next(COURIERS)
    publish(p, "order.courier.assigned", make_event(
        "order.courier.assigned", ev["orderId"], {"courierId": courier, "etaMinutes": 25},
        ev["correlationId"], "courier-service"))
    store.mark(ev["messageId"])
    log.info(f"courier {courier} assigned", extra={"order_id": ev["orderId"]})
    threading.Thread(target=deliver_later, args=(ev, courier), daemon=True).start()


def main():
    c = consumer("courier-service", ["order.confirmed", "order.cancelled"])
    log.info("listening order.confirmed")
    while True:
        msg = c.poll(1.0)
        if msg is None or msg.error():
            continue
        retry_then_dlq(handle, msg, p, "courier.dlq", log)
        c.commit(msg)


if __name__ == "__main__":
    main()
