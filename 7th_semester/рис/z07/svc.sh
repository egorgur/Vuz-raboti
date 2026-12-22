#!/bin/bash
# svc.sh start|stop <web|legacy|notify> : запуск сервисов задания 7 в фоне, логи в run/
cd "$(dirname "$0")"
ROOT=..
case "$2" in
  web)    CMD=("$ROOT/.venv/bin/python" web/app.py runserver 127.0.0.1:8007 --noreload) ;;
  legacy) CMD=(java -jar legacy/build/libs/legacy.jar --legacy.flaky="${FLAKY:-0}") ; export LEGACY_DB=run/legacy.db ;;
  notify) CMD=(node notify/index.js) ; export NOTIFY_OUT=run/sent.jsonl ;;
esac
if [ "$1" = start ]; then
  nohup "${CMD[@]}" >> "run/$2.log" 2>&1 &
  echo $! > "run/$2.pid"; echo "$2 started pid $!"
else
  if [ -f "run/$2.pid" ]; then
    P=$(cat "run/$2.pid"); kill ${SIGNAL:--TERM} "$P" 2>/dev/null
    for i in $(seq 60); do kill -0 "$P" 2>/dev/null || break; sleep 0.5; done   # ждём завершения процесса
    echo "$2 stopped (${SIGNAL:--TERM})"; rm -f "run/$2.pid"
  fi
fi
