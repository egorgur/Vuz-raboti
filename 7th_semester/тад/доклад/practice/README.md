# Практика: оркестрация конвейера в Apache Airflow

Конвейер `cbr_rates` (`dags/cbr_rates.py`) каждый день в 03:00 загружает курсы валют ЦБ РФ:

```
extract (XML с cbr.ru) → transform (pandas) → load (SQLite, перезапись за дату) → check (проверка качества)
```

## Запуск

```bash
./demo.sh install      # один раз (Python 3.12 через uv, Airflow 3.4.0)
./demo.sh start        # в отдельном терминале; UI: http://localhost:8080 (без пароля)
```

## Сценарии демонстрации

| Команда | Что показывает | Где смотреть в UI |
|---|---|---|
| `./demo.sh normal 2026-12-01` | обычный запуск, граф задач | Dag → Runs → запуск → вид «Graph» |
| `./demo.sh flaky 2026-12-02` | повторы: extract падает 2 раза, на 3-й проходит | задача extract → Task Tries: ✗ ✗ ✓ |
| `./demo.sh backfill 2026-11-24 2026-11-30` | дозапуск за прошлые даты | вкладка Backfills, Runs |
| `./demo.sh rerun 2026-11-24 2026-11-30`, затем `./demo.sh db` | идемпотентность: повтор не даёт дублей | `./demo.sh db` |
| `./demo.sh broken 2026-12-03` | проверка качества останавливает конвейер | задача check → лог с ошибкой |

После `flaky` и `broken` верните режим: `./demo.sh mode normal`.

Сброс к нулю: остановить `start`, удалить `airflow_home/` и `data/`, выполнить `airflow db migrate` (через `source env.sh`).

Скриншоты прогона: `screenshots/`.
