"""Задание 1. Пример 4 из пособия: сервис заказов отправляет заказы в Kafka (топик orders).
Отличия от пособия: ключ order_id (заказ всегда в одной партиции), ожидание подтверждения."""
import json
from kafka import KafkaProducer

producer = KafkaProducer(bootstrap_servers="127.0.0.1:9092", acks="all",
                         key_serializer=lambda k: str(k).encode("utf-8"),
                         value_serializer=lambda d: json.dumps(d, ensure_ascii=False).encode("utf-8"))
orders = [{"order_id": 123, "product": "Ноутбук", "quantity": 1},
          {"order_id": 124, "product": "Мышь", "quantity": 2},
          {"order_id": 125, "product": "Монитор", "quantity": 1},
          {"order_id": 126, "product": "Клавиатура", "quantity": 1}]
for order in orders:
    md = producer.send("orders", key=order["order_id"], value=order).get(timeout=10)
    print(f"Заказ {order['order_id']} отправлен в Kafka! (partition={md.partition}, offset={md.offset})")
producer.close()
