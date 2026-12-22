"""Задание 5: заказ из XML -> JSON, Protobuf, Avro; эволюция схемы Avro; размеры."""
import io
import json
import subprocess
import sys
from decimal import Decimal
from xml.etree import ElementTree as ET

import fastavro

import order_pb2

part = sys.argv[1] if len(sys.argv) > 1 else "all"
PY = sys.executable

# ---------- 1. XML -> JSON ----------
root = ET.parse("order.xml").getroot()


def paid(text: str) -> bool:
    if text not in ("true", "false"):          # xs:boolean допускает ещё 1 и 0
        raise ValueError(f"Paid: {text!r} не является логическим значением")
    return text == "true"


order = {
    "orderId": root.findtext("OrderId"),
    "customer": root.findtext("Customer"),
    "items": [{"productId": it.findtext("ProductId"),
               "quantity": int(it.findtext("Quantity")),
               "price": Decimal(it.findtext("Price"))} for it in root.iterfind("Items/Item")],
    "total": Decimal(root.findtext("Total")),
    "paid": paid(root.findtext("Paid")),
}
# json не умеет Decimal: выводим число как есть (1500.50), а не через float (1500.5)
json_text = json.dumps(order, ensure_ascii=False, indent=2, default=lambda d: f"@@{d}@@")
json_text = json_text.replace('"@@', "").replace('@@"', "")
open("order.json", "w", encoding="utf-8").write(json_text + "\n")
if part in ("all", "json"):
    print("=== XML -> JSON (order.json) ===")
    print(json_text)
    print("json.loads(...)['paid'] ->", repr(json.loads(json_text)["paid"]))

# ---------- 2. Protobuf ----------
cents = lambda d: int(d * 100)
msg = order_pb2.Order(order_id=order["orderId"], customer=order["customer"],
                      items=[order_pb2.Item(product_id=i["productId"], quantity=i["quantity"],
                                            price_cents=cents(i["price"])) for i in order["items"]],
                      total_cents=cents(order["total"]), paid=order["paid"])
data = msg.SerializeToString()
open("order.bin", "wb").write(data)
if part in ("all", "proto"):
    print("=== Protobuf: order.bin,", len(data), "байт ===")
    print(data.hex(" "))
    for args in (["--decode=ris.z05.Order", "order.proto"], ["--decode_raw"]):
        print(f"--- protoc {' '.join(args)} < order.bin ---")
        r = subprocess.run([PY, "-m", "grpc_tools.protoc", "-I.", *args], input=data, capture_output=True)
        print(r.stdout.decode(), end="")
    from google.protobuf import text_format
    print("--- text_format.MessageToString(as_utf8=True): customer ---")
    print(text_format.MessageToString(order_pb2.Order.FromString(data), as_utf8=True).splitlines()[1])

# ---------- 3. Avro ----------
v1 = fastavro.parse_schema(json.load(open("order_v1.avsc")))
v2_json = json.load(open("order_v1.avsc"))
v2_json["fields"].append({"name": "discount", "type": "double", "default": 0.0})
json.dump(v2_json, open("order_v2.avsc", "w"), ensure_ascii=False, indent=2)
v2 = fastavro.parse_schema(v2_json)

record = dict(order, comment=None)
buf = io.BytesIO()
fastavro.schemaless_writer(buf, v1, record)
avro_bytes = buf.getvalue()
if part in ("all", "avro"):
    print("=== Avro: тело без схемы,", len(avro_bytes), "байт ===")
    print(avro_bytes.hex(" "))
    back = fastavro.schemaless_reader(io.BytesIO(avro_bytes), v1, v1)
    print("прочитано == исходное:", back == record)
    print("--- Avro JSON encoding записи с comment (union null|string) ---")
    out = io.StringIO()
    fastavro.json_writer(out, v1, [dict(record, comment="позвонить до доставки")])
    print(json.dumps(json.loads(out.getvalue()), ensure_ascii=False))
    print("--- эволюция: старые данные читаем схемой v2 (discount default 0.0) ---")
    old_as_v2 = fastavro.schemaless_reader(io.BytesIO(avro_bytes), v1, v2)
    print("discount =", old_as_v2["discount"], "| остальные поля совпадают:",
          {k: v for k, v in old_as_v2.items() if k != "discount"} == record)
    b2 = io.BytesIO()
    fastavro.schemaless_writer(b2, v2, dict(record, discount=5.0))
    new_as_v1 = fastavro.schemaless_reader(io.BytesIO(b2.getvalue()), v2, v1)
    print("новые данные (discount=5.0, +8 байт:", len(b2.getvalue()), ") старой схемой: discount в записи?",
          "discount" in new_as_v1)

# ---------- 4. Размеры ----------
if part in ("all", "size"):
    xml_text = open("order.xml", encoding="utf-8").read()
    compact_xml = "".join(l.strip() for l in xml_text.splitlines())
    compact_json = json.dumps(json.loads(json_text), ensure_ascii=False, separators=(",", ":"))
    print("=== Размер заказа, байт ===")
    for name, n in [("XML (как в задании)", len(xml_text.encode())), ("XML без отступов", len(compact_xml.encode())),
                    ("JSON с отступами", len(json_text.encode()) + 1), ("JSON компактный", len(compact_json.encode())),
                    ("Protobuf", len(data)), ("Avro (без схемы)", len(avro_bytes))]:
        print(f"{name:22} {n:4}")
