"""ПР4: API из ПР2, публикующее событие о новой записи в Kafka (модель Publish/Subscribe)."""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from confluent_kafka import Producer
from pydantic import BaseModel, Field

DB = Path(os.environ.get("POKEDEX_DB", Path(__file__).with_name("pokedex.db")))
API_TOKEN = os.environ.get("API_TOKEN", "ris-demo-token")
TOPIC = "pokedex.events"
producer = Producer({"bootstrap.servers": os.environ.get("KAFKA", "127.0.0.1:9092"), "acks": "all"})

TYPES = ["Bug", "Dragon", "Electric", "Fairy", "Fighting", "Fire", "Flying", "Ghost", "Grass",
         "Ground", "Ice", "Normal", "Poison", "Psychic", "Rock", "Steel", "Water", "Dark"]
PokemonType = Literal[tuple(TYPES)]  # type: ignore[valid-type]

app = FastAPI(
    title="Pokédex API",
    version="1.0.0",
    description="API для чтения и пополнения набора данных Pokédex, загруженного утилитой из ПР1. "
                "Все методы требуют заголовок Authorization со схемой Bearer и токеном доступа.",
)
bearer = HTTPBearer(auto_error=False, description="Токен доступа, выдаётся администратором API")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_meta() -> None:
    with db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS dataset_meta (key VARCHAR(30) PRIMARY KEY, value VARCHAR(40) NOT NULL)")
        conn.execute("INSERT OR IGNORE INTO dataset_meta VALUES ('updated_at', ?)",
                     (datetime.fromtimestamp(DB.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),))


init_meta()


def auth(cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> None:
    if cred is None or not secrets.compare_digest(cred.credentials, API_TOKEN):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный или отсутствующий токен",
                            headers={"WWW-Authenticate": "Bearer"})


class Evolution(BaseModel):
    num: str = Field(pattern=r"^\d{3}$", examples=["002"])


class PokemonIn(BaseModel):
    num: str = Field(pattern=r"^\d{3}$", description="Номер в Pokédex, три цифры", examples=["152"])
    name: str = Field(min_length=1, max_length=50, examples=["Chikorita"])
    img_url: str | None = Field(default=None, max_length=200)
    height_m: float = Field(gt=0, examples=[0.89])
    weight_kg: float = Field(gt=0, examples=[6.4])
    candy: str | None = Field(default=None, examples=["Chikorita Candy"])
    candy_count: int | None = Field(default=None, ge=0, examples=[25])
    egg: str | None = Field(default=None, examples=["2 km"])
    spawn_chance: float = Field(default=0, ge=0, examples=[0.5])
    avg_spawns: float = Field(default=0, ge=0, examples=[50])
    spawn_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$", examples=["12:00"])
    types: list[PokemonType] = Field(min_length=1, max_length=2, examples=[["Grass"]])
    weaknesses: list[PokemonType] = Field(default=[], examples=[["Fire", "Ice"]])


class Pokemon(PokemonIn):
    id: int
    prev_evolution: list[str] = []
    next_evolution: list[str] = []


class Count(BaseModel):
    count: int = Field(examples=[151])


class LastUpdate(BaseModel):
    updated_at: datetime = Field(description="Дата и время последнего изменения набора (UTC)")


class Problem(BaseModel):
    detail: str


def load(conn: sqlite3.Connection, row: sqlite3.Row) -> Pokemon:
    pid = row["id"]
    one = lambda sql: [r[0] for r in conn.execute(sql, (pid,))]  # noqa: E731
    return Pokemon(
        id=pid, num=row["num"], name=row["name"], img_url=row["img_url"], height_m=row["height_m"],
        weight_kg=row["weight_kg"], candy=row["candy"], candy_count=row["candy_count"], egg=row["egg"],
        spawn_chance=row["spawn_chance"], avg_spawns=row["avg_spawns"], spawn_time=None if row["spawn_time"] == "N/A" else row["spawn_time"],
        types=one("SELECT type_name FROM pokemon_type WHERE pokemon_id=? ORDER BY rowid"),
        weaknesses=one("SELECT type_name FROM pokemon_weakness WHERE pokemon_id=? ORDER BY rowid"),
        prev_evolution=one("SELECT target_num FROM pokemon_evolution WHERE pokemon_id=? AND direction='prev' ORDER BY position"),
        next_evolution=one("SELECT target_num FROM pokemon_evolution WHERE pokemon_id=? AND direction='next' ORDER BY position"),
    )


AUTH = [Depends(auth)]
ERR401 = {401: {"model": Problem, "description": "Нет токена или токен неверный"}}


@app.get("/api/v1/pokemon/count", response_model=Count, dependencies=AUTH, responses=ERR401,
         tags=["Статистика"], summary="Количество сущностей в наборе")
def count() -> Count:
    with db() as conn:
        return Count(count=conn.execute("SELECT COUNT(*) FROM pokemon").fetchone()[0])


@app.get("/api/v1/pokemon/last-update", response_model=LastUpdate, dependencies=AUTH, responses=ERR401,
         tags=["Статистика"], summary="Дата последнего обновления набора")
def last_update() -> LastUpdate:
    with db() as conn:
        value = conn.execute("SELECT value FROM dataset_meta WHERE key='updated_at'").fetchone()[0]
        return LastUpdate(updated_at=value)


@app.get("/api/v1/pokemon", response_model=list[Pokemon], dependencies=AUTH, responses=ERR401,
         tags=["Покемоны"], summary="Список покемонов заданного типа")
def by_type(type: Annotated[PokemonType, Query(description="Тип покемона, ключ выборки")],
            limit: Annotated[int, Query(ge=1, le=200)] = 50,
            offset: Annotated[int, Query(ge=0)] = 0) -> list[Pokemon]:
    with db() as conn:
        rows = conn.execute(
            "SELECT p.* FROM pokemon p JOIN pokemon_type t ON t.pokemon_id = p.id "
            "WHERE t.type_name = ? ORDER BY p.id LIMIT ? OFFSET ?", (type, limit, offset)).fetchall()
        return [load(conn, r) for r in rows]


@app.get("/api/v1/pokemon/{num}", response_model=Pokemon, dependencies=AUTH,
         responses={**ERR401, 404: {"model": Problem, "description": "Номер не найден"}},
         tags=["Покемоны"], summary="Покемон по номеру")
def get_one(num: str) -> Pokemon:
    with db() as conn:
        row = conn.execute("SELECT * FROM pokemon WHERE num = ?", (num,)).fetchone()
        if row is None:
            raise HTTPException(404, f"Покемон {num} не найден")
        return load(conn, row)


@app.post("/api/v1/pokemon", response_model=Pokemon, status_code=201, dependencies=AUTH,
          responses={**ERR401, 409: {"model": Problem, "description": "Номер уже занят"}},
          tags=["Покемоны"], summary="Добавить новый элемент набора")
def create(item: PokemonIn) -> Pokemon:
    with db() as conn:
        if conn.execute("SELECT 1 FROM pokemon WHERE num = ?", (item.num,)).fetchone():
            raise HTTPException(409, f"Покемон с номером {item.num} уже существует")
        pid = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM pokemon").fetchone()[0]
        conn.execute("INSERT INTO pokemon VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (pid, item.num, item.name, item.img_url, item.height_m, item.weight_kg, item.candy,
                      item.candy_count, item.egg, item.spawn_chance, item.avg_spawns, item.spawn_time))
        conn.executemany("INSERT INTO pokemon_type VALUES (?,?)", [(pid, t) for t in dict.fromkeys(item.types)])
        conn.executemany("INSERT INTO pokemon_weakness VALUES (?,?)", [(pid, t) for t in dict.fromkeys(item.weaknesses)])
        conn.execute("UPDATE dataset_meta SET value=? WHERE key='updated_at'",
                     (datetime.now(timezone.utc).isoformat(timespec="seconds"),))
        on_created(pid, item)
        return load(conn, conn.execute("SELECT * FROM pokemon WHERE id=?", (pid,)).fetchone())


def on_created(pid: int, item: PokemonIn) -> None:
    """Публикация события pokemon.created; ключ сообщения - номер записи."""
    event = {"event": "pokemon.created", "id": pid, "num": item.num, "name": item.name,
             "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    producer.produce(TOPIC, key=item.num, value=json.dumps(event, ensure_ascii=False).encode())
    if producer.flush(5) != 0:
        raise HTTPException(503, "Брокер сообщений недоступен")
