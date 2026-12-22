"""Самостоятельно 2. Система уведомлений на RabbitMQ: topic-обменник notifications,
ключ маршрутизации <канал>.<событие>, например email.order_created или sms.order_delivered."""
import json
import pika

EVENTS = [
    ("email.order_created", {"to": "ivan@example.com", "text": "Заказ 501 оформлен"}),
    ("sms.order_shipped", {"to": "+70000000000", "text": "Заказ 501 передан курьеру"}),
    ("push.order_shipped", {"to": "device-7f3a", "text": "Курьер в пути"}),
    ("email.password_reset", {"to": "ivan@example.com", "text": "Ссылка для сброса пароля"}),
    ("sms.order_delivered", {"to": "+70000000000", "text": "Заказ 501 доставлен"}),
    ("fax.order_created", {"to": "000", "text": "канала fax нет: сообщение уйдёт в alternate-exchange"}),
]

conn = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
ch = conn.channel()
ch.exchange_declare("notifications.unrouted", exchange_type="fanout", durable=True)
ch.exchange_declare("notifications", exchange_type="topic", durable=True,
                    arguments={"alternate-exchange": "notifications.unrouted"})
ch.confirm_delivery()
for key, payload in EVENTS:
    ch.basic_publish("notifications", key, json.dumps(payload, ensure_ascii=False).encode(),
                     pika.BasicProperties(content_type="application/json", delivery_mode=2))
    print(f"опубликовано {key:<22} {payload['text']}")
conn.close()
