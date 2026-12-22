"""Задание 1, вариант RabbitMQ: тот же заказ в надёжную очередь orders (durable, persistent, publisher confirms)."""
import json
import pika

conn = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
ch = conn.channel()
ch.queue_declare("orders", durable=True)
ch.confirm_delivery()
for order in [{"order_id": 127, "product": "Наушники", "quantity": 1},
              {"order_id": 128, "product": "Веб-камера", "quantity": 1}]:
    ch.basic_publish("", "orders", json.dumps(order, ensure_ascii=False).encode("utf-8"),
                     pika.BasicProperties(delivery_mode=2, content_type="application/json"))
    print(f"Заказ {order['order_id']} отправлен в RabbitMQ (подтверждён брокером)")
conn.close()
