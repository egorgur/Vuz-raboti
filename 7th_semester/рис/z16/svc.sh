#!/bin/sh
# Перезапуск сервиса «Библиотека» на порту 8016 с чистой базой
cd "$(dirname "$0")"
pkill -f "uvicorn books_api:app --port 8016" ; sleep 1
nohup ../.venv/bin/uvicorn books_api:app --port 8016 --no-server-header > server.log 2>&1 &
for i in 1 2 3 4 5 6 7 8 9 10; do curl -s -o /dev/null http://127.0.0.1:8016/books && exit 0; sleep 0.5; done
echo "сервис не запустился"; exit 1
