"""Задание 1, вариант RabbitMQ: сервис доставки с ручным подтверждением (basic_ack после обработки)."""
import json
import pika

conn = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
ch = conn.channel()
ch.queue_declare("orders", durable=True)
ch.basic_qos(prefetch_count=1)


def handle(ch, method, props, body):
    order = json.loads(body.decode("utf-8"))
    print(f"Получен заказ: {order['order_id']}, Товар: {order['product']} -> передан в доставку")
    ch.basic_ack(method.delivery_tag)


ch.basic_consume("orders", handle)
conn.call_later(3, ch.stop_consuming)
ch.start_consuming()
conn.close()
