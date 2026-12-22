"""Protobuf и Avro для заказа: сериализация, обратное чтение, JSON <-> Protobuf, эволюция схемы Avro."""
import io
import json
import sys

import fastavro
from google.protobuf import json_format, text_format

import order_pb2
from orderconv import manual_json_to_xml, load

part = sys.argv[1] if len(sys.argv) > 1 else "all"
src_text = open("order.json", encoding="utf-8").read()
src = json.loads(src_text)

if part in ("all", "proto"):
    print("=== Protobuf ===")
    msg = json_format.Parse(src_text, order_pb2.Order())          # JSON -> Protobuf
    data = msg.SerializeToString()                                # Protobuf -> байты
    open("order.pb", "wb").write(data)
    print("order.pb:", len(data), "байт")
    print("первые 32 байта:", data[:32].hex(" "))
    back = order_pb2.Order.FromString(open("order.pb", "rb").read())  # байты -> Protobuf
    print("десериализовано == исходное:", back == msg)
    print("--- текстовый формат (как protoc --decode) ---")
    print(text_format.MessageToString(back, as_utf8=True), end="")
    js = json_format.MessageToDict(back)                          # Protobuf -> JSON
    print("--- Protobuf -> JSON ---")
    print(json.dumps(js, ensure_ascii=False))
    print("совпадает с order.json:", js == src)
    print("--- значения по умолчанию ---")
    unpaid = order_pb2.Order(order_id="X", paid=False, total=0)
    print("paid=false,total=0 ->", len(unpaid.SerializeToString()), "байт,",
          "MessageToDict:", json_format.MessageToDict(unpaid))
    print("HasField('discount'):", back.HasField("discount"), "| discount =", back.discount)
    back.discount = 0.0
    print("после discount=0.0: HasField =", back.HasField("discount"), "| размер", back.ByteSize(), "байт")

if part in ("all", "avro"):
    print("\n=== Avro ===")
    v1 = fastavro.parse_schema(json.load(open("order_v1.avsc")))
    v2 = fastavro.parse_schema(json.load(open("order_v2.avsc")))
    with open("order_v1.avro", "wb") as f:                        # контейнер: схема + данные
        fastavro.writer(f, v1, [src])
    buf = io.BytesIO()
    fastavro.schemaless_writer(buf, v1, src)                      # только данные
    print("order_v1.avro (со схемой в заголовке):", len(open("order_v1.avro", "rb").read()), "байт")
    print("тело без схемы:", len(buf.getvalue()), "байт")
    with open("order_v1.avro", "rb") as f:
        rec = next(fastavro.reader(f))
    print("чтение схемой v1 == исходное:", rec == src)
    with open("order_v1.avro", "rb") as f:                        # старые данные, новая схема
        rec2 = next(fastavro.reader(f, reader_schema=v2))
    print("чтение старого файла схемой v2: discount =", rec2["discount"])
    new = dict(src, discount=150.0)
    buf2 = io.BytesIO()
    fastavro.schemaless_writer(buf2, v2, new)
    buf2.seek(0)
    old_view = fastavro.schemaless_reader(buf2, v2, v1)           # новые данные, старый читатель
    print("новые данные (discount=150.0) старым читателем: поле discount есть?", "discount" in old_view)
    try:
        bad = {"type": "record", "name": "Order", "namespace": "ris.order",
               "fields": json.load(open("order_v1.avsc"))["fields"] + [{"name": "discount", "type": "double"}]}
        with open("order_v1.avro", "rb") as f:
            next(fastavro.reader(f, reader_schema=fastavro.parse_schema(bad)))
    except Exception as e:
        print("поле discount без default: ", type(e).__name__, "-", str(e)[:90])

if part in ("all", "size"):
    print("\n=== Размеры одного заказа, байт (UTF-8) ===")
    order = load("order.json")
    sizes = {
        "JSON с отступами": len(src_text.encode()),
        "JSON компактный": len(json.dumps(src, ensure_ascii=False, separators=(",", ":")).encode()),
        "XML с отступами": len(manual_json_to_xml(order).encode()),
        "XML без отступов": len(manual_json_to_xml(order).replace("\n", "").replace("  ", "").encode()),
        "Protobuf": len(json_format.Parse(src_text, order_pb2.Order()).SerializeToString()),
    }
    buf = io.BytesIO(); fastavro.schemaless_writer(buf, fastavro.parse_schema(json.load(open("order_v1.avsc"))), src)
    sizes["Avro (без схемы)"] = len(buf.getvalue())
    for k, v in sizes.items():
        print(f"{k:20} {v:5}")

if part in ("all", "grow"):
    print("\n=== Рост размера при переходе бинарный -> текст: 1000 показаний датчика ===")
    import random
    random.seed(1)
    ints = [random.randint(100000, 999999) for _ in range(1000)]
    arr_schema = fastavro.parse_schema({"type": "array", "items": "int"})
    b = io.BytesIO(); fastavro.schemaless_writer(b, arr_schema, ints)
    as_json = json.dumps(ints, separators=(",", ":"))
    as_xml = "<Readings>" + "".join(f"<Value>{v}</Value>" for v in ints) + "</Readings>"
    print(f"Avro int (varint): {len(b.getvalue())} байт")
    print(f"JSON:              {len(as_json)} байт  (x{len(as_json) / len(b.getvalue()):.1f})")
    print(f"XML:               {len(as_xml)} байт  (x{len(as_xml) / len(b.getvalue()):.1f})")
