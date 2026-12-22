"""Задание 2. JSON-RPC клиент (раздел 5.2). В jsonrpcclient 4.x request() только формирует JSON,
а HTTP-запрос отправляется отдельно (здесь httpx); parse() разбирает ответ в Ok или Error."""
import json

import httpx
from jsonrpcclient import Error, Ok, parse, request

URL = "http://127.0.0.1:5000"
calls = [("greet", {"name": "World"}), ("divide", {"a": 10, "b": 4}), ("divide", {"a": 1, "b": 0}),
         ("unknown", None), ("greet", {"nam": "typo"})]
for name, params in calls:
    req = request(name, params=params) if params else request(name)
    resp = httpx.post(URL, json=req)
    result = parse(resp.json())
    shown = json.dumps(req, ensure_ascii=False)
    if isinstance(result, Ok):
        print(f"--> {shown}\n<-- result: {result.result!r}")
    else:
        print(f"--> {shown}\n<-- error {result.code}: {result.message}")
