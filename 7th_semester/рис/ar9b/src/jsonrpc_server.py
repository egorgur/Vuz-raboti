"""Задание 2. JSON-RPC сервер (раздел 5.1). В jsonrpcserver 5.x метод должен вернуть Success(...) или Error(...),
а не просто строку, как в пособии (там API версии 4)."""
from jsonrpcserver import Error, Success, method, serve


@method
def greet(name):
    return Success(f"Hello, {name}!")


@method
def divide(a, b):
    if b == 0:
        return Error(1001, "division by zero")
    return Success(a / b)


if __name__ == "__main__":
    print("[jsonrpc-server] слушаю 127.0.0.1:5000", flush=True)
    serve("127.0.0.1", 5000)
