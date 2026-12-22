"""gRPC-сервер с четырьмя типами вызовов."""
import hashlib
import time
from concurrent import futures

import grpc
import demo_pb2 as pb
import demo_pb2_grpc as rpc


class Demo(rpc.DemoServicer):
    def GetProfile(self, req, ctx):                       # унарный
        if req.id <= 0:
            ctx.abort(grpc.StatusCode.INVALID_ARGUMENT, "id должен быть > 0")
        return pb.Profile(id=req.id, name=f"user{req.id}", roles=["customer"])

    def ExportRecords(self, req, ctx):                    # серверный поток
        for n in range(req.count):
            yield pb.Record(n=n, payload=f"row-{n}")

    def Upload(self, chunks, ctx):                        # клиентский поток
        h, size, k = hashlib.sha256(), 0, 0
        for c in chunks:
            h.update(c.data); size += len(c.data); k += 1
        return pb.UploadResult(size=size, chunks=k, sha256=h.hexdigest()[:16])

    def Play(self, moves, ctx):                           # двунаправленный
        for m in moves:                                   # на каждое движение игрока сразу отвечает «соперник»
            yield pb.Position(player="bot", x=-m.x, y=-m.y, ts_ms=int(time.time() * 1000))


server = grpc.server(futures.ThreadPoolExecutor(8))
rpc.add_DemoServicer_to_server(Demo(), server)
server.add_insecure_port("127.0.0.1:50051")
server.start()
print("gRPC-сервер слушает 127.0.0.1:50051", flush=True)
server.wait_for_termination()
