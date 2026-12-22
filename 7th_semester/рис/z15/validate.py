"""Проверка OpenAPI-контракта интеграций OMS: python validate.py oms-integrations.openapi.yaml"""
import sys

import yaml
from openapi_spec_validator import validate

d = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
validate(d)
print("OpenAPI 3.0.3: спецификация валидна")
print("операций:", sum(len(v) for v in d["paths"].values()), "| схем:", len(d["components"]["schemas"]))
for p, v in d["paths"].items():
    for m, o in v.items():
        print(f"  {m.upper():6} {p:32} {o['summary']}")
