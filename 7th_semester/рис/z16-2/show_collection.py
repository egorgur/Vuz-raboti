"""Печатает структуру коллекции Postman: папки, запросы, число тестов, тела POST."""
import json
import sys

c = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "reqres.postman_collection.json"))
print(f"Коллекция: {c['info']['name']}   (Postman Collection v2.1)")
print(f"Переменная baseUrl = {c['variable'][0]['value']}")
print(f"Общие тесты коллекции: {sum('pm.test(' in l for l in c['event'][0]['script']['exec'])}")
for f in c['item']:
    print(f"■ {f['name']}")
    for it in f['item']:
        r = it['request']
        n = sum(l.count('pm.test(') for l in it['event'][0]['script']['exec'])
        print(f"   {r['method']:<5}{r['url']['raw']:<28} тестов: {n}")
        if 'body' in r:
            print("        тело: " + r['body']['raw'].replace('\n', '').replace('  ', ''))
