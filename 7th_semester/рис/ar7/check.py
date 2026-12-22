"""Сценарий проверки API библиотеки."""
import json
import warnings
warnings.filterwarnings("ignore")
from fastapi.testclient import TestClient
from library import app

c = TestClient(app)


def show(label, r, body=True):
    b = ""
    if body and r.content:
        b = json.dumps(r.json(), ensure_ascii=False)
        b = b if len(b) <= 78 else b[:75] + "..."
    print(f"{label:36} {r.status_code}  {b}")
    return r


data = [("Мастер и Маргарита", "Булгаков", "9785170000011", 1967), ("Белая гвардия", "Булгаков", "9785170000028", 1925),
        ("Война и мир", "Толстой", "9785170000035", 1869), ("Анна Каренина", "Толстой", "9785170000042", 1877),
        ("Идиот", "Достоевский", "9785170000059", 1869)]
for t, a, i, y in data:
    c.post("/books", json={"title": t, "author": a, "isbn": i, "year": y})
show("POST /readers", c.post("/readers", json={"name": "Иван", "email": "ivan@example.com", "phone": "+79990001122"}))
show("POST /books (дубль ISBN)", c.post("/books", json={"title": "x", "author": "y", "isbn": "9785170000011", "year": 2000}))
r = c.get("/books", params={"author": "булгаков", "sort": "-year", "size": 1})
print(f"{'GET /books?author=булгаков&sort=-year&size=1':36}\n{'':36} {r.status_code}  total={r.json()['total']}, items={[b['title'] for b in r.json()['items']]}, "
      f"links={list(r.json()['_links'])}")
r = show("GET /books/1", c.get("/books/1"))
tag = r.headers["etag"]
show("GET /books/1 If-None-Match", c.get("/books/1", headers={"If-None-Match": tag}), body=False)
show("GET /books/99", c.get("/books/99"))
k = {"Idempotency-Key": "loan-7f3a"}
show("POST /loans Idempotency-Key", c.post("/loans", json={"bookId": 1, "readerId": 1}, headers=k))
show("POST /loans повтор с тем же ключом", c.post("/loans", json={"bookId": 1, "readerId": 1}, headers=k))
show("POST /loans без ключа (книга выдана)", c.post("/loans", json={"bookId": 1, "readerId": 1}))
show("DELETE /books/1 (книга на руках)", c.delete("/books/1"))
show("PUT /loans/1/return", c.put("/loans/1/return"))
show("PUT /loans/1/return повтор", c.put("/loans/1/return"))
show("PUT /books/1 If-Match устаревший", c.put("/books/1", json={"title": "М и М", "author": "Булгаков",
     "isbn": "9785170000011", "year": 1967}, headers={"If-Match": '"0000"'}))
show("DELETE /books/5", c.delete("/books/5"), body=False)
show("DELETE /books/5 повтор", c.delete("/books/5"), body=False)
r = c.post("/readers", json={"name": "", "email": "not-mail", "phone": "12"})
print(f"{'POST /readers (ошибки валидации)':36} {r.status_code}  {r.headers['content-type']}")
print(json.dumps(r.json(), ensure_ascii=False, indent=2))
