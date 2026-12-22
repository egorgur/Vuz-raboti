"""Задание 2. Консьюмер Kafka: читает test_topic с начала, завершается после 5 с тишины."""
from kafka import KafkaConsumer

consumer = KafkaConsumer("test_topic", bootstrap_servers="127.0.0.1:9092",
                         group_id="z11-reader", auto_offset_reset="earliest",
                         consumer_timeout_ms=5000)
for msg in consumer:
    print(f"получено: {msg.value.decode('utf-8')}  (partition={msg.partition}, offset={msg.offset})")
consumer.close()
