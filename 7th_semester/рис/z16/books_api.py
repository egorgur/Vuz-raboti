"""Сервис «Библиотека» по спецификации задания 16-1: GET/POST /books, GET/PUT/DELETE /books/{id}.

Запуск: uvicorn books_api:app --port 8016 --no-server-header
Ошибки возвращаются в формате RFC 7807 (application/problem+json), ошибки валидации – кодом 400.
"""
import datetime
import sqlite3
import threading

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_BODY = 64 * 1024
CURRENT_YEAR = datetime.date.today().year
SORT_FIELDS = {"id", "title", "author", "year"}

app = FastAPI(title="Библиотека", version="1.0.0")
db = sqlite3.connect(":memory:", check_same_thread=False)
db.row_factory = sqlite3.Row
lock = threading.Lock()
db.execute("""CREATE TABLE books(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, author TEXT NOT NULL,
              isbn TEXT NOT NULL UNIQUE, year INTEGER, genre TEXT)""")
SEED = [("Война и мир", "Толстой Л.Н.", "978-5-00-000001-1", 1869, "Роман"),
        ("Анна Каренина", "Толстой Л.Н.", "978-5-00-000002-2", 1878, "Роман"),
        ("Воскресение", "Толстой Л.Н.", "978-5-00-000003-3", 1899, "Роман"),
        ("Преступление и наказание", "Достоевский Ф.М.", "978-5-00-000004-4", 1866, "Роман"),
        ("Идиот", "Достоевский Ф.М.", "978-5-00-000005-5", 1869, "Роман"),
        ("Евгений Онегин", "Пушкин А.С.", "978-5-00-000006-6", 1833, "Роман в стихах"),
        ("Капитанская дочка", "Пушкин А.С.", "978-5-00-000007-7", 1836, "Повесть"),
        ("Мёртвые души", "Гоголь Н.В.", "978-5-00-000008-8", 1842, "Поэма"),
        ("Отцы и дети", "Тургенев И.С.", "978-5-00-000009-9", 1862, "Роман"),
        ("Герой нашего времени", "Лермонтов М.Ю.", "978-5-00-000010-0", 1840, "Роман"),
        ("Обломов", "Гончаров И.А.", "978-5-00-000011-1", 1859, "Роман"),
        ("Вишнёвый сад", "Чехов А.П.", "978-5-00-000012-2", 1904, "Пьеса")]
db.executemany("INSERT INTO books(title, author, isbn, year, genre) VALUES (?,?,?,?,?)", SEED)


SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}
MAX_ID = 2 ** 63 - 1                      # предел INTEGER в SQLite


def problem(status, title, detail, **ext):
    # исправление 2: заголовки безопасности и у ответов, сформированных до вызова обработчика (413, 415)
    return JSONResponse({"type": "about:blank", "title": title, "status": status, "detail": detail, **ext},
                        status_code=status, media_type="application/problem+json", headers=SECURITY_HEADERS)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method in ("POST", "PUT"):
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return problem(413, "Слишком большое тело запроса", f"не более {MAX_BODY} байт")
        if not request.headers.get("content-type", "").startswith("application/json"):
            return problem(415, "Неподдерживаемый тип содержимого", "ожидается application/json")
    try:
        response = await call_next(request)
    except Exception:  # noqa: BLE001 – исправление 3: любая непредвиденная ошибка даёт 500 в формате RFC 7807
        return problem(500, "Внутренняя ошибка", "запрос не выполнен, обратитесь к администратору")
    response.headers.update(SECURITY_HEADERS)
    return response


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, e: RequestValidationError):
    errors = [{"field": ".".join(str(p) for p in err["loc"][1:]) or err["loc"][0], "message": err["msg"]} for err in e.errors()]
    return problem(400, "Ошибка валидации", "запрос не соответствует схеме", errors=errors)


class BookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=255)
    author: str = Field(min_length=1, max_length=100)
    isbn: str = Field(pattern=r"^[0-9-]+$", min_length=10, max_length=17)
    year: int = Field(ge=1450, le=CURRENT_YEAR)
    genre: str | None = Field(None, max_length=50)

    @field_validator("title", "author", "genre")
    @classmethod
    def no_markup(cls, v):
        if v is not None and ("<" in v or ">" in v):
            raise ValueError("символы < и > недопустимы")
        if v is not None and not v.strip():
            raise ValueError("пустая строка")
        return v


def row(r):
    return dict(r)


@app.get("/books")
def list_books(request: Request):
    q = request.query_params
    allowed = {"page", "limit", "author", "sort", "order"}
    errors = [{"field": k, "message": "неизвестный параметр"} for k in q if k not in allowed]
    try:
        page, limit = int(q.get("page", 1)), int(q.get("limit", 10))
    except ValueError:
        page, limit = 0, 0
    if page < 1:
        errors.append({"field": "page", "message": "целое число ≥ 1"})
    if not 1 <= limit <= 100:
        errors.append({"field": "limit", "message": "целое число от 1 до 100"})
    sort, order = q.get("sort", "id"), q.get("order", "asc")
    if sort not in SORT_FIELDS:
        errors.append({"field": "sort", "message": f"одно из {sorted(SORT_FIELDS)}"})
    if order not in ("asc", "desc"):
        errors.append({"field": "order", "message": "asc или desc"})
    if errors:
        return problem(400, "Ошибка валидации", "недопустимые параметры запроса", errors=errors)
    where, args = "", []
    if "author" in q:
        where, args = "WHERE author LIKE ? ESCAPE '\\'", ["%" + q["author"].replace("%", "\\%").replace("_", "\\_") + "%"]
    with lock:
        total = db.execute(f"SELECT count(*) FROM books {where}", args).fetchone()[0]
        rows = db.execute(f"SELECT * FROM books {where} ORDER BY {sort} {order}, id LIMIT ? OFFSET ?",
                          args + [limit, (page - 1) * limit]).fetchall()
    return {"items": [row(r) for r in rows], "total": total, "page": page, "limit": limit}


def find(book_id: int):
    if not 1 <= book_id <= MAX_ID:        # исправление 1: id вне диапазона SQLite означает «нет такой книги»
        return None
    with lock:
        return db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()


@app.get("/books/{book_id}")
def get_book(book_id: int):
    r = find(book_id)
    return row(r) if r else problem(404, "Книга не найдена", f"нет книги с id={str(book_id)[:20]}")


@app.post("/books", status_code=201)
def create_book(b: BookIn):
    try:
        with lock:
            cur = db.execute("INSERT INTO books(title, author, isbn, year, genre) VALUES (?,?,?,?,?)",
                             (b.title, b.author, b.isbn, b.year, b.genre))
            new_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return problem(409, "Конфликт", f"книга с ISBN {b.isbn} уже есть")
    return JSONResponse({"id": new_id, **b.model_dump()}, status_code=201, headers={"Location": f"/books/{new_id}"})


@app.put("/books/{book_id}")
def update_book(book_id: int, b: BookIn):
    if not 1 <= book_id <= MAX_ID:
        return problem(404, "Книга не найдена", f"нет книги с id={book_id}")
    try:
        with lock:
            n = db.execute("UPDATE books SET title=?, author=?, isbn=?, year=?, genre=? WHERE id=?",
                           (b.title, b.author, b.isbn, b.year, b.genre, book_id)).rowcount
    except sqlite3.IntegrityError:
        return problem(409, "Конфликт", f"книга с ISBN {b.isbn} уже есть")
    return {"id": book_id, **b.model_dump()} if n else problem(404, "Книга не найдена", f"нет книги с id={book_id}")


@app.delete("/books/{book_id}", status_code=204)
def delete_book(book_id: int):
    if not 1 <= book_id <= MAX_ID:
        return problem(404, "Книга не найдена", "id вне допустимого диапазона")
    with lock:
        n = db.execute("DELETE FROM books WHERE id = ?", (book_id,)).rowcount
    return Response(status_code=204) if n else problem(404, "Книга не найдена", f"нет книги с id={book_id}")
