"""REST API библиотеки: книги, читатели, выдачи. Ошибки по RFC 7807 (application/problem+json)."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field

app = FastAPI(title="Library API", version="1.0")
books, readers, loans, idem = {}, {}, {}, {}
seq = {"books": 0, "readers": 0, "loans": 0}


class Problem(Exception):
    def __init__(self, status, title, detail, type_, **ext):
        self.status, self.title, self.detail, self.type, self.ext = status, title, detail, type_, ext


@app.exception_handler(Problem)
def problem_handler(request: Request, p: Problem):
    body = {"type": f"https://api.library.example/problems/{p.type}", "title": p.title, "status": p.status,
            "detail": p.detail, "instance": str(request.url.path), **p.ext}
    return JSONResponse(body, p.status, media_type="application/problem+json")


@app.exception_handler(RequestValidationError)
def validation_handler(request: Request, e: RequestValidationError):
    errors = [{"field": ".".join(map(str, x["loc"][1:])), "message": x["msg"]} for x in e.errors()]
    return problem_handler(request, Problem(422, "Ошибка валидации", "Тело запроса содержит недопустимые значения",
                                            "validation-error", errors=errors))


class BookIn(BaseModel):
    title: str = Field(min_length=1)
    author: str = Field(min_length=1)
    isbn: str = Field(pattern=r"^97[89]\d{10}$")
    year: int = Field(ge=1450, le=2100)


class ReaderIn(BaseModel):
    name: str = Field(min_length=1)
    email: EmailStr
    phone: str = Field(pattern=r"^\+?\d{10,15}$")


class LoanIn(BaseModel):
    bookId: int
    readerId: int
    days: int = Field(14, ge=1, le=60)


def etag(obj):
    return '"' + hashlib.md5(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:12] + '"'


def get_or_404(store, name, id_):
    if id_ not in store:
        raise Problem(404, "Ресурс не найден", f"{name} с id={id_} не существует", "not-found")
    return store[id_]


def page(items, page_, size, sort, base):
    if sort:
        field, desc = sort.lstrip("-"), sort.startswith("-")
        items = sorted(items, key=lambda x: x.get(field) or 0, reverse=desc)
    total = len(items)
    chunk = items[(page_ - 1) * size: page_ * size]
    last = max(1, -(-total // size))
    links = {"self": f"{base}?page={page_}&size={size}", "first": f"{base}?page=1&size={size}",
             "last": f"{base}?page={last}&size={size}"}
    if page_ < last:
        links["next"] = f"{base}?page={page_ + 1}&size={size}"
    if page_ > 1:
        links["prev"] = f"{base}?page={page_ - 1}&size={size}"
    return {"items": chunk, "page": page_, "size": size, "total": total, "_links": links}


# ---------- книги ----------
@app.get("/books")
def list_books(page_: int = Query(1, alias="page", ge=1), size: int = Query(20, ge=1, le=100),
               sort: str | None = Query(None, pattern=r"^-?(title|author|year)$"),
               author: str | None = None, year: int | None = None, available: bool | None = None,
               q: str | None = None):
    items = [b for b in books.values()
             if (author is None or author.lower() in b["author"].lower())
             and (year is None or b["year"] == year) and (available is None or b["available"] == available)
             and (q is None or q.lower() in (b["title"] + b["author"]).lower())]
    return page(items, page_, size, sort, "/books")


@app.post("/books", status_code=201)
def create_book(b: BookIn, response: Response):
    if any(x["isbn"] == b.isbn for x in books.values()):
        raise Problem(409, "Конфликт", f"книга с ISBN {b.isbn} уже есть", "duplicate-isbn")
    seq["books"] += 1
    book = {"id": seq["books"], **b.model_dump(), "available": True}
    books[book["id"]] = book
    response.headers["Location"] = f"/books/{book['id']}"
    return book


@app.get("/books/{id_}")
def get_book(id_: int, response: Response, if_none_match: str | None = Header(None)):
    b = get_or_404(books, "Книга", id_)
    tag = etag(b)
    if if_none_match == tag:
        return Response(status_code=304)
    response.headers["ETag"] = tag
    return b


@app.put("/books/{id_}")
def replace_book(id_: int, b: BookIn, response: Response, if_match: str | None = Header(None)):
    cur = get_or_404(books, "Книга", id_)
    if if_match and if_match != etag(cur):
        raise Problem(412, "Версия устарела", "книга изменена другим запросом, перечитайте её", "precondition-failed")
    books[id_] = {**cur, **b.model_dump()}
    response.headers["ETag"] = etag(books[id_])
    return books[id_]


@app.delete("/books/{id_}", status_code=204)
def delete_book(id_: int):
    if any(l["bookId"] == id_ and l["returnedAt"] is None for l in loans.values()):
        raise Problem(409, "Конфликт", "книга выдана и не возвращена", "book-on-loan")
    books.pop(id_, None)


# ---------- читатели ----------
@app.post("/readers", status_code=201)
def create_reader(r: ReaderIn, response: Response):
    seq["readers"] += 1
    reader = {"id": seq["readers"], **r.model_dump()}
    readers[reader["id"]] = reader
    response.headers["Location"] = f"/readers/{reader['id']}"
    return reader


@app.get("/readers/{id_}")
def get_reader(id_: int):
    return get_or_404(readers, "Читатель", id_)


@app.get("/readers/{id_}/loans")
def reader_loans(id_: int, active: bool | None = None):
    get_or_404(readers, "Читатель", id_)
    return [l for l in loans.values() if l["readerId"] == id_ and (active is None or (l["returnedAt"] is None) == active)]


# ---------- выдачи ----------
@app.post("/loans", status_code=201)
def create_loan(l: LoanIn, response: Response, idempotency_key: str | None = Header(None)):
    if idempotency_key and idempotency_key in idem:
        response.status_code = 200
        response.headers["Location"] = f"/loans/{idem[idempotency_key]}"
        return loans[idem[idempotency_key]]
    book = get_or_404(books, "Книга", l.bookId)
    get_or_404(readers, "Читатель", l.readerId)
    if not book["available"]:
        raise Problem(409, "Книга недоступна", f"книга {l.bookId} уже выдана", "book-not-available")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    seq["loans"] += 1
    loan = {"id": seq["loans"], "bookId": l.bookId, "readerId": l.readerId, "issuedAt": now.isoformat(),
            "dueAt": (now + timedelta(days=l.days)).isoformat(), "returnedAt": None}
    loans[loan["id"]] = loan
    book["available"] = False
    if idempotency_key:
        idem[idempotency_key] = loan["id"]
    response.headers["Location"] = f"/loans/{loan['id']}"
    return loan


@app.put("/loans/{id_}/return")
def return_loan(id_: int):
    loan = get_or_404(loans, "Выдача", id_)
    if loan["returnedAt"] is None:                       # повторный возврат ничего не меняет
        loan["returnedAt"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        books[loan["bookId"]]["available"] = True
    return loan
