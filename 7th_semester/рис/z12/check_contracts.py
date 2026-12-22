"""Проверка контрактов: OpenAPI валидатором, пример события – схемой payload из AsyncAPI."""
import copy
import yaml
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate

validate(yaml.safe_load(open("grades.openapi.yaml")))
print("grades.openapi.yaml: OpenAPI 3.0.3 корректен")

spec = yaml.safe_load(open("grades.asyncapi.yaml"))
schema = spec["components"]["schemas"]["GradeSheet"]
v = Draft202012Validator(schema)
ok = {"sheetId": "VD-2026-004215", "version": 1, "discipline": "Разработка интеграционных систем",
      "term": "2026-autumn", "controlType": "exam", "closedAt": "2026-12-28T10:15:00+07:00",
      "grades": [{"studentId": "000000101", "result": "5"}, {"studentId": "000000102", "result": "неявка"}]}
print("корректное событие:", "ошибок нет" if not list(v.iter_errors(ok)) else list(v.iter_errors(ok)))
bad = copy.deepcopy(ok)
bad["version"] = 0
bad["grades"][0]["result"] = "отл"
bad["grades"][1]["studentId"] = "12345"
del bad["closedAt"]
for e in sorted(v.iter_errors(bad), key=lambda e: list(e.path)):
    print(f"  отклонено: {'/'.join(map(str, e.path)) or '(корень)'}: {e.message}")
