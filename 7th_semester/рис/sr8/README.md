# Task Service API

REST-сервис управления задачами: создание, чтение, обновление, удаление и поиск.
Данные хранятся в памяти процесса и теряются при перезапуске.

## Базовый URL

| Среда | URL |
|---|---|
| Локальный запуск | `http://127.0.0.1:8018/api/v1` |
| Docker-контейнер | `http://localhost:8000/api/v1` |

Интерактивная документация: `/docs` (Swagger UI), спецификация OpenAPI 3.1: `/openapi.json`.
Аутентификация не требуется. Формат данных: JSON в UTF-8.

## Запуск

```bash
pip install -r requirements.txt
uvicorn task_service:app --port 8018

# или в контейнере
docker build -t task-service .
docker run -d -p 8000:8000 --name tasks task-service
```

## Модель задачи

| Поле | Тип | Описание |
|---|---|---|
| `id` | integer | идентификатор, назначает сервер |
| `title` | string, 1–200 | название, обязательно, не может состоять из пробелов |
| `description` | string, до 2000 | описание, по умолчанию `""` |
| `completed` | boolean | выполнена ли задача, по умолчанию `false` |
| `created_at`, `updated_at` | string (ISO 8601, UTC) | время создания и изменения |

## Эндпоинты

| Метод | Путь | Назначение | Успех | Ошибки |
|---|---|---|---|---|
| POST | `/tasks` | создать задачу | 201 + `Location` | 400 |
| GET | `/tasks` | список задач, поиск `?q=`, фильтр `?completed=` | 200 | 400 |
| GET | `/tasks/{id}` | получить задачу | 200 | 400, 404 |
| PUT | `/tasks/{id}` | заменить задачу целиком | 200 | 400, 404 |
| PATCH | `/tasks/{id}` | изменить отдельные поля | 200 | 400, 404 |
| DELETE | `/tasks/{id}` | удалить задачу | 204 | 400, 404 |

### Создать задачу

```http
POST /api/v1/tasks
Content-Type: application/json

{"title": "Изучить gRPC", "description": "proto3, стриминг"}
```

```http
HTTP/1.1 201 Created
Location: /api/v1/tasks/1

{"id": 1, "title": "Изучить gRPC", "description": "proto3, стриминг", "completed": false,
 "created_at": "2026-12-21T17:56:01+00:00", "updated_at": "2026-12-21T17:56:01+00:00"}
```

### Найти задачи

`GET /api/v1/tasks?q=grpc&completed=false` → `200 OK`, массив задач (пустой, если ничего не найдено).

### Отметить задачу выполненной

```http
PATCH /api/v1/tasks/1
Content-Type: application/json

{"completed": true}
```

Ответ `200 OK` с обновлённой задачей.

### Удалить задачу

`DELETE /api/v1/tasks/1` → `204 No Content` без тела.

## Ошибки

Все ошибки возвращаются в одном формате:

```json
{"errorCode": "TASK_NOT_FOUND", "message": "Task with id 99 was not found", "timestamp": "2026-12-21T17:56:01+00:00"}
```

| Код HTTP | errorCode | Когда |
|---|---|---|
| 400 | `VALIDATION_ERROR` | неверное тело или параметры: пустой `title`, неверный тип, `id` не число |
| 404 | `TASK_NOT_FOUND` | задачи с таким `id` нет |
| 404 | `NOT_FOUND` | неизвестный путь |
| 405 | `METHOD_NOT_ALLOWED` | метод не поддерживается для пути |
| 500 | `INTERNAL_ERROR` | внутренняя ошибка сервиса |
| 503 | `SERVICE_UNAVAILABLE` | сервис временно недоступен, запрос можно повторить |

Рекомендация клиентам: повторять запрос при 5xx и сетевых ошибках с экспоненциальной задержкой
(0.2, 0.4, 0.8, 1.6 с). Ошибки 4xx не повторять. Повтор POST может создать дубликат,
если первый запрос успел выполниться: перед повтором проверяйте наличие задачи через `GET /tasks?q=`.

## Примеры кода

### curl

```bash
curl -X POST http://127.0.0.1:8018/api/v1/tasks \
     -H 'Content-Type: application/json' -d '{"title": "Изучить gRPC"}'
curl http://127.0.0.1:8018/api/v1/tasks/1
curl -X PATCH http://127.0.0.1:8018/api/v1/tasks/1 \
     -H 'Content-Type: application/json' -d '{"completed": true}'
```

### Python (requests)

```python
import requests

BASE = "http://127.0.0.1:8018/api/v1"
task = requests.post(f"{BASE}/tasks", json={"title": "Изучить gRPC"}, timeout=3).json()
r = requests.patch(f"{BASE}/tasks/{task['id']}", json={"completed": True}, timeout=3)
if r.status_code == 404:
    print(r.json()["message"])
```

### JavaScript (fetch, Node.js 18+ или браузер)

```javascript
const BASE = "http://127.0.0.1:8018/api/v1";
const res = await fetch(`${BASE}/tasks`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ title: "Изучить gRPC" }),
});
if (!res.ok) {
  const err = await res.json();
  throw new Error(`${err.errorCode}: ${err.message}`);
}
const task = await res.json();
```

### Java (java.net.http, Java 11+)

```java
HttpClient client = HttpClient.newHttpClient();
HttpRequest req = HttpRequest.newBuilder(URI.create("http://127.0.0.1:8018/api/v1/tasks/1"))
        .GET().build();
HttpResponse<String> resp = client.send(req, HttpResponse.BodyHandlers.ofString());
System.out.println(resp.statusCode() + " " + resp.body());
```

## Импорт в Postman

File → Import → файл `openapi.json` (или URL `http://127.0.0.1:8018/openapi.json`) создаёт коллекцию
по спецификации. Готовая коллекция с тестами: `task-service.postman_collection.json`
(переменная `baseUrl`).
