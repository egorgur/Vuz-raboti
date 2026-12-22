"""Задание 2. Продюсер Kafka (kafka-python): отправляет 5 сообщений в test_topic."""
from kafka import KafkaProducer

producer = KafkaProducer(bootstrap_servers="127.0.0.1:9092")
for i in range(1, 6):
    md = producer.send("test_topic", f"Hello Kafka! #{i}".encode("utf-8")).get(timeout=10)
    print(f"отправлено: Hello Kafka! #{i} -> partition={md.partition} offset={md.offset}")
producer.flush()
producer.close()
