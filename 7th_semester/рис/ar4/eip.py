"""Паттерны интеграции (EIP) на данных аудиторной работы 4: каждая функция – отдельный паттерн."""
import json
from xml.etree import ElementTree as ET

# ---------- маршрутизация ----------

def content_based_router(order: dict) -> str:
    """Content-Based Router: канал выбирается по содержимому (сумме заказа)."""
    total = order["total"]
    if total > 100_000:
        return "vip"
    if total >= 50_000:
        return "large"
    return "standard"


BASE_RECIPIENTS = ["warehouse", "accounting", "logistics", "email:customer"]


def recipient_list(order: dict) -> list[str]:
    """Recipient List: одно сообщение уходит нескольким получателям, список вычисляется по правилам."""
    recipients = list(BASE_RECIPIENTS)
    if order.get("type") == "VIP":
        recipients.append(f"manager:{order.get('managerId', 'на-дежурстве')}")
    return recipients


# ---------- трансформация ----------

def translator_xml_to_json(xml_text: str) -> dict:
    """Message Translator: XML -> JSON того же смысла, имена в camelCase, Total -> число."""
    root = ET.fromstring(xml_text)
    out = {}
    for el in root:
        key = el.tag[0].lower() + el.tag[1:]
        text = el.text or ""
        out[key] = int(text) if key == "total" else text
    return out


CUSTOMERS = {123: {"id": 123, "name": "Иван Петров", "email": "ivan@example.com"}}  # справочник CRM


def content_enricher(order: dict, lookup=CUSTOMERS.get) -> dict:
    """Content Enricher: дополняет сообщение данными из внешнего источника по ключу customerId."""
    c = lookup(order["customerId"])
    if c is None:
        raise LookupError(f"клиент {order['customerId']} не найден в CRM")
    return {"orderId": order["orderId"], "customerId": order["customerId"],
            "customerName": c["name"], "customerEmail": c["email"], "total": order["total"]}


def normalize_phone(p: str) -> str:
    digits = "".join(ch for ch in p if ch.isdigit())
    if len(digits) == 11 and digits[0] in "78":
        return "+7" + digits[1:]
    raise ValueError(f"не похоже на российский номер: {p}")


def normalizer(msg: dict) -> dict:
    """Normalizer: распознаёт формат источника и вызывает для него свой транслятор."""
    if "client_name" in msg:                                  # CRM-A
        name, phone, src = msg["client_name"], msg["client_phone"], "CRM-A"
    elif "fullName" in msg:                                   # CRM-C
        c = msg["contact"]
        if c["type"] != "phone":
            raise ValueError("CRM-C: контакт не телефон")
        name, phone, src = msg["fullName"], c["value"], "CRM-C"
    elif "name" in msg and "phone" in msg:                    # CRM-B
        name, phone, src = msg["name"], msg["phone"], "CRM-B"
    else:
        raise ValueError(f"неизвестный формат: {msg}")
    return {"name": name, "phone": normalize_phone(phone), "source": src}


# ---------- разделение и агрегация ----------

def splitter(order: dict) -> list[dict]:
    """Splitter: составное сообщение -> по сообщению на позицию; orderId и размер группы копируются."""
    n = len(order["items"])
    return [{"orderId": order["orderId"], "seq": i + 1, "size": n, **item}
            for i, item in enumerate(order["items"])]


class Aggregator:
    """Aggregator: копит сообщения по ключу корреляции orderId, завершает группу, когда пришли все size."""

    def __init__(self, expected: dict[str, int]):
        self.expected = expected          # orderId -> сколько частей ждать (из Splitter)
        self.groups: dict[str, list] = {}

    def add(self, msg: dict) -> dict | None:
        g = self.groups.setdefault(msg["orderId"], [])
        if any(m["productId"] == msg["productId"] for m in g):  # дубль при повторной доставке
            return None
        g.append(msg)
        if len(g) < self.expected[msg["orderId"]]:
            return None
        del self.groups[msg["orderId"]]
        return {"orderId": msg["orderId"],
                "allAvailable": all(m["available"] for m in g),
                "items": [{"productId": m["productId"], "available": m["available"]}
                          for m in sorted(g, key=lambda m: m.get("seq", 0))]}


class Resequencer:
    """Resequencer: буферизует сообщения и выпускает их строго по возрастанию seq."""

    def __init__(self, first: int = 1):
        self.next, self.buf = first, {}

    def add(self, msg: dict) -> list[dict]:
        self.buf[msg["seq"]] = msg
        out = []
        while self.next in self.buf:
            out.append(self.buf.pop(self.next))
            self.next += 1
        return out


def show(title, obj):
    print(f"--- {title}")
    print(json.dumps(obj, ensure_ascii=False) if not isinstance(obj, str) else obj)


# ---------- часть 5: конвейер из всех паттернов ----------

STOCK = {"P100": 10, "P200": 0, "P300": 7}           # остатки склада для Enricher


def normalize_order_xml(xml_text: str) -> dict:
    """Шаг 1–2: приём XML и приведение к каноническому формату."""
    r = ET.fromstring(xml_text)
    return {"orderId": r.findtext("OrderId"), "customerId": int(r.findtext("CustomerId")),
            "type": r.get("type", "Regular"),
            "items": [{"productId": i.findtext("ProductId"), "qty": int(i.findtext("Qty")),
                       "price": float(i.findtext("Price"))} for i in r.iterfind("Items/Item")]}


def pipeline(xml_text: str) -> None:
    order = normalize_order_xml(xml_text)
    show("1-2 Normalizer -> канонический заказ", order)
    order["total"] = sum(i["qty"] * i["price"] for i in order["items"])
    channel = content_based_router(order)
    if channel == "vip":
        order["type"] = "VIP"
    show("3 Content-Based Router", f"сумма {order['total']:.0f} -> канал {channel}")
    parts = splitter(order)
    show("4 Splitter", f"{len(parts)} сообщения с orderId={order['orderId']}, size={len(parts)}")
    enriched = [dict(p, inStock=STOCK.get(p["productId"], 0),
                     available=STOCK.get(p["productId"], 0) >= p["qty"]) for p in parts]
    for e in enriched:
        show("5 Content Enricher", e)
    agg = Aggregator({order["orderId"]: len(parts)})
    result = None
    for e in reversed(enriched):                    # пришли в обратном порядке
        result = agg.add(e) or result
    show("6 Aggregator", result)
    client = {"order": order["orderId"], "status": "CONFIRMED" if result["allAvailable"] else "PARTIAL",
              "missing": [i["productId"] for i in result["items"] if not i["available"]],
              "sum": round(order["total"], 2)}
    show("7 Message Translator -> формат клиента", client)
    show("8 Recipient List", recipient_list(order))


if __name__ == "__main__":
    print("== 2.1 Content-Based Router")
    for s in (120_000, 75_000, 30_000, 100_000, 50_000):
        print(f"  {s:>7} ₽ -> {content_based_router({'total': s})}")

    print("== 2.2 Recipient List")
    print("  обычный:", recipient_list({"type": "Regular"}))
    print("  VIP:    ", recipient_list({"type": "VIP", "managerId": "m-17"}))

    print("== 3.1 Message Translator")
    xml = "<Order><OrderId>ORD-001</OrderId><Customer>Иван Петров</Customer><Total>5000</Total></Order>"
    show("JSON", translator_xml_to_json(xml))

    print("== 3.2 Content Enricher")
    show("обогащённый", content_enricher({"orderId": "ORD-001", "customerId": 123, "total": 5000}))

    print("== 3.3 Normalizer")
    for m in ({"client_name": "Иван", "client_phone": "+79990001122"},
              {"name": "Иван", "phone": "89990001122"},
              {"fullName": "Иван", "contact": {"type": "phone", "value": "+79990001122"}}):
        show(json.dumps(m, ensure_ascii=False), normalizer(m))

    print("== 4.1 Splitter")
    order = {"orderId": "ORD-001", "items": [{"productId": "P100", "qty": 2},
                                             {"productId": "P200", "qty": 1},
                                             {"productId": "P300", "qty": 5}]}
    parts = splitter(order)
    for p in parts:
        show("часть", p)

    print("== 4.2 Aggregator (результаты приходят в другом порядке, один дубль)")
    stock = {"P100": True, "P200": False, "P300": True}
    results = [{"orderId": p["orderId"], "seq": p["seq"], "productId": p["productId"],
                "available": stock[p["productId"]]}
               for p in parts]
    agg = Aggregator({"ORD-001": parts[0]["size"]})
    for r in (results[2], results[0], results[0], results[1]):
        done = agg.add(r)
        print(f"  принят {r['productId']} -> {'группа не полна' if done is None else 'готово'}")
    show("итог", done)

    print("== 4.3 Resequencer")
    rs = Resequencer()
    for m in ({"seq": 3, "text": "Третье"}, {"seq": 1, "text": "Первое"},
              {"seq": 4, "text": "Четвёртое"}, {"seq": 2, "text": "Второе"}):
        out = rs.add(m)
        print(f"  пришло seq={m['seq']} -> выпущено {[o['text'] for o in out]}")

    print("== 5 Конвейер")
    pipeline("""<Order type="Regular"><OrderId>ORD-777</OrderId><CustomerId>123</CustomerId><Items>
      <Item><ProductId>P100</ProductId><Qty>2</Qty><Price>45000</Price></Item>
      <Item><ProductId>P200</ProductId><Qty>1</Qty><Price>15000</Price></Item>
      <Item><ProductId>P300</ProductId><Qty>5</Qty><Price>1200</Price></Item></Items></Order>""")
