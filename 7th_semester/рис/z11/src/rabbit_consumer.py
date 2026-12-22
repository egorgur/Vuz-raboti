"""Задание 2. Консьюмер RabbitMQ: читает test_queue, останавливается, когда очередь пуста 3 с."""
import pika

connection = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
channel = connection.channel()
channel.queue_declare(queue="test_queue")


def callback(ch, method, properties, body):
    print(f"получено: {body.decode('utf-8')}  (delivery_tag={method.delivery_tag})")


channel.basic_consume(queue="test_queue", on_message_callback=callback, auto_ack=True)
connection.call_later(3, channel.stop_consuming)
channel.start_consuming()
connection.close()
