"""Набор запросов к API: используется check_api.py и для коллекции Postman."""
CASES = [
    # (название, метод, путь, тело, ожидаемый код)
    ("Создать задачу 1", "POST", "/api/v1/tasks", {"title": "Изучить gRPC", "description": "proto3, стриминг"}, 201),
    ("Создать задачу 2", "POST", "/api/v1/tasks", {"title": "Написать README", "completed": True}, 201),
    ("Создать: пустой title", "POST", "/api/v1/tasks", {"title": "   "}, 400),
    ("Создать: нет title", "POST", "/api/v1/tasks", {"description": "без названия"}, 400),
    ("Создать: title > 200 символов", "POST", "/api/v1/tasks", {"title": "x" * 201}, 400),
    ("Создать: completed не bool", "POST", "/api/v1/tasks", {"title": "A", "completed": "maybe"}, 400),
    ("Список задач", "GET", "/api/v1/tasks", None, 200),
    ("Поиск по q=grpc", "GET", "/api/v1/tasks?q=grpc", None, 200),
    ("Поиск completed=true", "GET", "/api/v1/tasks?completed=true", None, 200),
    ("Получить задачу 1", "GET", "/api/v1/tasks/1", None, 200),
    ("Получить: нет id 999", "GET", "/api/v1/tasks/999", None, 404),
    ("Получить: id не число", "GET", "/api/v1/tasks/abc", None, 400),
    ("PATCH completed=true", "PATCH", "/api/v1/tasks/1", {"completed": True}, 200),
    ("PUT полная замена", "PUT", "/api/v1/tasks/1", {"title": "Изучить gRPC и REST", "completed": False}, 200),
    ("PUT: нет id 999", "PUT", "/api/v1/tasks/999", {"title": "X"}, 404),
    ("Удалить задачу 2", "DELETE", "/api/v1/tasks/2", None, 204),
    ("Удалить повторно", "DELETE", "/api/v1/tasks/2", None, 404),
    ("Неподдерживаемый метод", "POST", "/api/v1/tasks/1", {"title": "X"}, 405),
]
