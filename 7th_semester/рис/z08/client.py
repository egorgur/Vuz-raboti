"""Клиент: вызывает все четыре метода и замеряет время."""
import os
import time

import grpc
import demo_pb2 as pb
import demo_pb2_grpc as rpc

ch = grpc.insecure_channel("127.0.0.1:50051")
stub = rpc.DemoStub(ch)
ms = lambda t: (time.perf_counter() - t) * 1000

t = time.perf_counter()
p = stub.GetProfile(pb.ProfileRequest(id=42))
print(f"1 унарный GetProfile(42): {p.name} {list(p.roles)}, {ms(t):.1f} мс")
try:
    stub.GetProfile(pb.ProfileRequest(id=0))
except grpc.RpcError as e:
    print(f"  GetProfile(0): {e.code().name}: {e.details()}")

t = time.perf_counter(); first = None; k = 0
for r in stub.ExportRecords(pb.ExportRequest(count=100_000)):
    k += 1
    if first is None:
        first = ms(t)
print(f"2 серверный поток ExportRecords: {k} записей, первая через {first:.1f} мс, все за {ms(t):.0f} мс")

data = os.urandom(10 * 1024 * 1024)
def chunks(size=64 * 1024):
    for i in range(0, len(data), size):
        yield pb.Chunk(data=data[i:i + size])
t = time.perf_counter()
res = stub.Upload(chunks())
print(f"3 клиентский поток Upload: {res.size} байт, {res.chunks} чанков по 64 КиБ, sha256 {res.sha256}…, {ms(t):.0f} мс")

def moves():
    for i in range(5):
        yield pb.Position(player="me", x=i, y=2 * i, ts_ms=int(time.time() * 1000))
        time.sleep(0.05)
t = time.perf_counter()
for r in stub.Play(moves()):
    print(f"4 двунаправленный Play: ответ {r.player} ({r.x:.0f}, {r.y:.0f}) через {ms(t):.0f} мс от начала")
