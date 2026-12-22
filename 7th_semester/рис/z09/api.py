"""Учебный REST API заказов: уровень 3 по Ричардсону, правильные коды и идемпотентность."""
import uuid
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

app = FastAPI()
orders: dict[str, dict] = {}
payments_by_key: dict[str, dict] = {}
hits: dict[str, int] = {}
TOKENS = {"t-admin": "admin", "t-user": "user"}


class OrderIn(BaseModel):
    id: str | None = None
    amount: int = Field(gt=0)


def links(o):
    l = {"self": f"/orders/{o['id']}", "customer": "/customers/456"}
    if o["status"] == "new":
        l["cancel"] = f"/orders/{o['id']}/cancel"
    return {**o, "_links": l}


def auth(token, need=None):
    if token is None:
        raise HTTPException(401, "нужен токен", headers={"WWW-Authenticate": "Bearer"})
    role = TOKENS.get(token.removeprefix("Bearer "))
    if role is None:
        raise HTTPException(401, "токен недействителен")
    if need and role != need:
        raise HTTPException(403, "недостаточно прав")


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    key = request.headers.get("authorization", "anon")
    hits[key] = hits.get(key, 0) + 1
    if request.url.path == "/orders" and request.method == "GET" and hits[key] > 5:
        return JSONResponse({"detail": "лимит 5 запросов"}, 429, headers={"Retry-After": "60"})
    return await call_next(request)


@app.post("/sessions")
def login(body: dict):
    if body.get("password") != "secret":
        raise HTTPException(401, "неверный логин или пароль")
    return {"token": "t-user"}


@app.get("/orders")
def list_orders(customerId: str | None = None, q: str | None = None):
    return list(map(links, orders.values()))


@app.get("/orders/{oid}")
def get_order(oid: str):
    if oid not in orders:
        raise HTTPException(404, "заказ не найден")
    return links(orders[oid])


@app.post("/orders", status_code=201)
def create_order(o: OrderIn, response: Response, authorization: str | None = Header(None)):
    auth(authorization)
    oid = o.id or uuid.uuid4().hex[:6]
    if oid in orders:
        raise HTTPException(409, "заказ уже существует")
    orders[oid] = {"id": oid, "amount": o.amount, "status": "new"}
    response.headers["Location"] = f"/orders/{oid}"
    return links(orders[oid])


@app.put("/orders/{oid}")
def put_order(oid: str, o: OrderIn):
    orders[oid] = {"id": oid, "amount": o.amount, "status": orders.get(oid, {}).get("status", "new")}
    return links(orders[oid])


@app.patch("/orders/{oid}")
def patch_order(oid: str, body: dict):
    o = orders[oid]
    if "amountDelta" in body:                    # относительное изменение: не идемпотентно
        o["amount"] += body["amountDelta"]
    if "amount" in body:                         # абсолютное значение: идемпотентно
        o["amount"] = body["amount"]
    return links(o)


@app.delete("/orders/{oid}", status_code=204)
def delete_order(oid: str, authorization: str | None = Header(None)):
    auth(authorization, need="admin")
    orders.pop(oid, None)                        # повторное удаление тоже 204: состояние то же


@app.post("/orders/{oid}/cancel")
def cancel(oid: str):
    o = orders[oid]
    if o["status"] == "paid":
        raise HTTPException(422, "нельзя отменить оплаченный заказ")
    o["status"] = "cancelled"
    return links(o)


@app.post("/payments", status_code=201)
def pay(body: dict, response: Response, idempotency_key: str = Header(...)):
    if idempotency_key in payments_by_key:       # повтор с тем же ключом возвращает сохранённый результат
        response.status_code = 200
        return payments_by_key[idempotency_key]
    p = {"paymentId": uuid.uuid4().hex[:8], "orderId": body["orderId"], "amount": body["amount"]}
    orders[body["orderId"]]["status"] = "paid"
    payments_by_key[idempotency_key] = p
    return p


@app.post("/reports", status_code=202)
def report(response: Response):
    response.headers["Location"] = "/reports/jobs/1"
    return {"job": "/reports/jobs/1", "status": "queued"}


@app.get("/boom")
def boom():
    raise RuntimeError("сбой")
