"""Задание 4. Dead Letter Queue: отклонённые (nack, requeue=False) сообщения уходят из main_queue в dlq."""
import pika

connection = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
ch = connection.channel()
ch.queue_delete(queue="main_queue")
ch.queue_delete(queue="dlq")
ch.queue_declare(queue="dlq")
ch.queue_declare(queue="main_queue", arguments={
    "x-dead-letter-exchange": "",          # обменник по умолчанию
    "x-dead-letter-routing-key": "dlq",     # куда перекладывать отклонённые
})
for body in ["Order 1 ok", "Bad message", "Order 2 ok", "Bad format {", "Order 3 ok"]:
    ch.basic_publish(exchange="", routing_key="main_queue", body=body)
print("в main_queue отправлено 5 сообщений, 2 из них «плохие»")


def callback(ch, method, properties, body):
    if b"Bad" in body:
        print(f"  NACK  {body.decode()!r}: обработка невозможна -> DLQ")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
    else:
        print(f"  ACK   {body.decode()!r}: обработано")
        ch.basic_ack(delivery_tag=method.delivery_tag)


ch.basic_consume(queue="main_queue", on_message_callback=callback)
connection.call_later(2, ch.stop_consuming)
ch.start_consuming()

print("\nсодержимое dlq:")
while True:
    method, props, body = ch.basic_get(queue="dlq", auto_ack=True)
    if method is None:
        break
    death = props.headers["x-death"][0]
    print(f"  {body.decode()!r}: reason={death['reason']}, queue={death['queue']}, count={death['count']}")
for q in ("main_queue", "dlq"):
    print(f"{q}: осталось сообщений {ch.queue_declare(queue=q, passive=True).method.message_count}")
connection.close()
