"""Конвертация заказа JSON <-> XML: вручную (ElementTree) и через xmltodict."""
import json
import re
from decimal import Decimal
from xml.etree import ElementTree as ET

import xmltodict

# Типы полей заказа: без них при обратном разборе XML всё станет строками.
INT_FIELDS = {"quantity"}
DEC_FIELDS = {"price", "total", "discount"}
BOOL_FIELDS = {"paid"}
# Имя элемента для элементов массива: items -> Item
SINGULAR = {"items": "item"}


def tag(key: str) -> str:
    """orderId -> OrderId (стиль XML-элементов)."""
    return key[0].upper() + key[1:]


def key(tag_: str) -> str:
    """OrderId -> orderId."""
    return tag_[0].lower() + tag_[1:]


def scalar_to_text(v) -> str:
    if isinstance(v, bool):  # проверяем до int: bool в Python наследует int
        return "true" if v else "false"
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    return str(v)


def text_to_scalar(k: str, text: str):
    if k in BOOL_FIELDS:
        if text not in ("true", "false", "1", "0"):
            raise ValueError(f"{k}: ожидалось true/false, получено {text!r}")
        return text in ("true", "1")
    if k in INT_FIELDS:
        return int(text)
    if k in DEC_FIELDS:
        return Decimal(text)
    return text


# ---------- ручное преобразование ----------

def build(parent: ET.Element, k: str, v) -> None:
    if k == "_attr":                       # {"_attr": {...}} -> атрибуты элемента
        for an, av in v.items():
            parent.set(an, scalar_to_text(av))
        return
    if k == "_text":                       # {"_text": ...} -> текст элемента с атрибутами
        parent.text = scalar_to_text(v)
        return
    el = ET.SubElement(parent, tag(k))
    if isinstance(v, dict):
        for ck, cv in v.items():
            build(el, ck, cv)
    elif isinstance(v, list):              # массив -> обёртка + повторяющиеся элементы
        for item in v:
            build(el, SINGULAR.get(k, k + "Item"), item)
    else:
        el.text = scalar_to_text(v)


def manual_json_to_xml(order: dict) -> str:
    root = ET.Element("Order")
    for k, v in order.items():
        build(root, k, v)
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def parse(el: ET.Element):
    k = key(el.tag)
    children = list(el)
    if not children and not el.attrib:
        return text_to_scalar(k, el.text or "")
    if k in SINGULAR:                      # обёртка массива -> list
        return [parse(c) for c in children]
    obj = {}
    if el.attrib:
        obj["_attr"] = dict(el.attrib)     # типы атрибутов не восстанавливаются: всё строки
        if not children:
            obj["_text"] = text_to_scalar(k, el.text or "")
            return obj
    for c in children:
        obj[key(c.tag)] = parse(c)
    return obj


def manual_xml_to_json(xml_text: str) -> dict:
    root = ET.fromstring(xml_text.encode())
    return {key(c.tag): parse(c) for c in root}


# ---------- xmltodict ----------

def to_xtd(k: str, v):
    """Подготовка словаря для xmltodict: _attr -> @атрибуты, items -> Items/Item[]."""
    if isinstance(v, dict):
        out = {}
        for ck, cv in v.items():
            if ck == "_attr":
                out.update({"@" + an: scalar_to_text(av) for an, av in cv.items()})
            elif ck == "_text":
                out["#text"] = scalar_to_text(cv)
            else:
                out[tag(ck)] = to_xtd(ck, cv)
        return out
    if isinstance(v, list):
        return {tag(SINGULAR.get(k, k + "Item")): [to_xtd("", i) for i in v]}
    return scalar_to_text(v)


def xtd_json_to_xml(order: dict) -> str:
    return xmltodict.unparse({"Order": to_xtd("", order)}, pretty=True, indent="  ")


def _post(path, k, v):
    """postprocessor xmltodict: возвращаем имена ключей и типы значений."""
    if k.startswith("@"):
        return k, v
    jk = key(k)
    if isinstance(v, str):
        return jk, text_to_scalar(jk, v)
    return jk, v


def xtd_xml_to_json(xml_text: str) -> dict:
    d = xmltodict.parse(xml_text, postprocessor=_post, force_list=("Item",))
    order = d["order"]

    def fix(v, k=""):
        if isinstance(v, dict):
            if "#text" in v:
                v["_text"] = text_to_scalar(k, v.pop("#text"))
            attrs = {a[1:]: v.pop(a) for a in [a for a in v if a.startswith("@")]}
            for kk in list(v):
                if kk in SINGULAR:                 # Items: {item: [...]} -> [...]
                    arr = (v[kk] or {}).get(SINGULAR[kk], [])
                    if isinstance(arr, dict):      # force_list не срабатывает при postprocessor
                        arr = [arr]
                    v[kk] = [fix(i) for i in arr]
                else:
                    v[kk] = fix(v[kk], kk)
            if attrs:
                v = {"_attr": attrs, **v}
        return v
    return fix(dict(order))


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f, parse_float=Decimal)


def dumps(order: dict, indent=2) -> str:
    return json.dumps(order, ensure_ascii=False, indent=indent,
                      default=lambda d: float(d) if isinstance(d, Decimal) else str(d))
