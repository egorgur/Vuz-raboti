"""Task Service: REST API для управления задачами (FastAPI, хранение в памяти)."""
import os
from datetime import datetime, timezone
from threading import Lock

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

app = FastAPI(
    title="Task Service",
    version="1.0.0",
    description="Сервис управления задачами: создание, чтение, обновление, удаление и поиск.",
)


class TaskCreate(BaseModel):
    title: str = Field(..., max_length=200, examples=["Изучить gRPC"])
    description: str = Field("", max_length=2000)
    completed: bool = False

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("title must not be empty")
        return v.strip()


class TaskUpdate(TaskCreate):
    """Полная замена задачи (PUT)."""


class TaskPatch(BaseModel):
    title: str | None = Field(None, max_length=200)
    description: str | None = Field(None, max_length=2000)
    completed: bool | None = None

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, v):
        if v is not None and not v.strip():
            raise ValueError("title must not be empty")
        return v.strip() if v else v


class Task(TaskCreate):
    id: int
    created_at: str
    updated_at: str


class Error(BaseModel):
    errorCode: str
    message: str
    timestamp: str


# Тестовый режим: первые TASKS_FAULTS запросов к API получают 503 (для проверки повторов клиента)
_faults_left = int(os.environ.get("TASKS_FAULTS", "0"))


@app.middleware("http")
async def fault_injection(request: Request, call_next):
    global _faults_left
    if _faults_left > 0 and request.url.path.startswith("/api/"):
        _faults_left -= 1
        return error(503, "SERVICE_UNAVAILABLE", "Injected fault for retry testing")
    return await call_next(request)


_tasks: dict[int, Task] = {}
_next_id = 1
_lock = Lock()

ERR = {"model": Error}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status,
                        content={"errorCode": code, "message": message, "timestamp": now()})


class TaskNotFound(Exception):
    def __init__(self, task_id: int):
        self.task_id = task_id


@app.exception_handler(TaskNotFound)
async def not_found_handler(_: Request, exc: TaskNotFound):
    return error(404, "TASK_NOT_FOUND", f"Task with id {exc.task_id} was not found")


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    parts = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e["loc"] if x != "body")
        parts.append(f"{loc}: {e['msg'].removeprefix('Value error, ')}")
    return error(400, "VALIDATION_ERROR", "; ".join(parts))


@app.exception_handler(StarletteHTTPException)
async def http_handler(_: Request, exc: StarletteHTTPException):
    codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
    return error(exc.status_code, codes.get(exc.status_code, "HTTP_ERROR"), str(exc.detail))


@app.exception_handler(Exception)
async def internal_handler(_: Request, exc: Exception):
    return error(500, "INTERNAL_ERROR", "Internal server error")


def get_or_404(task_id: int) -> Task:
    task = _tasks.get(task_id)
    if task is None:
        raise TaskNotFound(task_id)
    return task


@app.post("/api/v1/tasks", response_model=Task, status_code=201, tags=["tasks"],
          summary="Создать задачу", responses={400: ERR})
def create_task(body: TaskCreate, response: Response):
    global _next_id
    with _lock:
        ts = now()
        task = Task(id=_next_id, created_at=ts, updated_at=ts, **body.model_dump())
        _tasks[task.id] = task
        _next_id += 1
    response.headers["Location"] = f"/api/v1/tasks/{task.id}"
    return task


@app.get("/api/v1/tasks", response_model=list[Task], tags=["tasks"],
         summary="Список задач и поиск", responses={400: ERR})
def list_tasks(q: str | None = Query(None, max_length=100, description="Подстрока в названии или описании"),
               completed: bool | None = Query(None, description="Фильтр по статусу")):
    result = list(_tasks.values())
    if q:
        ql = q.lower()
        result = [t for t in result if ql in t.title.lower() or ql in t.description.lower()]
    if completed is not None:
        result = [t for t in result if t.completed == completed]
    return result


@app.get("/api/v1/tasks/{task_id}", response_model=Task, tags=["tasks"],
         summary="Получить задачу по ID", responses={400: ERR, 404: ERR})
def get_task(task_id: int):
    return get_or_404(task_id)


@app.put("/api/v1/tasks/{task_id}", response_model=Task, tags=["tasks"],
         summary="Заменить задачу", responses={400: ERR, 404: ERR})
def replace_task(task_id: int, body: TaskUpdate):
    with _lock:
        old = get_or_404(task_id)
        task = Task(id=task_id, created_at=old.created_at, updated_at=now(), **body.model_dump())
        _tasks[task_id] = task
    return task


@app.patch("/api/v1/tasks/{task_id}", response_model=Task, tags=["tasks"],
           summary="Частично изменить задачу", responses={400: ERR, 404: ERR})
def patch_task(task_id: int, body: TaskPatch):
    with _lock:
        old = get_or_404(task_id)
        data = old.model_dump() | body.model_dump(exclude_unset=True) | {"updated_at": now()}
        task = Task(**data)
        _tasks[task_id] = task
    return task


@app.delete("/api/v1/tasks/{task_id}", status_code=204, tags=["tasks"],
            summary="Удалить задачу", responses={400: ERR, 404: ERR})
def delete_task(task_id: int):
    with _lock:
        get_or_404(task_id)
        del _tasks[task_id]
    return Response(status_code=204)


def custom_openapi():
    """Убрать автоматический ответ 422: ошибки валидации возвращаются как 400 в формате Error."""
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi
    schema = get_openapi(title=app.title, version=app.version,
                         description=app.description, routes=app.routes)
    for path in schema["paths"].values():
        for op in path.values():
            op.get("responses", {}).pop("422", None)
    for name in ("HTTPValidationError", "ValidationError"):
        schema["components"]["schemas"].pop(name, None)
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi
