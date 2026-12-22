import json, sys
import requests
from cases import CASES

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8018"
ok = 0
for name, method, path, body, expected in CASES:
    r = requests.request(method, base + path, json=body, timeout=3)
    ctype = r.headers.get("content-type", "")
    passed = r.status_code == expected
    if r.status_code >= 400:   # единый формат ошибки
        e = r.json()
        passed &= set(e) == {"errorCode", "message", "timestamp"}
        info = e["errorCode"]
    elif r.content:
        d = r.json()
        info = f"{len(d)} задач" if isinstance(d, list) else f"id={d['id']} completed={d['completed']}"
    else:
        info = "пустое тело"
    ok += passed
    print(f"{'PASS' if passed else 'FAIL'}  {method:6} {path:30.30} {r.status_code}  {info}")
print(f"\nИтого: {ok}/{len(CASES)}")
