import json
from cases import CASES
items = []
for name, method, path, body, expected in CASES:
    url = "{{baseUrl}}" + path
    p, _, q = path.partition("?")
    tests = [f'pm.test("status {expected}", () => pm.response.to.have.status({expected}));']
    if expected >= 400:
        tests.append('pm.test("error format", () => { const e = pm.response.json(); '
                     'pm.expect(e).to.have.keys("errorCode","message","timestamp"); });')
    elif expected != 204:
        tests.append('pm.test("json", () => pm.response.to.be.json);')
    req = {"method": method, "header": [{"key": "Content-Type", "value": "application/json"}] if body is not None else [],
           "url": {"raw": url, "host": ["{{baseUrl}}"], "path": [s for s in p.split("/") if s],
                   **({"query": [{"key": k, "value": v} for k, v in (x.split("=") for x in q.split("&"))]} if q else {})}}
    if body is not None:
        req["body"] = {"mode": "raw", "raw": json.dumps(body, ensure_ascii=False, indent=2),
                       "options": {"raw": {"language": "json"}}}
    items.append({"name": name, "request": req,
                  "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": tests}}]})
coll = {"info": {"name": "Task Service", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
        "variable": [{"key": "baseUrl", "value": "http://127.0.0.1:8018"}], "item": items}
json.dump(coll, open("task-service.postman_collection.json", "w"), ensure_ascii=False, indent=2)
print(len(items), "requests")
