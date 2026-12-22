"""Задание 2. Продюсер RabbitMQ (pika): кладёт 5 сообщений в очередь test_queue."""
import pika

connection = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
channel = connection.channel()
channel.queue_declare(queue="test_queue")
for i in range(1, 6):
    channel.basic_publish(exchange="", routing_key="test_queue", body=f"Hello RabbitMQ! #{i}")
    print(f"отправлено: Hello RabbitMQ! #{i}")
connection.close()
