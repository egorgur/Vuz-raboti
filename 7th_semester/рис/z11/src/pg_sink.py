"""Самостоятельно 4. Kafka -> PostgreSQL: консьюмер читает orders.pg и сохраняет заказы в таблицу orders.
Идемпотентно (ON CONFLICT DO NOTHING), смещение фиксируется только после COMMIT в БД."""
import json
import os
import sys

import psycopg
from confluent_kafka import Consumer

DSN = os.environ.get("PG_DSN", "dbname=ris host=/home/master/.cache/ris-pg port=5433")

with psycopg.connect(DSN) as db:
    db.execute("""CREATE TABLE IF NOT EXISTS orders(
                    order_id   integer PRIMARY KEY,
                    product    text NOT NULL,
                    quantity   integer NOT NULL CHECK (quantity > 0),
                    kafka_partition integer, kafka_offset bigint,
                    saved_at   timestamptz DEFAULT now())""")
    db.commit()
    c = Consumer({"bootstrap.servers": "127.0.0.1:9092", "group.id": "pg-sink",
                  "auto.offset.reset": "earliest", "enable.auto.commit": False})
    c.subscribe(["orders.pg"])
    idle, seen = 0, False
    while idle < (3 if seen else 15):      # до первого сообщения ждём вход в группу дольше
        m = c.poll(1.0)
        if m is None:
            idle += 1
            continue
        idle, seen = 0, True
        if m.error():
            print("ошибка:", m.error(), file=sys.stderr)
            continue
        o = json.loads(m.value())
        cur = db.execute("INSERT INTO orders(order_id, product, quantity, kafka_partition, kafka_offset) "
                         "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (order_id) DO NOTHING",
                         (o["order_id"], o["product"], o["quantity"], m.partition(), m.offset()))
        db.commit()
        c.commit(message=m, asynchronous=False)
        print(f"orders.pg p{m.partition()}@{m.offset()}: заказ {o['order_id']} "
              f"{'сохранён' if cur.rowcount else 'уже есть, пропущен (дубль)'}")
    c.close()
    print("\nSELECT order_id, product, quantity FROM orders ORDER BY order_id:")
    for row in db.execute("SELECT order_id, product, quantity FROM orders ORDER BY order_id"):
        print("  ", row)
