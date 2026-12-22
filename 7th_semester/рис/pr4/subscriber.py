"""ПР4: приложение-подписчик. Запуск: python subscriber.py ИМЯ.

Команды: h - история событий с момента запуска, l - последняя запись из сервиса, q - выход.
"""
import json
import sys
import threading
import uuid
from datetime import datetime

import httpx
from confluent_kafka import Consumer

API = "http://127.0.0.1:8004/api/v1"
TOKEN = "ris-demo-token"
name = sys.argv[1] if len(sys.argv) > 1 else "sub"
history: list[dict] = []
lock = threading.Lock()
stop = threading.Event()


def listen() -> None:
    # Своя группа у каждого экземпляра: каждый подписчик получает все события (pub/sub).
    c = Consumer({"bootstrap.servers": "127.0.0.1:9092", "group.id": f"{name}-{uuid.uuid4().hex[:6]}",
                  "auto.offset.reset": "latest"})
    def assigned(consumer, parts):
        print(f"[{name}] подписан на pokedex.events, партиции {[p.partition for p in parts]}", flush=True)

    c.subscribe(["pokedex.events"], on_assign=assigned)
    while not stop.is_set():
        msg = c.poll(0.5)
        if msg is None or msg.error():
            continue
        event = json.loads(msg.value())
        event["received_at"] = datetime.now().strftime("%H:%M:%S")
        with lock:
            history.append(event)
        print(f"[{name}] событие {event['event']}: {event['num']} {event['name']} "
              f"(partition {msg.partition()}, offset {msg.offset()})", flush=True)
    c.close()


def last_record() -> None:
    with lock:
        if not history:
            print(f"[{name}] событий ещё не было", flush=True)
            return
        num = history[-1]["num"]
    r = httpx.get(f"{API}/pokemon/{num}", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=5)
    r.raise_for_status()
    print(f"[{name}] последняя запись из сервиса:", flush=True)
    for k, v in r.json().items():
        print(f"    {k}: {v}", flush=True)


threading.Thread(target=listen, daemon=True).start()
for line in sys.stdin:
    cmd = line.strip()
    if cmd == "h":
        with lock:
            print(f"[{name}] история ({len(history)}):", flush=True)
            for i, e in enumerate(history, 1):
                print(f"    {i}. {e['received_at']} {e['event']} {e['num']} {e['name']}", flush=True)
    elif cmd == "l":
        last_record()
    elif cmd == "q":
        break
stop.set()
