"""Задание 6. RPC-клиент: временная эксклюзивная очередь для ответов, сопоставление по correlation_id."""
import sys
import time
import uuid
import pika


class LenRpcClient:
    def __init__(self):
        self.connection = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
        self.channel = self.connection.channel()
        result = self.channel.queue_declare(queue="", exclusive=True)
        self.callback_queue = result.method.queue
        self.channel.basic_consume(queue=self.callback_queue, on_message_callback=self.on_response,
                                   auto_ack=True)
        self.response = None
        self.corr_id = None

    def on_response(self, ch, method, props, body):
        if props.correlation_id == self.corr_id:   # чужие ответы игнорируются
            self.response = int(body)

    def call(self, text, timeout=5.0):
        self.response = None
        self.corr_id = str(uuid.uuid4())
        self.channel.basic_publish(exchange="", routing_key="rpc_queue",
                                   properties=pika.BasicProperties(reply_to=self.callback_queue,
                                                                   correlation_id=self.corr_id),
                                   body=text.encode("utf-8"))
        deadline = time.monotonic() + timeout
        while self.response is None:
            if time.monotonic() > deadline:
                raise TimeoutError("RPC timeout")
            self.connection.process_data_events(time_limit=0.1)
        return self.response


client = LenRpcClient()
print(f"[client] очередь ответов: {client.callback_queue}")
for word in sys.argv[1:] or ["Hello", "Брокеры сообщений", "RPC через RabbitMQ"]:
    t0 = time.perf_counter()
    n = client.call(word)
    print(f"[client] len({word!r}) -> {n}  за {(time.perf_counter() - t0) * 1000:.1f} мс")
client.connection.close()
