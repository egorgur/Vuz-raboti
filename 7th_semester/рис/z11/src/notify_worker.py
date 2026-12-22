"""Самостоятельно 2. Воркеры каналов уведомлений. Привязки:
email-worker: email.*   sms-worker: sms.*   push-worker: push.*   audit: все известные каналы   unrouted: ключи без привязки."""
import json
import sys
import pika

BINDINGS = {"email": ["email.*"], "sms": ["sms.*"], "push": ["push.*"], "audit": ["email.#", "sms.#", "push.#"]}


def setup(ch):
    ch.exchange_declare("notifications.unrouted", exchange_type="fanout", durable=True)
    ch.exchange_declare("notifications", exchange_type="topic", durable=True,
                        arguments={"alternate-exchange": "notifications.unrouted"})
    for name, keys in BINDINGS.items():
        ch.queue_declare(f"notify.{name}", durable=True)
        for k in keys:
            ch.queue_bind(f"notify.{name}", "notifications", routing_key=k)
    ch.queue_declare("notify.unrouted", durable=True)
    ch.queue_bind("notify.unrouted", "notifications.unrouted")


def drain(ch, name):
    out = []
    while True:
        m, props, body = ch.basic_get(f"notify.{name}")
        if m is None:
            return out
        p = json.loads(body)
        out.append(f"{m.routing_key:<22} -> {p['to']}: {p['text']}")
        ch.basic_ack(m.delivery_tag)


conn = pika.BlockingConnection(pika.ConnectionParameters("127.0.0.1"))
ch = conn.channel()
setup(ch)
if sys.argv[1:] == ["setup"]:
    print("очереди и привязки созданы:", {f"notify.{k}": v for k, v in BINDINGS.items()})
else:
    for name in ["email", "sms", "push", "audit", "unrouted"]:
        msgs = drain(ch, name)
        print(f"[{name}-worker] получено {len(msgs)}")
        for line in msgs:
            print("   ", line)
conn.close()
