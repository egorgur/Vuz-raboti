"""Замеры на 1000 заказов: конвертация JSON <-> XML и сериализация в четыре формата."""
import io
import json
import random
import statistics
import time
from decimal import Decimal

import fastavro
from google.protobuf import json_format

import order_pb2
from orderconv import (manual_json_to_xml, manual_xml_to_json, xtd_json_to_xml, xtd_xml_to_json)

N, RUNS = 1000, 7
random.seed(2026)
CITIES = ["Москва", "Красноярск", "Новосибирск", "Казань", "Томск"]
NAMES = ["Иван Иванов", "Мария Петрова", "Олег Сидоров", "Анна Кузнецова"]


def make_order(i: int) -> dict:
    items = [{"productId": f"P{random.randint(100, 999)}", "quantity": random.randint(1, 5),
              "price": Decimal(random.randint(1000, 500000)) / 100} for _ in range(random.randint(1, 5))]
    return {"orderId": f"ORD-2026-{i:04d}",
            "customer": {"name": random.choice(NAMES), "email": f"user{i}@example.com"},
            "items": items,
            "total": sum(it["quantity"] * it["price"] for it in items),
            "paid": random.random() < 0.7,
            "shipping": {"address": f"ул. Ленина, д. {random.randint(1, 200)}",
                         "city": random.choice(CITIES), "zip": f"{random.randint(0, 999999):06d}"}}


def to_float(o):
    """Копия заказа с float вместо Decimal: так его принимают json, protobuf и avro."""
    if isinstance(o, dict):
        return {k: to_float(v) for k, v in o.items()}
    if isinstance(o, list):
        return [to_float(v) for v in o]
    return float(o) if isinstance(o, Decimal) else o


def measure(fn, data) -> float:
    """Медиана RUNS прогонов, мс на всю выборку."""
    res = []
    for _ in range(RUNS):
        t = time.perf_counter()
        for d in data:
            fn(d)
        res.append((time.perf_counter() - t) * 1000)
    return statistics.median(res)


orders = [make_order(i) for i in range(N)]
plain = [to_float(o) for o in orders]
json_texts = [json.dumps(o, ensure_ascii=False) for o in plain]
xml_texts = [manual_json_to_xml(o) for o in orders]
loads_dec = lambda s: json.loads(s, parse_float=Decimal)

print(f"Выборка: {N} заказов, {sum(len(o['items']) for o in orders)} позиций, медиана из {RUNS} прогонов\n")
print("=== Конвертация JSON-текст <-> XML-текст, мс на 1000 заказов ===")
rows = [
    ("вручную (ElementTree)", lambda s: manual_json_to_xml(loads_dec(s)),
     lambda x: json.dumps(manual_xml_to_json(x), ensure_ascii=False, default=float)),
    ("xmltodict", lambda s: xtd_json_to_xml(loads_dec(s)),
     lambda x: json.dumps(xtd_xml_to_json(x), ensure_ascii=False, default=float)),
]
for name, j2x, x2j in rows:
    print(f"{name:24} JSON->XML {measure(j2x, json_texts):7.1f}   XML->JSON {measure(x2j, xml_texts):7.1f}")
assert all(manual_xml_to_json(x) == o for x, o in zip(xml_texts, orders))
assert all(xtd_xml_to_json(xtd_json_to_xml(o)) == o for o in orders[:100])

print("\n=== Сериализация и десериализация, 1000 заказов ===")
v1 = fastavro.parse_schema(json.load(open("order_v1.avsc")))
pb = [json_format.ParseDict(o, order_pb2.Order()) for o in plain]


def avro_w(o):
    b = io.BytesIO(); fastavro.schemaless_writer(b, v1, o); return b.getvalue()


fmt = {
    "JSON": (lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode(), json.loads, plain),
    "XML": (lambda o: manual_json_to_xml(o).encode(), lambda b: manual_xml_to_json(b.decode()), orders),
    "Protobuf": (lambda m: m.SerializeToString(), order_pb2.Order.FromString, pb),
    "Avro": (avro_w, lambda b: fastavro.schemaless_reader(io.BytesIO(b), v1, v1), plain),
}
print(f"{'формат':10} {'всего байт':>10} {'средн. байт':>11} {'сериал., мс':>12} {'десериал., мс':>14}")
for name, (ser, de, src) in fmt.items():
    blobs = [ser(o) for o in src]
    size = sum(map(len, blobs))
    print(f"{name:10} {size:10} {size / N:11.0f} {measure(ser, src):12.1f} {measure(de, blobs):14.1f}")


def avro_batch_w(data):
    b = io.BytesIO(); fastavro.writer(b, v1, data); return b.getvalue()


blob = avro_batch_w(plain)
tw = statistics.median([(lambda t: (avro_batch_w(plain), time.perf_counter() - t)[1])(time.perf_counter()) for _ in range(RUNS)]) * 1000
tr = statistics.median([(lambda t: (list(fastavro.reader(io.BytesIO(blob))), time.perf_counter() - t)[1])(time.perf_counter()) for _ in range(RUNS)]) * 1000
print(f"{'Avro файл':10} {len(blob):10} {len(blob) / N:11.0f} {tw:12.1f} {tr:14.1f}   (все 1000 записей одним контейнером)")
