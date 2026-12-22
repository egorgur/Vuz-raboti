"""Задание 2. gRPC-сервер Greeter из файла «КОД Удаленный вызов процедур» (раздел 3.3)."""
from concurrent import futures

import grpc
import hello_pb2
import hello_pb2_grpc


class GreeterServicer(hello_pb2_grpc.GreeterServicer):
    def SayHello(self, request, context):
        if not request.name:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "name is empty")
        print(f"[grpc-server] SayHello(name={request.name!r})", flush=True)
        return hello_pb2.HelloReply(message=f"Hello, {request.name}!")


def serve():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    hello_pb2_grpc.add_GreeterServicer_to_server(GreeterServicer(), server)
    server.add_insecure_port("127.0.0.1:50051")     # в пособии [::]:50051; здесь только localhost
    server.start()
    print("[grpc-server] слушаю 127.0.0.1:50051", flush=True)
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
