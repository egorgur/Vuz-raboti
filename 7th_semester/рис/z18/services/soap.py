"""SOAP 1.1 по контракту contracts/bank.wsdl: сборка конвертов с WS-Security UsernameToken
(PasswordDigest), разбор ответов и SOAP Fault, проверка тела по XSD из раздела wsdl:types."""
import base64
import hashlib
import os
import uuid
from datetime import datetime, timedelta, timezone

from lxml import etree

WSDL = os.path.join(os.path.dirname(__file__), "..", "contracts", "bank.wsdl")
NS = {"soap": "http://schemas.xmlsoap.org/soap/envelope/",
      "b": "http://bank.example/payments/v1",
      "wsse": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd",
      "wsu": "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"}
PW_DIGEST = ("http://docs.oasis-open.org/wss/2004/01/"
             "oasis-200401-wss-username-token-profile-1.0#PasswordDigest")


def _schema():
    wsdl = etree.parse(WSDL)
    xsd = wsdl.find(".//{http://www.w3.org/2001/XMLSchema}schema")
    return etree.XMLSchema(etree.fromstring(etree.tostring(xsd)))


SCHEMA = _schema()


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def password_digest(nonce_b64, created, password):
    raw = base64.b64decode(nonce_b64) + created.encode() + password.encode()
    return base64.b64encode(hashlib.sha1(raw).digest()).decode()


def envelope(body_xml, username=None, password=None):
    header = ""
    if username:
        nonce = base64.b64encode(os.urandom(16)).decode()
        now = datetime.now(timezone.utc)
        created = iso(now)
        header = f"""<wsse:Security soap:mustUnderstand="1" xmlns:wsse="{NS['wsse']}" xmlns:wsu="{NS['wsu']}">
      <wsu:Timestamp><wsu:Created>{created}</wsu:Created><wsu:Expires>{iso(now + timedelta(minutes=5))}</wsu:Expires></wsu:Timestamp>
      <wsse:UsernameToken>
        <wsse:Username>{username}</wsse:Username>
        <wsse:Password Type="{PW_DIGEST}">{password_digest(nonce, created, password)}</wsse:Password>
        <wsse:Nonce>{nonce}</wsse:Nonce>
        <wsu:Created>{created}</wsu:Created>
      </wsse:UsernameToken>
    </wsse:Security>"""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<soap:Envelope xmlns:soap="{NS['soap']}" xmlns:b="{NS['b']}">
  <soap:Header>
    {header}
  </soap:Header>
  <soap:Body>
    {body_xml}
  </soap:Body>
</soap:Envelope>"""


def charge_body(order_id, amount, card_token, idem_key, description=None):
    d = f"<b:description>{description}</b:description>" if description else ""
    return (f"<b:ChargeRequest><b:orderId>{order_id}</b:orderId><b:amount>{amount:.2f}</b:amount>"
            f"<b:currency>RUB</b:currency><b:cardToken>{card_token}</b:cardToken>"
            f"<b:idempotencyKey>{idem_key}</b:idempotencyKey>{d}</b:ChargeRequest>")


def refund_body(txn, amount, reason, idem_key):
    return (f"<b:RefundRequest><b:transactionId>{txn}</b:transactionId><b:amount>{amount:.2f}</b:amount>"
            f"<b:reason>{reason}</b:reason><b:idempotencyKey>{idem_key}</b:idempotencyKey></b:RefundRequest>")


def fault(code_side, string, code, message, retryable):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<soap:Envelope xmlns:soap="{NS['soap']}" xmlns:b="{NS['b']}">
  <soap:Body>
    <soap:Fault>
      <faultcode>soap:{code_side}</faultcode>
      <faultstring>{string}</faultstring>
      <detail>
        <b:PaymentFault><b:code>{code}</b:code><b:message>{message}</b:message><b:retryable>{str(retryable).lower()}</b:retryable></b:PaymentFault>
      </detail>
    </soap:Fault>
  </soap:Body>
</soap:Envelope>"""


def body_element(doc):
    body = doc.find("soap:Body", NS)
    return body[0] if len(body) else None


def validate_payload(el):
    """Проверка элемента тела по XSD из WSDL; возвращает список ошибок."""
    ok = SCHEMA.validate(etree.fromstring(etree.tostring(el)))
    return [] if ok else [str(e.message) for e in SCHEMA.error_log]


class SoapFault(Exception):
    def __init__(self, faultcode, faultstring, code, message, retryable):
        super().__init__(f"{faultcode}: {code} {message}")
        self.faultcode, self.faultstring, self.code, self.retryable = faultcode, faultstring, code, retryable


def parse_response(xml_bytes):
    """Разбор ответа: dict полей ответа или исключение SoapFault."""
    doc = etree.fromstring(xml_bytes)
    el = body_element(doc)
    if el.tag == f"{{{NS['soap']}}}Fault":
        pf = el.find(".//b:PaymentFault", NS)
        raise SoapFault(el.findtext("faultcode"), el.findtext("faultstring"),
                        pf.findtext("b:code", namespaces=NS), pf.findtext("b:message", namespaces=NS),
                        pf.findtext("b:retryable", namespaces=NS) == "true")
    errors = validate_payload(el)
    if errors:
        raise ValueError(f"response violates bank.wsdl: {errors}")
    return {etree.QName(c).localname: c.text for c in el}


def new_key():
    return uuid.uuid4().hex
