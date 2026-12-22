#!/bin/bash
# перезапуск сервиса с пустым хранилищем на порту 8018 (FAULTS=N: первые N запросов к API получают 503)
cd "$(dirname "$0")"
[ -f svc.pid ] && kill "$(cat svc.pid)" 2>/dev/null; sleep 0.5
TASKS_FAULTS=${FAULTS:-0} setsid nohup ../.venv/bin/uvicorn task_service:app --port 8018 > svc.log 2>&1 < /dev/null &
echo $! > svc.pid
for i in $(seq 20); do curl -s -m 1 -o /dev/null 127.0.0.1:8018/docs && exit 0; sleep 0.3; done; echo "not started"; exit 1
