"""Испытания интеграции задания 7: производительность трёх паттернов и надёжность при сбоях.

Запуск: python tests/run_tests.py <perf|crash|retry|notify|timeout>
"""
import json
import os
import sqlite3
import statistics
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
from confluent_kafka import Consumer, TopicPartition

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WEB = "http://127.0.0.1:8007"
DB = os.path.join(ROOT, "run", "legacy.db")
SENT = os.path.join(ROOT, "run", "sent.jsonl")
KBIN = os.path.join(ROOT, "..", "tools", "kafka_2.13-4.4.0", "bin")
client = httpx.Client(timeout=10)


def svc(action, name, **env):
    subprocess.run([os.path.join(ROOT, "svc.sh"), action, name], env={**os.environ, **env}, check=False)


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def post_orders(prefix, n, threads=16, amount=lambda i: 100.0 + i):
    lat, codes = [], {}

    def one(i):
        t = time.perf_counter()
        r = client.post(f"{WEB}/orders", json={"orderId": f"{prefix}-{i:05d}", "amount": amount(i)})
        lat.append((time.perf_counter() - t) * 1000)
        codes[r.status_code] = codes.get(r.status_code, 0) + 1
    t0 = time.perf_counter()
    with ThreadPoolExecutor(threads) as ex:
        list(ex.map(one, range(n)))
    return time.perf_counter() - t0, lat, codes


def db_rows(sql, *args):
    with sqlite3.connect(DB, timeout=10) as c:
        return c.execute(sql, args).fetchall()


def wait_until(cond, timeout=120, step=0.5):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return time.time() - t0
        time.sleep(step)
    return None


def sent_for(prefix):
    if not os.path.exists(SENT):
        return []
    return [json.loads(l) for l in open(SENT) if f'"{prefix}-' in l]


def lag(group):
    r = subprocess.run([os.path.join(KBIN, "kafka-consumer-groups.sh"), "--bootstrap-server", "127.0.0.1:9092",
                        "--describe", "--group", group], capture_output=True, text=True)
    return "\n".join(l for l in r.stdout.splitlines() if l.strip())


def dlt_count(topic, since):
    c = Consumer({"bootstrap.servers": "127.0.0.1:9092", "group.id": f"probe-{uuid.uuid4()}",
                  "enable.auto.commit": False})
    md = c.list_topics(topic, timeout=5).topics[topic].partitions
    total = 0
    for p in md:
        lo, hi = c.get_watermark_offsets(TopicPartition(topic, p), timeout=5)
        total += hi - since.get(p, lo)
    c.close()
    return total


def dlt_offsets(topic):
    c = Consumer({"bootstrap.servers": "127.0.0.1:9092", "group.id": f"probe-{uuid.uuid4()}"})
    md = c.list_topics(topic, timeout=5).topics[topic].partitions
    res = {p: c.get_watermark_offsets(TopicPartition(topic, p), timeout=5)[1] for p in md}
    c.close()
    return res


def report_e2e(name, xs):
    print(f"  {name:38} p50 {pct(xs, 50):6.0f} мс   p95 {pct(xs, 95):6.0f} мс   max {max(xs):6.0f} мс")


# ---------------------------------------------------------------------------
def perf(n=2000):
    prefix = f"P{int(time.time())}"
    print(f"== Производительность: {n} заказов, 16 параллельных клиентов")
    dur, lat, codes = post_orders(prefix, n)
    print(f"  HTTP POST /orders: {n / dur:.0f} запр/с, коды {codes}, "
          f"задержка p50 {pct(lat, 50):.1f} мс, p95 {pct(lat, 95):.1f} мс")
    t = wait_until(lambda: db_rows("SELECT count(*) FROM orders WHERE order_id LIKE ?", prefix + "%")[0][0] == n
                   and len(sent_for(prefix)) >= n)
    print(f"  все сообщения обработаны через {t:.1f} с после окончания отправки")
    p2p = [d - c for c, d in db_rows("SELECT created_ms, done_ms FROM orders WHERE order_id LIKE ?", prefix + "%")]
    report_e2e("1 Point-to-Point (Spring, legacy.orders)", p2p)
    audit = [d - c for c, d in db_rows("SELECT created_ms, done_ms FROM audit WHERE order_id LIKE ?", prefix + "%")]
    report_e2e("2 Pub-Sub: подписчик legacy-audit", audit)
    report_e2e("2 Pub-Sub: подписчик notify (Node.js)", [s["doneMs"] - s["createdMs"] for s in sent_for(prefix)])

    m = 1000
    rr = []

    def ask(i):
        t0 = time.perf_counter()
        r = client.get(f"{WEB}/customers/{i}/check")
        rr.append(((time.perf_counter() - t0) * 1000, r.status_code))
    t0 = time.perf_counter()
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(ask, range(m)))
    d = time.perf_counter() - t0
    ok = [x for x, c in rr if c == 200]
    print(f"  3 Request-Reply: {m / d:.0f} запр/с, успешно {len(ok)}/{m}, "
          f"p50 {pct(ok, 50):.1f} мс, p95 {pct(ok, 95):.1f} мс, max {max(ok):.0f} мс")


def crash(n=2000):
    prefix = f"C{int(time.time())}"
    print(f"== Надёжность: падение legacy (kill -9) во время приёма {n} заказов")
    import threading
    res = {}
    th = threading.Thread(target=lambda: res.update(r=post_orders(prefix, n, threads=8)))
    th.start()
    wait_until(lambda: db_rows("SELECT count(*) FROM orders WHERE order_id LIKE ?", prefix + "%")[0][0] >= 300, step=0.05)
    done_before = db_rows("SELECT count(*) FROM orders WHERE order_id LIKE ?", prefix + "%")[0][0]
    os.environ["SIGNAL"] = "-KILL"
    svc("stop", "legacy")
    os.environ.pop("SIGNAL")
    print(f"  legacy убит после обработки {done_before} заказов")
    th.join()
    dur, lat, codes = res["r"]
    print(f"  веб-приложение приняло заказы без ошибок: коды {codes}")
    time.sleep(2)
    print("  отставание группы legacy-orders, пока legacy не работает:")
    for l in lag("legacy-orders").splitlines()[:4]:
        print("   ", " ".join(l.split()[:7]))
    svc("start", "legacy")
    t = wait_until(lambda: db_rows("SELECT count(*) FROM orders WHERE order_id LIKE ?", prefix + "%")[0][0] == n)
    got = db_rows("SELECT count(*) FROM orders WHERE order_id LIKE ?", prefix + "%")[0][0]
    dup = db_rows("SELECT count(*) FROM duplicates WHERE order_id LIKE ?", prefix + "%")[0][0]
    print(f"  после перезапуска догнал очередь за {t:.1f} с: обработано {got}/{n}, потеряно {n - got}, "
          f"повторных доставок отсеяно {dup}")


def retry(n=500, poison=10):
    prefix = f"R{int(time.time())}"
    print(f"== Retry и DLQ: legacy с 20 % временных сбоев, {n} обычных и {poison} битых заказов (amount = -1)")
    svc("stop", "legacy")
    time.sleep(2)
    log_size = os.path.getsize(os.path.join(ROOT, "run", "legacy.log"))
    svc("start", "legacy", FLAKY="0.2")
    time.sleep(10)
    since = dlt_offsets("legacy.orders-dlt")
    post_orders(prefix, n + poison, amount=lambda i: -1.0 if i >= n else 100.0 + i)
    t = wait_until(lambda: db_rows("SELECT count(*) FROM orders WHERE order_id LIKE ?", prefix + "%")[0][0] == n
                   and dlt_count("legacy.orders-dlt", since) >= poison)
    got = db_rows("SELECT count(*) FROM orders WHERE order_id LIKE ?", prefix + "%")[0][0]
    with open(os.path.join(ROOT, "run", "legacy.log"), encoding="utf-8", errors="replace") as f:
        f.seek(log_size)
        lines = [l for l in f if "сбой попытки" in l and prefix in l]
    transient = sum("временно недоступна" in l for l in lines)
    poison_fail = sum("должна быть > 0" in l for l in lines)
    print(f"  за {t:.1f} с обработано {got}/{n}; временных сбоев (после них повтор) {transient}, "
          f"сбоев битых сообщений {poison_fail} (без повтора),\n  "
          f"в legacy.orders-dlt {dlt_count('legacy.orders-dlt', since)} (ожидалось {poison}), "
          f"дублей {db_rows('SELECT count(*) FROM duplicates WHERE order_id LIKE ?', prefix + '%')[0][0]}")
    svc("stop", "legacy")
    time.sleep(2)
    svc("start", "legacy")
    time.sleep(10)


def notify_down(n=300):
    prefix = f"N{int(time.time())}"
    print(f"== Надёжность Pub-Sub: сервис уведомлений остановлен, отправляется {n} заказов")
    svc("stop", "notify")
    post_orders(prefix, n)
    a = db_rows("SELECT count(*) FROM audit WHERE order_id LIKE ?", prefix + "%")[0][0]
    wait_until(lambda: db_rows("SELECT count(*) FROM audit WHERE order_id LIKE ?", prefix + "%")[0][0] == n)
    print(f"  legacy-audit получил {db_rows('SELECT count(*) FROM audit WHERE order_id LIKE ?', prefix + '%')[0][0]}/{n}, "
          f"notify получил {len(sent_for(prefix))}/{n}")
    svc("start", "notify")
    t = wait_until(lambda: len(sent_for(prefix)) >= n)
    print(f"  notify запущен и через {t:.1f} с получил {len(sent_for(prefix))}/{n} событий")


def timeout():
    print("== Request-Reply при недоступном legacy")
    svc("stop", "legacy")
    time.sleep(2)
    t = time.perf_counter()
    r = client.get(f"{WEB}/customers/7/check", params={"timeout": 2})
    print(f"  ответ {r.status_code} через {(time.perf_counter() - t):.1f} с: {r.json()['detail']}")
    svc("start", "legacy")
    time.sleep(10)
    r = client.get(f"{WEB}/customers/7/check")
    print(f"  после запуска legacy: {r.status_code} {r.json()}")


if __name__ == "__main__":
    {"perf": perf, "crash": crash, "retry": retry, "notify": notify_down, "timeout": timeout}[sys.argv[1]]()
