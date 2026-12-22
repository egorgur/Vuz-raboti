"""Проверка library-openapi.yaml и .json валидатором openapi-spec-validator и сводка по операциям."""
import json
import yaml
from openapi_spec_validator import validate

y = yaml.safe_load(open("library-openapi.yaml", encoding="utf-8"))
j = json.load(open("library-openapi.json", encoding="utf-8"))
for name, d in (("library-openapi.yaml", y), ("library-openapi.json", j)):
    validate(d)
    print(f"{name}: OpenAPI {d['openapi']} – valid")
print("YAML и JSON совпадают:", y == j)
print()
for path, item in y["paths"].items():
    for m, op in item.items():
        if m == "parameters":
            continue
        print(f"{m.upper():<7}{path:<14}{op['summary']:<26} ответы: {', '.join(op['responses'])}")
print()
print("схемы:", ", ".join(y["components"]["schemas"]))
print("общие ответы:", ", ".join(y["components"]["responses"]))
print("общие параметры:", ", ".join(y["components"]["parameters"]))
