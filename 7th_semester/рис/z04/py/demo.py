"""Демонстрация конвертации заказа JSON -> XML -> JSON двумя способами."""
import json
import sys

import xmltodict

from decimal import Decimal

from orderconv import load, dumps, manual_json_to_xml, manual_xml_to_json, xtd_json_to_xml, xtd_xml_to_json


def body(xml: str) -> str:
    return xml.split("?>", 1)[1].strip()   # без пролога: xmltodict пишет encoding="utf-8"


src = load(sys.argv[1] if len(sys.argv) > 1 else "order.json")
mode = sys.argv[2] if len(sys.argv) > 2 else "all"

if mode in ("all", "manual"):
    xml1 = manual_json_to_xml(src)
    print("=== Вручную (ElementTree): JSON -> XML ===")
    print(xml1)
    back1 = manual_xml_to_json(xml1)
    print("=== Вручную: XML -> JSON ===")
    print(dumps(back1, indent=None))
    print("Совпадает с исходным:", back1 == src)

if mode in ("all", "xtd"):
    xml2 = xtd_json_to_xml(src)
    back2 = xtd_xml_to_json(xml2)
    print("=== xmltodict: JSON -> XML, совпадает с ручным:", body(xml2) == body(manual_json_to_xml(src)))
    print("=== xmltodict: XML -> JSON, совпадает с исходным:", back2 == src)

    print("\n=== xmltodict без доработки ===")
    raw = xmltodict.unparse({"Order": json.loads(json.dumps(src, default=float))}, pretty=True, indent="  ")
    print("\n".join(raw.splitlines()[7:15]) + "\n  ...")
    one = xmltodict.parse("<Order><Items><Item><Quantity>2</Quantity></Item></Items><Paid>true</Paid></Order>")
    print("parse одной позиции:", json.dumps(one, ensure_ascii=False))

if mode in ("all", "attr"):
    print("\n=== Атрибуты через ключ _attr ===")
    o = {"orderId": "ORD-2026-002", "total": {"_attr": {"currency": "RUB"}, "_text": Decimal("299.70")},
         "items": [{"_attr": {"line": 1}, "productId": "P300", "quantity": 3, "price": Decimal("99.90")}]}
    x = manual_json_to_xml(o)
    print(x)
    print("Обратно:", dumps(manual_xml_to_json(x), indent=None))
