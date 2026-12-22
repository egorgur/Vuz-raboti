"""Mock-сервер по OpenAPI-спецификации (по образцу Stoplight Prism, статический режим).

Для запроса находит операцию в спецификации, проверяет параметры и тело по схемам
(ошибка -> 400 по схеме Error) и возвращает пример первого успешного ответа.
Заголовок `Prefer: code=404` выбирает пример другого кода ответа.
"""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import yaml
from jsonschema import Draft4Validator

SPEC_FILE = sys.argv[1] if len(sys.argv) > 1 else "library-openapi.yaml"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
SPEC = yaml.safe_load(open(SPEC_FILE, encoding="utf-8"))
BASE = urlparse(SPEC["servers"][0]["url"]).path.rstrip("/")  # /api


def resolve(node):
    """Раскрыть $ref (рекурсивно) и allOf, чтобы получить обычную JSON Schema."""
    if isinstance(node, dict):
        if "$ref" in node:
            target = SPEC
            for part in node["$ref"].lstrip("#/").split("/"):
                target = target[part]
            return resolve(target)
        if "allOf" in node:
            merged = {"type": "object", "properties": {}, "required": []}
            for sub in map(resolve, node["allOf"]):
                merged["properties"].update(sub.get("properties", {}))
                merged["required"] += sub.get("required", [])
            return merged
        return {k: resolve(v) for k, v in node.items() if k not in ("example", "readOnly")}
    if isinstance(node, list):
        return [resolve(x) for x in node]
    return node


ROUTES = []
for path, item in SPEC["paths"].items():
    regex = "^" + BASE + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", path) + "$"
    common = item.get("parameters", [])
    for method, op in item.items():
        if method == "parameters":
            continue
        ROUTES.append((method.upper(), re.compile(regex), path, op, common + op.get("parameters", [])))


def convert(value, schema):
    if schema.get("type") == "integer":
        return int(value)  # ValueError -> 400
    return value


def example_for(op, code):
    resp = op["responses"].get(code)
    if resp is None:
        return None, None
    resp = SPEC["components"]["responses"][resp["$ref"].split("/")[-1]] if "$ref" in resp else resp
    content = resp.get("content", {}).get("application/json")
    return code, (content or {}).get("example")


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body=None, extra=None):
        data = b"" if body is None else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(int(code))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Expose-Headers", "Location")
        if body is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send(204)

    def handle_any(self):
        url = urlparse(self.path)
        if url.path == "/library-openapi.yaml":
            data = open(SPEC_FILE, "rb").read()
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Content-Type", "application/yaml")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        for method, regex, path, op, params in ROUTES:
            m = regex.match(url.path)
            if not m or method != self.command:
                continue
            errors = []
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            for p in map(resolve, params):
                src = m.groupdict() if p["in"] == "path" else query if p["in"] == "query" else {}
                if p["name"] not in src:
                    if p.get("required"):
                        errors.append(f"{p['name']}: required")
                    continue
                try:
                    val = convert(src[p["name"]], p["schema"])
                    errors += [f"{p['name']}: {e.message}" for e in Draft4Validator(p["schema"]).iter_errors(val)]
                except ValueError:
                    errors.append(f"{p['name']}: must be {p['schema']['type']}")
            if "requestBody" in op:
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(length) or b"null")
                except json.JSONDecodeError:
                    body, errors = None, errors + ["body: invalid JSON"]
                schema = resolve(op["requestBody"]["content"]["application/json"]["schema"])
                if body is None and op["requestBody"].get("required"):
                    errors.append("body: required")
                elif body is not None:
                    errors += [f"body{'.' + '.'.join(map(str, e.path)) if e.path else ''}: {e.message}"
                               for e in Draft4Validator(schema).iter_errors(body)]
            if errors:
                self.send(400, {"code": 400, "message": "; ".join(errors)})
                return
            prefer = re.search(r"code=(\d{3})", self.headers.get("Prefer", ""))
            code = prefer.group(1) if prefer else next(c for c in op["responses"] if c.startswith("2"))
            code, example = example_for(op, code)
            if code is None:
                self.send(500, {"code": 500, "message": "response code not described in spec"})
                return
            extra = {}
            hdrs = op["responses"][code].get("headers", {}) if "$ref" not in op["responses"][code] else {}
            for name, h in hdrs.items():
                extra[name] = str(h.get("example", ""))
            self.send(code, example, extra)
            return
        self.send(404, {"code": 404, "message": f"no route {self.command} {url.path}"})

    do_GET = do_POST = do_PUT = do_DELETE = handle_any

    def log_message(self, fmt, *args):
        sys.stderr.write("mock: " + (fmt % args) + "\n")


if __name__ == "__main__":
    print(f"Mock {SPEC['info']['title']} on http://localhost:{PORT}{BASE}, {len(ROUTES)} operations", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
