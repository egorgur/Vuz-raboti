"""Самостоятельно 1. Сборщик логов: читает app.logs и выводит записи уровня WARNING и выше отдельно."""
import json
from collections import Counter
from kafka import KafkaConsumer

c = KafkaConsumer("app.logs", bootstrap_servers="127.0.0.1:9092", group_id="log-collector",
                  auto_offset_reset="earliest", consumer_timeout_ms=4000,
                  value_deserializer=lambda b: json.loads(b))
levels = Counter()
for m in c:
    r = m.value
    levels[r["level"]] += 1
    mark = "!!" if r["level"] in ("WARNING", "ERROR", "CRITICAL") else "  "
    print(f"{mark} {r['ts']} {r['level']:<7} {r['service']}: {r['message']}  [{r['module']}:{r['line']}]")
print("по уровням:", dict(levels))
