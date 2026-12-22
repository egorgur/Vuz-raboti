"""Проверка кодов ответа и идемпотентности на api.py."""
from fastapi.testclient import TestClient
import api
from api import app, orders

c = TestClient(app, raise_server_exceptions=False)
U, A = {"Authorization": "Bearer t-user"}, {"Authorization": "Bearer t-admin"}


def show(label, r):
    body = r.text if len(r.text) < 70 else r.text[:67] + "..."
    print(f"{label:44} {r.status_code}  {body}")


print("== Коды ответов")
show("POST /sessions (верный пароль)", c.post("/sessions", json={"login": "ivan", "password": "secret"}))
show("POST /orders", c.post("/orders", json={"id": "123", "amount": 1500}, headers=U))
show("GET /orders/999", c.get("/orders/999"))
show("POST /orders amount=-5", c.post("/orders", json={"amount": -5}, headers=U))
show("POST /orders без токена", c.post("/orders", json={"amount": 10}))
show("DELETE /orders/123 с ролью user", c.delete("/orders/123", headers=U))
show("POST /orders повтор id=123", c.post("/orders", json={"id": "123", "amount": 1500}, headers=U))
for _ in range(5):
    c.get("/orders", headers={"Authorization": "Bearer limit"})
show("GET /orders шестой раз за минуту", c.get("/orders", headers={"Authorization": "Bearer limit"}))
show("GET /boom", c.get("/boom"))
show("POST /reports", c.post("/reports"))
c.post("/orders", json={"id": "777", "amount": 10}, headers=U)
show("DELETE /orders/777 с ролью admin", c.delete("/orders/777", headers=A))
c.post("/payments", json={"orderId": "123", "amount": 1500}, headers={"Idempotency-Key": "k0"})
show("POST /orders/123/cancel (заказ оплачен)", c.post("/orders/123/cancel"))
r = c.get("/orders/123"); print(f"{'GET /orders/123: _links оплаченного заказа':44} {r.status_code}  {r.json()['_links']}")
r = c.post("/orders", json={"id": "555", "amount": 9}, headers=U)
print(f"{'POST /orders id=555: _links нового заказа':44} {r.status_code}  {list(r.json()['_links'])}")

print("== Идемпотентность: состояние после 1-го и 2-го одинакового запроса")
def twice(label, call, state):
    call(); s1 = state(); call(); s2 = state()
    print(f"{label:44} {s1} -> {s2}  {'идемпотентен' if s1 == s2 else 'НЕ идемпотентен'}")

orders.clear(); c.post("/orders", json={"id": "1", "amount": 100}, headers=U)
twice("GET /orders/1", lambda: c.get("/orders/1"), lambda: dict(orders["1"]))
twice("POST /orders (без id)", lambda: c.post("/orders", json={"amount": 5}, headers=U), lambda: len(orders))
twice("PUT /orders/1 amount=200", lambda: c.put("/orders/1", json={"amount": 200}), lambda: orders["1"]["amount"])
twice("PATCH /orders/1 amount=300", lambda: c.patch("/orders/1", json={"amount": 300}), lambda: orders["1"]["amount"])
twice("PATCH /orders/1 amountDelta=+50", lambda: c.patch("/orders/1", json={"amountDelta": 50}), lambda: orders["1"]["amount"])
twice("DELETE /orders/1", lambda: c.delete("/orders/1", headers=A), lambda: "1" in orders)
c.post("/orders", json={"id": "2", "amount": 100}, headers=U)
twice("POST /payments Idempotency-Key: k1", lambda: c.post("/payments", json={"orderId": "2", "amount": 100}, headers={"Idempotency-Key": "k1"}),
      lambda: (len(api.payments_by_key), orders["2"]["status"]))
c.post("/orders", json={"id": "3", "amount": 100}, headers=U)
twice("POST /orders/3/cancel", lambda: c.post("/orders/3/cancel"), lambda: orders["3"]["status"])
