"""Проверка спецификаций, которые flasgger генерирует для примеров, валидатором Swagger 2.0."""
import httpx
from openapi_spec_validator import OpenAPIV2SpecValidator

for name, port in [("пример 1", 5001), ("пример 1, исправленный", 5004), ("пример 2", 5002),
                   ("пример 2, исправленный", 5005), ("пример 3", 5003)]:
    try:
        spec = httpx.get(f"http://127.0.0.1:{port}/apispec_1.json", timeout=5).json()
    except httpx.HTTPError:
        print(f"{name:24} сервис не запущен")
        continue
    ops = sum(len(v) for v in spec.get("paths", {}).values())
    errors = list(OpenAPIV2SpecValidator(spec).iter_errors())
    print(f"{name:24} операций: {ops}  " + ("валидна" if not errors else f"ошибок: {len(errors)}: {errors[0].message[:70]}"))
