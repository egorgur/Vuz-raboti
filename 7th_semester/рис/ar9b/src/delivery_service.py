"""Задание 1. Сервис доставки: читает orders в группе delivery-service и назначает курьера.
Смещение фиксируется после обработки (enable_auto_commit=False), поэтому при падении заказ не теряется."""
import json
import sys
from kafka import KafkaConsumer

name = sys.argv[1] if len(sys.argv) > 1 else "delivery-1"
couriers = ["Пётр", "Анна", "Олег"]
consumer = KafkaConsumer("orders", bootstrap_servers="127.0.0.1:9092", group_id="delivery-service",
                         auto_offset_reset="earliest", enable_auto_commit=False, consumer_timeout_ms=15000,
                         value_deserializer=lambda b: json.loads(b.decode("utf-8")))
for message in consumer:
    order = message.value
    courier = couriers[order["order_id"] % len(couriers)]
    print(f"[{name}] Получен заказ: {order['order_id']}, Товар: {order['product']} x{order['quantity']} "
          f"-> курьер {courier}  (p{message.partition}@{message.offset})")
    consumer.commit()
print(f"[{name}] новых заказов нет, назначено партиций: {sorted(p.partition for p in consumer.assignment())}")
consumer.close()
