"""Выравнивание вывода curl_cases.sh: метка, код и краткое содержание ответа."""
import json
import sys

for line in sys.stdin:
    parts = line.rstrip("\n").split("\t")
    if len(parts) < 3:
        print(line.rstrip())
        continue
    label, code, body = parts[0], parts[1], "\t".join(parts[2:])
    try:
        d = json.loads(body)
        if "errors" in d:
            body = "; ".join(f"{e['field']}: {e['message']}" for e in d["errors"])
        elif "items" in d:
            body = f"total={d['total']}, " + ", ".join(f"{i['year']} {i['title']}" for i in d["items"][:3]) + (" …" if d["items"] else "")
        elif "id" in d:
            body = f"id={d['id']}, {d['title']}, {d['year']}, genre={d['genre']}"
    except ValueError:
        pass
    print(f"  {label:<21} {code}  {body[:80]}")
