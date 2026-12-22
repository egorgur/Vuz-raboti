"""Выпуск тестового JWT для прототипа (в реальной системе токен выдаёт сервер авторизации OAuth 2.0)."""
import sys
import time

sys.path.insert(0, "services")
from common import jwt_encode  # noqa: E402

sub = sys.argv[1] if len(sys.argv) > 1 else "cust_ivan"
scope = sys.argv[2] if len(sys.argv) > 2 else "orders:read orders:write"
ttl = int(sys.argv[3]) if len(sys.argv) > 3 else 3600
print(jwt_encode({"sub": sub, "scope": scope, "iss": "https://auth.food.example", "aud": "food-api",
                  "iat": int(time.time()), "exp": int(time.time()) + ttl}))
