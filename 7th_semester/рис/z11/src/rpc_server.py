"""Задание 6. RPC-сервер на RabbitMQ: процедура len(text), ответ в очередь reply_to с тем же correlation_id."""
import pika

connection = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
channel = connection.channel()
channel.queue_declare(queue="rpc_queue")
channel.basic_qos(prefetch_count=1)


def on_request(ch, method, props, body):
    text = body.decode("utf-8")
    response = str(len(text))
    print(f"[server] len({text!r}) = {response}  corr_id={props.correlation_id[:8]}", flush=True)
    ch.basic_publish(exchange="", routing_key=props.reply_to,
                     properties=pika.BasicProperties(correlation_id=props.correlation_id),
                     body=response)
    ch.basic_ack(delivery_tag=method.delivery_tag)


channel.basic_consume(queue="rpc_queue", on_message_callback=on_request)
print("[server] ожидаю RPC-запросы в rpc_queue", flush=True)
channel.start_consuming()
