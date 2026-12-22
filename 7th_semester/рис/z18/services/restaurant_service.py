"""Restaurant Service: подписка на order.paid, ручной ack (commit после обработки), retry с backoff,
DLQ (restaurant.dlq), идемпотентность по message_id. Публикует order.confirmed или order.rejected."""
import json
import os
import time

from common import (ProcessedStore, consumer, get_logger, headers_dict, make_event, producer, publish,
                    retry_then_dlq)

log = get_logger("restaurant")
CLOSED = set(os.getenv("CLOSED_RESTAURANTS", "rest_closed").split(","))
CONFIRM_DELAY = float(os.getenv("CONFIRM_DELAY_SECONDS", "1.0"))  # время, за которое ресторан принимает заказ
OUT_OF_STOCK = set(os.getenv("OUT_OF_STOCK_SKUS", "sku_sold_out").split(","))
store = ProcessedStore("restaurant")
p = producer("restaurant")


def handle(msg):
    ev = json.loads(msg.value())  # битый JSON -> исключение -> retry -> DLQ
    for f in ("messageId", "orderId", "correlationId", "data"):
        if f not in ev:
            raise ValueError(f"missing field {f}")
    if store.seen(ev["messageId"]):
        log.info("duplicate message skipped", extra={"order_id": ev["orderId"], "message_id": ev["messageId"]})
        return "duplicate"
    d = ev["data"]
    time.sleep(CONFIRM_DELAY)
    sold_out = [i["sku"] for i in d["items"] if i["sku"] in OUT_OF_STOCK]
    if d["restaurantId"] in CLOSED or sold_out:
        reason = "RESTAURANT_CLOSED" if d["restaurantId"] in CLOSED else f"OUT_OF_STOCK:{','.join(sold_out)}"
        out = make_event("order.rejected", ev["orderId"], {"restaurantId": d["restaurantId"], "reason": reason},
                         ev["correlationId"], "restaurant-service")
        publish(p, "order.rejected", out)
        log.info(f"rejected: {reason}", extra={"order_id": ev["orderId"], "correlation_id": ev["correlationId"]})
    else:
        minutes = 10 + 3 * sum(i["quantity"] for i in d["items"])
        out = make_event("order.confirmed", ev["orderId"], {"restaurantId": d["restaurantId"],
                                                            "estimatedReadyMinutes": minutes},
                         ev["correlationId"], "restaurant-service")
        publish(p, "order.confirmed", out)
        log.info(f"confirmed, ready in {minutes} min",
                 extra={"order_id": ev["orderId"], "correlation_id": ev["correlationId"]})
    store.mark(ev["messageId"])  # отметка после успешной публикации
    return "ok"


def main():
    c = consumer("restaurant-service", ["order.paid"])
    log.info("listening order.paid (manual commit)")
    while True:
        msg = c.poll(1.0)
        if msg is None or msg.error():
            continue
        retry_then_dlq(handle, msg, p, "restaurant.dlq", log)
        c.commit(msg)  # ручной ack: только после обработки или переноса в DLQ


if __name__ == "__main__":
    main()
