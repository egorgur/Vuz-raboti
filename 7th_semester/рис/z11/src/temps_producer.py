"""Задание 5. Генератор показаний датчиков для Kafka Streams: ключ String, значение Double (8 байт big-endian)."""
import struct
from kafka import KafkaProducer

readings = [("sensor-1", 24.5), ("sensor-2", 31.2), ("sensor-3", 29.9), ("sensor-1", 35.0),
            ("sensor-2", 30.0), ("sensor-3", 41.7), ("sensor-1", 18.3), ("sensor-2", 30.1)]
producer = KafkaProducer(bootstrap_servers="127.0.0.1:9092",
                         key_serializer=str.encode, value_serializer=lambda v: struct.pack(">d", v))
for sensor, t in readings:
    producer.send("temperatures", key=sensor, value=t)
    print(f"temperatures <- {sensor}: {t}")
producer.flush()
producer.close()
