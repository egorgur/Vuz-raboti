"""Задание 2. gRPC-клиент (раздел 3.4): вызов stub.SayHello выглядит как локальный, добавлены тайм-аут и ошибки."""
import sys
import time

import grpc
import hello_pb2
import hello_pb2_grpc


def run(names):
    with grpc.insecure_channel("127.0.0.1:50051") as channel:
        stub = hello_pb2_grpc.GreeterStub(channel)
        for name in names:
            t = time.perf_counter()
            try:
                response = stub.SayHello(hello_pb2.HelloRequest(name=name), timeout=2)
                print(f"Greeter client received: {response.message}  ({(time.perf_counter() - t) * 1000:.1f} мс)")
            except grpc.RpcError as e:
                print(f"RPC error: {e.code().name}: {e.details()}")
    req = hello_pb2.HelloRequest(name="World")
    print(f"размер запроса в Protobuf: {len(req.SerializeToString())} байт: {req.SerializeToString()!r}")


if __name__ == "__main__":
    run(sys.argv[1:] or ["World", "Иван", ""])
