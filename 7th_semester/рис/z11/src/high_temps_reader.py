"""Задание 5. Чтение результата фильтра из high_temps."""
import struct
from kafka import KafkaConsumer

consumer = KafkaConsumer("high_temps", bootstrap_servers="127.0.0.1:9092", auto_offset_reset="earliest",
                         group_id="z11-high-reader", consumer_timeout_ms=4000)
n = 0
for m in consumer:
    n += 1
    print(f"high_temps -> {m.key.decode()}: {struct.unpack('>d', m.value)[0]}")
print(f"всего в high_temps: {n}")
