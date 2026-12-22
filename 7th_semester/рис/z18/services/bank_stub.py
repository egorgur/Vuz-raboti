"""Заглушка внешнего банка (SOAP 1.1 по contracts/bank.wsdl).
Проверяет WS-Security UsernameToken (PasswordDigest, свежесть Created, повтор Nonce) и тело по XSD,
поддерживает идемпотентность по idempotencyKey. Режим отказов переключается POST /admin/mode?m=ok|down|slow."""
import hashlib
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from lxml import etree

import soap
from common import get_logger

log = get_logger("bank")
USER = os.getenv("BANK_USER", "food-platform")
PASSWORD = os.getenv("BANK_PASSWORD", "test-bank-pass")  # тестовые учётные данные заглушки
STATE = {"mode": os.getenv("BANK_MODE", "ok")}
IDEM, NONCES, TXNS, LOCK = {}, set(), {}, threading.Lock()


def check_security(doc):
    sec = doc.find("soap:Header/wsse:Security", soap.NS)
    if sec is None:
        return "missing wsse:Security"
    ut = sec.find("wsse:UsernameToken", soap.NS)
    user = ut.findtext("wsse:Username", namespaces=soap.NS)
    pw = ut.findtext("wsse:Password", namespaces=soap.NS)
    nonce = ut.findtext("wsse:Nonce", namespaces=soap.NS)
    created = ut.findtext("wsu:Created", namespaces=soap.NS)
    if user != USER or pw != soap.password_digest(nonce, created, PASSWORD):
        return "bad username or password digest"
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(created.replace("Z", "+00:00"))).total_seconds()
    if abs(age) > 300:
        return "stale Created"
    with LOCK:
        if nonce in NONCES:
            return "nonce replay"
        NONCES.add(nonce)
    return None


class H(BaseHTTPRequestHandler):
    def reply(self, code, xml):
        data = xml.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/xml; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        url = urlparse(self.path)
        if url.path == "/admin/mode":
            STATE["mode"] = parse_qs(url.query).get("m", ["ok"])[0]
            log.info(f"mode -> {STATE['mode']}")
            return self.reply(200, f"<mode>{STATE['mode']}</mode>")
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if STATE["mode"] == "down":
            log.warning("simulated outage: 503")
            return self.reply(503, soap.fault("Server", "Service Unavailable", "TEMPORARILY_UNAVAILABLE",
                                              "bank is temporarily unavailable", True))
        if STATE["mode"] == "slow":
            time.sleep(3)
        try:
            doc = etree.fromstring(raw)
        except etree.XMLSyntaxError as e:
            return self.reply(500, soap.fault("Client", "Malformed XML", "INVALID_REQUEST", str(e), False))
        err = check_security(doc)
        if err:
            log.warning(f"auth failed: {err}")
            return self.reply(500, soap.fault("Client", "Authentication failed", "AUTH_FAILED", err, False))
        el = soap.body_element(doc)
        errors = soap.validate_payload(el)
        if errors:
            return self.reply(500, soap.fault("Client", "Schema validation failed", "INVALID_REQUEST",
                                              "; ".join(errors)[:300], False))
        f = {etree.QName(c).localname: c.text for c in el}
        op = etree.QName(el).localname
        fp = hashlib.sha256(etree.tostring(el)).hexdigest()
        with LOCK:
            if f["idempotencyKey"] in IDEM:
                old_fp, resp = IDEM[f["idempotencyKey"]]
                if old_fp != fp:
                    return self.reply(500, soap.fault("Client", "Idempotency key reuse", "DUPLICATE_MISMATCH",
                                                      "same key, different request", False))
                log.info(f"{op} replay for key {f['idempotencyKey'][:8]}")
                return self.reply(200, resp)
        now = soap.iso(datetime.now(timezone.utc))
        if op == "ChargeRequest":
            txn = "txn_" + uuid.uuid4().hex[:12]
            if f["cardToken"].startswith("tok_DECLINE"):
                body = (f"<b:ChargeResponse><b:transactionId>{txn}</b:transactionId><b:status>DECLINED</b:status>"
                        f"<b:processedAt>{now}</b:processedAt><b:declineReason>insufficient funds</b:declineReason>"
                        f"</b:ChargeResponse>")
            else:
                TXNS[txn] = float(f["amount"])
                body = (f"<b:ChargeResponse><b:transactionId>{txn}</b:transactionId><b:status>APPROVED</b:status>"
                        f"<b:processedAt>{now}</b:processedAt></b:ChargeResponse>")
            log.info(f"Charge {f['orderId']} {f['amount']} RUB -> {txn}")
        else:
            if f["transactionId"] not in TXNS:
                return self.reply(500, soap.fault("Client", "Unknown transaction", "TRANSACTION_NOT_FOUND",
                                                  f["transactionId"], False))
            body = (f"<b:RefundResponse><b:refundId>rf_{uuid.uuid4().hex[:12]}</b:refundId>"
                    f"<b:status>REFUNDED</b:status><b:processedAt>{now}</b:processedAt></b:RefundResponse>")
            log.info(f"Refund {f['transactionId']} {f['amount']} RUB")
        resp = soap.envelope(body)
        with LOCK:
            IDEM[f["idempotencyKey"]] = (fp, resp)
        self.reply(200, resp)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8090"))
    log.info(f"bank SOAP stub on :{port}/bank/v1/soap mode={STATE['mode']}")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
