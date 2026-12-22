"""Самостоятельно 4. Заказы для Kafka -> PostgreSQL, заказ 1002 отправляется дважды (имитация повтора)."""
import json
from kafka import KafkaProducer

p = KafkaProducer(bootstrap_servers="127.0.0.1:9092", key_serializer=str.encode,
                  value_serializer=lambda d: json.dumps(d, ensure_ascii=False).encode())
orders = [{"order_id": 1001, "product": "Ноутбук", "quantity": 1},
          {"order_id": 1002, "product": "Мышь", "quantity": 2},
          {"order_id": 1003, "product": "Монитор", "quantity": 1},
          {"order_id": 1002, "product": "Мышь", "quantity": 2}]
for o in orders:
    p.send("orders.pg", key=str(o["order_id"]), value=o)
    print("orders.pg <-", o)
p.flush()
