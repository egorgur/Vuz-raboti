"""Контрактные проверки:
1) openapi.yaml – валидатор openapi-spec-validator; ответы, записанные demo.py, проверяются по схемам ответов;
2) asyncapi.yaml – структура 3.0, разрешимость всех $ref, примеры сообщений и все реальные события из Kafka
   проверяются по схемам payload и заголовков;
3) bank.wsdl – XSD из wsdl:types компилируется, примеры SOAP-сообщений проверяются по схеме."""
import copy
import glob
import json
import sys
import uuid

import yaml
from jsonschema import Draft7Validator
from lxml import etree
from openapi_spec_validator import validate

sys.path.insert(0, "services")
import soap  # noqa: E402
from common import KAFKA  # noqa: E402

ok_all = True


def res(name, ok, info=""):
    global ok_all
    ok_all &= ok
    print(f"{'OK  ' if ok else 'FAIL'} {name}{(': ' + info) if info else ''}")


def resolve(doc, node, conv=None):
    """Раскрыть локальные $ref; conv – преобразование узла схемы (nullable OAS 3.0 -> JSON Schema)."""
    if isinstance(node, dict):
        if "$ref" in node:
            t = doc
            for part in node["$ref"].lstrip("#/").split("/"):
                t = t[part]
            return resolve(doc, t, conv)
        out = {k: resolve(doc, v, conv) for k, v in node.items()}
        return conv(out) if conv else out
    if isinstance(node, list):
        return [resolve(doc, x, conv) for x in node]
    return node


def oas_conv(s):
    s = dict(s)
    if s.pop("nullable", False) and "type" in s:
        s["type"] = [s["type"], "null"]
    if s.get("exclusiveMinimum") is True:
        s["exclusiveMinimum"] = s.pop("minimum")
    return s


# ---------- OpenAPI ----------
oas = yaml.safe_load(open("contracts/openapi.yaml", encoding="utf-8"))
validate(oas)
ops = {op["operationId"]: op for p in oas["paths"].values() for op in p.values()}
res("openapi.yaml: OpenAPI 3.0.3 valid", True, f"{len(ops)} операции, коды: " +
    ", ".join(sorted({c for op in ops.values() for c in op["responses"]})))
bad = 0
for name, ex in oas["components"]["examples"].items():
    errs = list(Draft7Validator(resolve(oas, oas["components"]["schemas"]["Order"], oas_conv)).iter_errors(ex["value"]))
    bad += len(errs)
for rname, r in oas["components"]["responses"].items():
    for ct, media in r["content"].items():
        errs = list(Draft7Validator(resolve(oas, media["schema"], oas_conv)).iter_errors(media["example"]))
        bad += len(errs)
res("openapi.yaml: примеры ответов соответствуют схемам", bad == 0, f"ошибок {bad}")
log = json.load(open("demo/http_log.json", encoding="utf-8"))
bad, seen = [], set()
for e in log:
    resp = ops[e["op"]]["responses"].get(str(e["status"]))
    if resp is None:
        bad.append(f"{e['op']} {e['status']} не описан")
        continue
    resp = resolve(oas, resp, oas_conv)
    ct = e["content_type"].split(";")[0]
    if ct not in resp["content"]:
        bad.append(f"{e['op']} {e['status']} content-type {ct}")
        continue
    errs = list(Draft7Validator(resp["content"][ct]["schema"]).iter_errors(e["body"]))
    if errs:
        bad.append(f"{e['op']} {e['status']}: {errs[0].message}")
    seen.add((e["op"], e["status"]))
res(f"ответы прототипа ({len(log)} шт.) соответствуют openapi.yaml", not bad,
    "; ".join(bad) if bad else "пары операция/код: " + ", ".join(f"{o}:{s}" for o, s in sorted(seen)))

# ---------- AsyncAPI ----------
aa = yaml.safe_load(open("contracts/asyncapi.yaml", encoding="utf-8"))
res("asyncapi.yaml: версия 3.0.0", aa["asyncapi"] == "3.0.0")
refs, broken = [], []


def walk(n):
    if isinstance(n, dict):
        for k, v in n.items():
            if k == "$ref":
                refs.append(v)
            walk(v)
    elif isinstance(n, list):
        for x in n:
            walk(x)


walk(aa)
for r in refs:
    t = aa
    try:
        for part in r.lstrip("#/").split("/"):
            t = t[part]
    except (KeyError, TypeError):
        broken.append(r)
res("asyncapi.yaml: все $ref разрешаются", not broken, f"{len(refs)} ссылок" + (f", битые: {broken}" if broken else ""))
for opn, op in aa["operations"].items():
    assert op["action"] in ("send", "receive"), opn
res("asyncapi.yaml: операции send/receive", True,
    f"{sum(o['action'] == 'send' for o in aa['operations'].values())} send, "
    f"{sum(o['action'] == 'receive' for o in aa['operations'].values())} receive, {len(aa['channels'])} каналов")
schemas_by_topic, headers_schema = {}, None
for ch in aa["channels"].values():
    for mref in ch["messages"].values():
        m = resolve(aa, mref)
        schemas_by_topic[ch["address"]] = m
bad = 0
for topic, m in schemas_by_topic.items():
    for ex in m.get("examples", []):
        bad += len(list(Draft7Validator(m["payload"]).iter_errors(ex["payload"])))
res("asyncapi.yaml: примеры сообщений соответствуют схемам", bad == 0, f"ошибок {bad}")
trait_headers = resolve(aa, aa["components"]["messageTraits"]["OrderEventTrait"]["headers"])

from confluent_kafka import Consumer  # noqa: E402
c = Consumer({"bootstrap.servers": KAFKA, "group.id": f"contract-check-{uuid.uuid4()}",
              "auto.offset.reset": "earliest", "enable.auto.commit": False})
c.subscribe(list(schemas_by_topic))
counts, bad, idle = {}, [], 0
while idle < 5:
    m = c.poll(1.0)
    if m is None:
        idle += 1
        continue
    if m.error():
        continue
    idle = 0
    sch = schemas_by_topic[m.topic()]
    h = {k: v.decode() for k, v in (m.headers() or [])}
    if m.topic().endswith(".dlq"):
        errs = list(Draft7Validator(sch["headers"]).iter_errors(h))
    else:
        try:
            body = json.loads(m.value())
        except ValueError:
            body = None
        if body is None:
            counts["(битые, тест DLQ)"] = counts.get("(битые, тест DLQ)", 0) + 1
            continue
        errs = list(Draft7Validator(sch["payload"]).iter_errors(body)) + \
            list(Draft7Validator(trait_headers).iter_errors(h))
    counts[m.topic()] = counts.get(m.topic(), 0) + 1
    if errs:
        bad.append(f"{m.topic()}@{m.offset()}: {errs[0].message}")
c.close()
res(f"события в Kafka ({sum(counts.values())} шт.) соответствуют asyncapi.yaml", not bad,
    "; ".join(bad[:3]) if bad else ", ".join(f"{k}={v}" for k, v in counts.items()))

# ---------- WSDL ----------
wsdl = etree.parse("contracts/bank.wsdl")
ops = [o.get("name") for o in wsdl.findall(".//{http://schemas.xmlsoap.org/wsdl/}portType/"
                                            "{http://schemas.xmlsoap.org/wsdl/}operation")]
res("bank.wsdl: XSD компилируется", soap.SCHEMA is not None, f"операции portType: {', '.join(ops)}")
bad = []
for f in sorted(glob.glob("contracts/examples/*.xml")):
    doc = etree.parse(f).getroot()
    el = soap.body_element(doc)
    if el.tag.endswith("Fault"):
        el = el.find(".//b:PaymentFault", soap.NS)
    errs = soap.validate_payload(el)
    if errs:
        bad.append(f"{f}: {errs[0]}")
res(f"примеры SOAP ({len(glob.glob('contracts/examples/*.xml'))} файлов) соответствуют XSD", not bad, "; ".join(bad))
print("ИТОГ:", "все проверки пройдены" if ok_all else "есть ошибки")
