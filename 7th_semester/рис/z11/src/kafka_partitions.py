"""Задание 3. Сообщения с ключами в топик multi_part (3 партиции): один ключ -> одна партиция."""
from collections import defaultdict
from kafka import KafkaProducer

producer = KafkaProducer(bootstrap_servers="127.0.0.1:9092")
placement = defaultdict(list)
for i in range(1, 13):
    key = f"key{(i - 1) % 4 + 1}"
    md = producer.send("multi_part", key=key.encode(), value=f"Message {i}".encode()).get(timeout=10)
    placement[key].append((i, md.partition, md.offset))
    print(f"{key}: Message {i:<2} -> partition {md.partition}, offset {md.offset}")
producer.close()
print("\nключ -> партиции:", {k: sorted({p for _, p, _ in v}) for k, v in placement.items()})
