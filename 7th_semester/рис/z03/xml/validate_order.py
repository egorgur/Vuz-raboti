"""Проверка XML-заказа по схеме order.xsd и вывод его содержимого.

Использование: python validate_order.py <заказ.xml> [--report]
"""
import sys
from decimal import Decimal
from pathlib import Path

from lxml import etree

HERE = Path(__file__).resolve().parent
NS = {"o": "http://example.com/order"}


def load_schema() -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(str(HERE / "order.xsd")))


def check_total(doc) -> str | None:
    """XSD 1.0 не умеет сравнивать значения, поэтому сумму проверяем в коде."""
    total = doc.findtext("o:Total", namespaces=NS)
    if total is None:
        return None
    calc = sum(Decimal(i.findtext("o:Quantity", namespaces=NS)) * Decimal(i.findtext("o:Price", namespaces=NS))
               for i in doc.iterfind("o:Items/o:Item", namespaces=NS))
    if Decimal(total) != calc:
        return f"Total = {total}, а сумма позиций Quantity*Price = {calc:.2f}"
    return None


def main() -> int:
    if len(sys.argv) < 2:
        print("Использование: python validate_order.py <заказ.xml> [--report]")
        return 2
    path = Path(sys.argv[1])
    try:
        doc = etree.parse(str(path)).getroot()
    except OSError:
        print(f"ОШИБКА: файл {path} не найден")
        return 1
    except etree.XMLSyntaxError as e:
        print(f"ОШИБКА: документ не является правильно построенным XML (строка {e.lineno}): {e.msg}")
        return 1

    schema = load_schema()
    if not schema.validate(doc):
        print(f"ОШИБКА: {path.name} не соответствует схеме order.xsd:")
        for err in schema.error_log:
            print(f"  строка {err.line}: {err.message}")
        return 1
    problem = check_total(doc)
    if problem:
        print(f"ОШИБКА: {path.name} прошёл XSD, но сумма неверна: {problem}")
        return 1

    items = doc.findall("o:Items/o:Item", namespaces=NS)
    total = doc.findtext("o:Total", namespaces=NS) or "(не указан)"
    print(f"{path.name}: документ валиден")
    print(f"  OrderId:  {doc.findtext('o:OrderId', namespaces=NS)}")
    print(f"  Customer: {doc.findtext('o:Customer', namespaces=NS)}")
    print(f"  Total:    {total}")
    print(f"  Позиций:  {len(items)}")

    if "--report" in sys.argv:
        xslt = etree.XSLT(etree.parse(str(HERE / "order2txt.xsl")))
        print("\n" + str(xslt(doc.getroottree())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
