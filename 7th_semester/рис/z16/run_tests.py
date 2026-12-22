"""Позитивные, негативные и деструктивные тесты сервиса «Библиотека» (задание 16-1).

Запуск: python run_tests.py [базовый URL]; результаты печатаются таблицей и пишутся в results.json.
Каждый тест проверяет код состояния, тело ответа, заголовки, состояние системы (где применимо) и время ответа.
"""
import concurrent.futures as cf
import json
import statistics
import sys
import time

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8016"
c = httpx.Client(base_url=BASE, timeout=10)
LIMIT_MS = 200
results, times = [], []
FIELDS = {"id", "title", "author", "isbn", "year", "genre"}


def call(method, path, **kw):
    t0 = time.perf_counter()
    r = c.request(method, path, **kw)
    ms = (time.perf_counter() - t0) * 1000
    times.append(ms)
    return r, ms


def case(cid, cat, title, expect, method, path, check=None, **kw):
    global c
    try:
        r, ms = call(method, path, **kw)
    except httpx.TransportError as e:
        c = httpx.Client(base_url=BASE, timeout=10)
        results.append({"id": cid, "cat": cat, "title": title, "method": method, "path": path[:60], "status": "обрыв",
                        "expect": expect, "ms": None, "ok": False, "problems": [f"соединение разорвано: {e}"]})
        return None
    problems = []
    if r.status_code != expect:
        problems.append(f"код {r.status_code}, ожидался {expect}")
    if "server" in r.headers or "x-powered-by" in r.headers:
        problems.append("заголовок раскрывает сервер")
    if r.headers.get("x-content-type-options") != "nosniff":
        problems.append("нет X-Content-Type-Options")
    if r.status_code >= 400 and r.status_code != 405 and r.headers.get("content-type") != "application/problem+json":
        problems.append("ошибка не в формате problem+json")
    if ms > LIMIT_MS:
        problems.append(f"ответ {ms:.0f} мс > {LIMIT_MS} мс")
    if check and not problems:
        try:
            msg = check(r)
            if msg:
                problems.append(msg)
        except Exception as e:  # noqa: BLE001 – любая ошибка проверки означает провал теста
            problems.append(f"проверка тела: {e!r}")
    results.append({"id": cid, "cat": cat, "title": title, "method": method, "path": path[:60],
                    "status": r.status_code, "expect": expect, "ms": round(ms, 1), "ok": not problems,
                    "problems": problems})
    return r


def book(**over):
    b = {"title": "Тестовая книга", "author": "Автор А.А.", "isbn": "978-5-17-000000-1", "year": 2000}
    b.update(over)
    return b


def schema_ok(item):
    assert set(item) == FIELDS, f"поля {sorted(item)}"
    assert isinstance(item["id"], int) and isinstance(item["year"], int)
    assert all(item[k] for k in ("title", "author", "isbn")), "пустые обязательные поля"


def list_ok(r, n=None):
    d = r.json()
    assert set(d) == {"items", "total", "page", "limit"}
    for it in d["items"]:
        schema_ok(it)
    if n is not None:
        assert len(d["items"]) == n, f"записей {len(d['items'])}, ожидалось {n}"
    return d


# ---------- 1 Позитивные тесты, путь по умолчанию ----------
P = "1 Позитивные"
case("1.1", P, "GET /books, page=1, limit=10 (задание 1.1, тест 1)", 200, "GET", "/books?page=1&limit=10",
     lambda r: None if list_ok(r, 10)["total"] == 12 else "total ≠ 12")
case("1.2", P, "GET /books/1", 200, "GET", "/books/1",
     lambda r: (schema_ok(r.json()), None if r.json()["title"] == "Война и мир" else "не та книга")[1])
before = c.get("/books?limit=100").json()
r = case("1.3", P, "POST минимальные данные (задание 2.1, тест 1)", 201, "POST", "/books",
         lambda r: None if r.headers.get("location") == f"/books/{r.json()['id']}" else "нет Location",
         json={"title": "Война и мир", "author": "Толстой Л.Н.", "isbn": "978-5-699-12014-7", "year": 1869})
id_min = r.json()["id"]
case("1.4", P, "GET по Location: книга сохранена", 200, "GET", f"/books/{id_min}",
     lambda r: None if r.json()["isbn"] == "978-5-699-12014-7" and r.json()["genre"] is None else "данные не совпали")
r = case("1.5", P, "POST все поля (задание 2.1, тест 2)", 201, "POST", "/books",
         lambda r: None if r.json()["genre"] == "Роман" else "genre не сохранён",
         json={"title": "Преступление и наказание", "author": "Достоевский Ф.М.", "isbn": "978-5-17-090084-9",
               "year": 1866, "genre": "Роман"})
id_full = r.json()["id"]
case("1.6", P, "PUT /books/{id}: изменить год", 200, "PUT", f"/books/{id_full}",
     lambda r: None if c.get(f"/books/{id_full}").json()["year"] == 1867 else "изменение не сохранено",
     json={"title": "Преступление и наказание", "author": "Достоевский Ф.М.", "isbn": "978-5-17-090084-9",
           "year": 1867, "genre": "Роман"})
case("1.7", P, "DELETE /books/{id}, затем GET даёт 404", 204, "DELETE", f"/books/{id_min}",
     lambda r: None if c.get(f"/books/{id_min}").status_code == 404 else "книга не удалена")
case("1.8", P, "Повторный GET не меняет состояние", 200, "GET", "/books?limit=100",
     lambda r: None if r.json() == c.get("/books?limit=100").json() else "ответы различаются")

# ---------- 2 Позитивные тесты с необязательными параметрами ----------
O = "2 Необязательные параметры"
case("2.1", O, "Фильтр author=Толстой (задание 1.1, тест 2)", 200, "GET", "/books?author=Толстой",
     lambda r: None if (d := list_ok(r))["total"] == 3 and all("Толстой" in i["author"] for i in d["items"]) else "фильтр неверен")
case("2.2", O, "Сортировка sort=year, order=desc (задание 1.1, тест 3)", 200, "GET", "/books?sort=year&order=desc&limit=100",
     lambda r: None if (y := [i["year"] for i in list_ok(r)["items"]]) == sorted(y, reverse=True) else "не отсортировано")
case("2.3", O, "Сортировка sort=title, order=asc", 200, "GET", "/books?sort=title&order=asc&limit=100",
     lambda r: None if (t := [i["title"] for i in list_ok(r)["items"]]) == sorted(t) else "не отсортировано")
case("2.4", O, "Пагинация page=2, limit=5: пропуск 5 записей", 200, "GET", "/books?page=2&limit=5&sort=id",
     lambda r: None if [i["id"] for i in list_ok(r, 5)["items"]] == [6, 7, 8, 9, 10] else "не та страница")
case("2.5", O, "Комбинация: author + sort + order + limit", 200, "GET", "/books?author=Пушкин&sort=year&order=desc&limit=1",
     lambda r: None if list_ok(r, 1)["items"][0]["title"] == "Капитанская дочка" else "неверная комбинация")

# ---------- 3 Негативные тесты, валидный ввод ----------
V = "3 Негативные, валидный ввод"
case("3.1", V, "GET несуществующей книги", 404, "GET", "/books/9999")
case("3.2", V, "PUT несуществующей книги", 404, "PUT", "/books/9999", json=book())
case("3.3", V, "DELETE уже удалённой книги", 404, "DELETE", f"/books/{id_min}")
case("3.4", V, "Фильтр без совпадений", 200, "GET", "/books?author=Неизвестный", lambda r: None if list_ok(r, 0)["total"] == 0 else "есть записи")
case("3.5", V, "Страница за пределами данных", 200, "GET", "/books?page=100", lambda r: list_ok(r, 0) and None)
case("3.6", V, "POST с уже существующим ISBN", 409, "POST", "/books", json=book(isbn="978-5-17-090084-9"))

# ---------- 4 Негативные тесты, неверный ввод ----------
N = "4 Негативные, неверный ввод"
err_fields = lambda *f: (lambda r: None if {e["field"] for e in r.json()["errors"]} >= set(f) else f"нет ошибки по {f}")
case("4.1", N, "page=-1, limit=1000 (задание 1.2, тест 1)", 400, "GET", "/books?page=-1&limit=1000", err_fields("page", "limit"))
case("4.2", N, "sort=invalid_field (задание 1.2, тест 2)", 400, "GET", "/books?sort=invalid_field", err_fields("sort"))
case("4.3", N, "author=' OR 1=1-- (задание 1.2, тест 3)", 400, "GET", "/books?author=' OR 1=1--")
case("4.3б", N, "author=' OR 1=1--: инъекция не выполнена", 200, "GET", "/books?author=' OR 1=1--",
     lambda r: None if list_ok(r, 0)["total"] == 0 else "вернулись все записи: инъекция сработала")
case("4.4", N, "POST без title (задание 2.2, тест 1)", 400, "POST", "/books",
     err_fields("title"), json={"author": "Толстой Л.Н.", "isbn": "978-5-699-12014-7", "year": 1869})
case("4.5", N, "POST isbn=invalid-isbn (задание 2.2, тест 2)", 400, "POST", "/books", err_fields("isbn"), json=book(isbn="invalid-isbn"))
case("4.6", N, "POST year=1000 (задание 2.2, тест 3)", 400, "POST", "/books", err_fields("year"), json=book(year=1000))
case("4.7", N, "POST XSS в title (задание 2.2, тест 4)", 400, "POST", "/books", err_fields("title"),
     json=book(title="<script>alert('xss')</script>"))
case("4.8", N, "POST year в будущем (2100)", 400, "POST", "/books", err_fields("year"), json=book(year=2100))
case("4.9", N, "POST author длиной 101 символ", 400, "POST", "/books", err_fields("author"), json=book(author="А" * 101))
case("4.10", N, "POST с лишним полем price", 400, "POST", "/books", err_fields("price"), json=book(price=100))
case("4.11", N, "GET /books/abc: id не число", 400, "GET", "/books/abc")
case("4.12", N, "Неподдерживаемый метод PATCH", 405, "PATCH", "/books/1", json={"year": 1870})

# ---------- 5 Деструктивные тесты ----------
D = "5 Деструктивные"
case("5.1", D, "Синтаксически неверный JSON", 400, "POST", "/books", content=b'{"title": ', headers={"Content-Type": "application/json"})
case("5.2", D, "Content-Type: text/plain", 415, "POST", "/books", content=json.dumps(book()).encode(), headers={"Content-Type": "text/plain"})
case("5.3", D, "Пустой объект {}", 400, "POST", "/books", err_fields("title", "author", "isbn", "year"), json={})
case("5.4", D, "Пустое тело", 400, "POST", "/books", content=b"", headers={"Content-Type": "application/json"})
case("5.5", D, "Массив вместо объекта", 400, "POST", "/books", json=[book()])
case("5.6", D, "null в обязательном поле", 400, "POST", "/books", err_fields("title"), json=book(title=None))
case("5.7", D, "Тело 200 КБ", 413, "POST", "/books", json=book(genre="x" * 200_000))
case("5.8", D, "title из 10 000 символов", 400, "POST", "/books", err_fields("title"), json=book(title="Я" * 10_000))
case("5.9", D, "id из 1000 цифр в пути", 404, "GET", "/books/" + "9" * 1000)
case("5.10", D, "Граница: year=1450 допустим", 201, "POST", "/books", json=book(isbn="978-0-00-000145-0", year=1450))
case("5.11", D, "Граница: year=1449 отклонён", 400, "POST", "/books", json=book(isbn="978-0-00-000144-9", year=1449))
case("5.12", D, "Граница: title из 255 символов допустим", 201, "POST", "/books", json=book(isbn="978-0-00-000255-0", title="Т" * 255))
case("5.13", D, "Граница: title из 256 символов отклонён", 400, "POST", "/books", json=book(isbn="978-0-00-000256-0", title="Т" * 256))
case("5.14", D, "Юникод и эмодзи в title", 201, "POST", "/books",
     lambda r: None if c.get(r.headers["location"]).json()["title"] == "Ёжик 🦔 «Тест»" else "искажён",
     json=book(isbn="978-0-00-000999-9", title="Ёжик 🦔 «Тест»"))
case("5.15", D, "Пробелы вместо title", 400, "POST", "/books", err_fields("title"), json=book(isbn="978-0-00-000777-7", title="   "))


def parallel(cid, title, jobs, check):
    with cf.ThreadPoolExecutor(20) as ex:
        codes = list(ex.map(lambda j: httpx.request(j[0], BASE + j[1], json=j[2], timeout=10).status_code, jobs))
    msg = check(codes)
    results.append({"id": cid, "cat": D, "title": title, "method": "×20", "path": "", "status": "/".join(map(str, sorted(set(codes)))),
                    "expect": "", "ms": None, "ok": msg is None, "problems": [msg] if msg else []})


dup = book(isbn="978-0-00-000555-5")
parallel("5.16", "20 одновременных POST с одним ISBN", [("POST", "/books", dup)] * 20,
         lambda codes: None if codes.count(201) == 1 and codes.count(409) == 19 else f"коды {codes}")
target = c.post("/books", json=book(isbn="978-0-00-000666-6")).json()["id"]
jobs = [("PUT", f"/books/{target}", book(isbn="978-0-00-000666-6", year=1900 + i)) if i % 2 else ("DELETE", f"/books/{target}", None)
        for i in range(20)]
parallel("5.17", "10 PUT и 10 DELETE одной книги одновременно", jobs,
         lambda codes: None if 500 not in codes and c.get(f"/books/{target}").status_code in (200, 404) else f"коды {codes}")

# ---------- Производительность ----------
lat = []
for _ in range(500):
    lat.append(call("GET", "/books?author=Толстой&sort=year")[1])
lat.sort()
perf = {"n": 500, "p50": round(statistics.median(lat), 1), "p95": round(lat[int(0.95 * len(lat)) - 1], 1), "max": round(lat[-1], 1)}

ok = sum(r["ok"] for r in results)
for r in results:
    mark = "PASS" if r["ok"] else "FAIL"
    print(f"{r['id']:5} {mark}  {str(r['status']):>7}  {r['title'][:58]}" + ("" if r["ok"] else "  <- " + "; ".join(r["problems"])))
print(f"\nИтого: {ok} из {len(results)} тестов пройдено")
print(f"Производительность: {perf['n']} запросов GET /books?author=…&sort=…: p50 {perf['p50']} мс, p95 {perf['p95']} мс, max {perf['max']} мс")
json.dump({"results": results, "perf": perf}, open(sys.argv[2] if len(sys.argv) > 2 else "results.json", "w"), ensure_ascii=False, indent=1)
