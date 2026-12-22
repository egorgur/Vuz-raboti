"""Самостоятельно 3. Сравнение производительности из Python: N сообщений по SIZE байт.
Kafka: kafka-python и confluent-kafka (acks=1 и acks=all). RabbitMQ: pika без подтверждений и с publisher confirms.
Плюс скорость чтения тех же сообщений."""
import sys
import time
import uuid

import pika
from confluent_kafka import Consumer, Producer
from kafka import KafkaProducer

N = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
SIZE = 100
PAYLOAD = b"x" * SIZE


def report(name, n, dt):
    rate = f"{n / dt:,.0f}".replace(",", " ")
    print(f"{name:<44} {n:>7} сообщ. {dt:6.2f} с {rate:>9} сообщ./с {n * SIZE / dt / 2**20:6.2f} МБ/с")


def kafka_python(topic):
    p = KafkaProducer(bootstrap_servers="127.0.0.1:9092", acks=1, linger_ms=5, batch_size=64 * 1024)
    t = time.perf_counter()
    for _ in range(N):
        p.send(topic, PAYLOAD)
    p.flush()
    report("Kafka, kafka-python, acks=1", N, time.perf_counter() - t)
    p.close()


def confluent(topic, acks):
    p = Producer({"bootstrap.servers": "127.0.0.1:9092", "acks": acks, "linger.ms": 5})
    t = time.perf_counter()
    for _ in range(N):
        while True:
            try:
                p.produce(topic, PAYLOAD)
                break
            except BufferError:
                p.poll(0.01)
        p.poll(0)
    p.flush()
    report(f"Kafka, confluent-kafka, acks={acks}", N, time.perf_counter() - t)


def confluent_consume(topic):
    c = Consumer({"bootstrap.servers": "127.0.0.1:9092", "group.id": f"bench-{uuid.uuid4()}",
                  "auto.offset.reset": "earliest", "enable.auto.commit": False})
    c.subscribe([topic])
    got, t = 0, None
    while got < N:
        msgs = c.consume(10000, timeout=5)
        if not msgs:
            break
        t = t or time.perf_counter()
        got += len(msgs)
    report("Kafka, чтение confluent-kafka", got, time.perf_counter() - t)
    c.close()


def rabbit(confirms):
    conn = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
    ch = conn.channel()
    q = "bench.confirm" if confirms else "bench.noconfirm"
    ch.queue_delete(q)
    ch.queue_declare(q)
    if confirms:
        ch.confirm_delivery()          # каждый basic_publish ждёт подтверждения брокера
    n = N if not confirms else N // 10
    t = time.perf_counter()
    for _ in range(n):
        ch.basic_publish("", q, PAYLOAD)
    if not confirms:                   # дождаться, пока брокер примет всё
        while ch.queue_declare(q, passive=True).method.message_count < n:
            time.sleep(0.05)
    report(f"RabbitMQ, pika, {'publisher confirms' if confirms else 'без подтверждений'}", n,
           time.perf_counter() - t)
    conn.close()
    return q, n


def rabbit_consume(q, n):
    conn = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
    ch = conn.channel()
    ch.basic_qos(prefetch_count=1000)
    got = 0
    t = time.perf_counter()
    for m, _, _ in ch.consume(q, auto_ack=False, inactivity_timeout=5):
        if m is None:
            break
        got += 1
        if got % 500 == 0 or got == n:
            ch.basic_ack(m.delivery_tag, multiple=True)
        if got == n:
            break
    ch.cancel()
    report("RabbitMQ, чтение pika (ack пачками по 500)", got, time.perf_counter() - t)
    ch.queue_delete(q)
    conn.close()


if __name__ == "__main__":
    print(f"N = {N}, размер сообщения {SIZE} байт, брокеры на 127.0.0.1, 1 узел")
    kafka_python("bench.kp")
    confluent("bench.ck1", "1")
    confluent("bench.ckall", "all")
    confluent_consume("bench.ck1")
    q, n = rabbit(False)
    rabbit_consume(q, n)
    rabbit(True)
