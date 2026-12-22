"""Консольный клиент Task Service с повторными попытками (экспоненциальный backoff)."""
import os
import random
import sys
import time

import requests

BASE_URL = os.environ.get("TASKS_URL", "http://127.0.0.1:8018/api/v1")
MAX_RETRIES = 4          # повторов после первой попытки
BASE_DELAY = 0.2         # секунды
MAX_DELAY = 3.0
TIMEOUT = 3.0


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def request(method, path, **kwargs):
    """HTTP-запрос с повторами при 5xx и сетевых ошибках."""
    url = BASE_URL + path
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = requests.request(method, url, timeout=TIMEOUT, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as exc:
            reason = type(exc).__name__
        else:
            if resp.status_code < 500:
                if resp.status_code >= 400:
                    try:
                        body = resp.json()
                    except ValueError:
                        body = {}
                    raise ApiError(resp.status_code, body.get("errorCode", "HTTP_ERROR"),
                                   body.get("message", resp.text))
                return resp.json() if resp.content else None
            reason = f"HTTP {resp.status_code}"
        if attempt == MAX_RETRIES:
            raise ApiError(503, "SERVICE_UNAVAILABLE",
                           f"сервис недоступен после {MAX_RETRIES + 1} попыток ({reason})")
        delay = min(MAX_DELAY, BASE_DELAY * 2 ** attempt) * random.uniform(0.8, 1.2)
        print(f"  [retry] попытка {attempt + 1} не удалась ({reason}), "
              f"повтор через {delay:.2f} с", file=sys.stderr)
        time.sleep(delay)


def show_tasks():
    tasks = request("GET", "/tasks")
    if not tasks:
        print("Задач нет")
    for t in tasks:
        mark = "x" if t["completed"] else " "
        print(f"  [{mark}] {t['id']:>3}  {t['title']}")


def create_task():
    title = input("Название задачи: ")
    t = request("POST", "/tasks", json={"title": title})
    print(f"Создана задача {t['id']}: {t['title']}")


def complete_task():
    raw = input("ID задачи: ").strip()
    if not raw.isdigit():
        print("Ошибка: ID должен быть целым числом")
        return
    t = request("PATCH", f"/tasks/{raw}", json={"completed": True})
    print(f"Задача {t['id']} отмечена как выполненная")


MENU = {"1": ("Список задач", show_tasks),
        "2": ("Создать задачу", create_task),
        "3": ("Отметить задачу выполненной", complete_task)}


def main():
    print(f"Task Service client, {BASE_URL}")
    while True:
        print("\n" + "  ".join(f"{k}) {v[0]}" for k, v in MENU.items()) + "  0) Выход")
        try:
            choice = input("> ").strip()
        except EOFError:
            break
        if choice == "0":
            break
        if choice not in MENU:
            print("Неизвестный пункт меню")
            continue
        try:
            MENU[choice][1]()
        except ApiError as e:
            print(f"Ошибка {e.status} {e.code}: {e.message}")
        except EOFError:
            break


if __name__ == "__main__":
    main()
