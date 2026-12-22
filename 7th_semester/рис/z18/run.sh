#!/bin/bash
# Локальный запуск прототипа без Docker: ./run.sh start | stop | status | topics
cd "$(dirname "$0")"
PY=../.venv/bin/python
KAFKA_HOME=../tools/kafka_2.13-4.4.0
mkdir -p run logs data
SVCS="bank_stub order_service restaurant_service courier_service notification_service gateway"

start_one() {  # имя команда...
  local n=$1; shift
  if [ -f run/$n.pid ] && kill -0 "$(cat run/$n.pid)" 2>/dev/null; then echo "$n already running"; return; fi
  setsid bash -c 'cd services && exec "$@"' _ "$@" > logs/$n.log 2>&1 < /dev/null &
  echo $! > run/$n.pid
  echo "$n started pid $(cat run/$n.pid)"
}

case "$1" in
start)
  if ! (exec 3<>/dev/tcp/127.0.0.1/9092) 2>/dev/null; then
    setsid $KAFKA_HOME/bin/kafka-server-start.sh $KAFKA_HOME/config/server.properties > logs/kafka.log 2>&1 < /dev/null &
    echo $! > run/kafka.pid
    for i in $(seq 1 60); do (exec 3<>/dev/tcp/127.0.0.1/9092) 2>/dev/null && break; sleep 1; done
    echo "kafka started pid $(cat run/kafka.pid)"
  fi
  $0 topics
  start_one bank_stub ../$PY bank_stub.py
  start_one order_service ../$PY -m uvicorn order_service:app --port 8081 --log-level warning
  start_one restaurant_service ../$PY restaurant_service.py
  start_one courier_service ../$PY courier_service.py
  start_one notification_service ../$PY notification_service.py
  start_one gateway ../$PY -m uvicorn gateway:app --port 8080 --log-level warning
  for i in $(seq 1 30); do curl -s -m 1 127.0.0.1:8081/health > /dev/null && curl -s -m 1 127.0.0.1:8080/health > /dev/null && break; sleep 0.5; done
  echo "ready"
  ;;
topics)
  for t in order.created order.paid order.confirmed order.rejected order.courier.assigned order.delivered order.cancelled \
           restaurant.dlq courier.dlq notification.dlq; do
    $KAFKA_HOME/bin/kafka-topics.sh --bootstrap-server 127.0.0.1:9092 --create --if-not-exists \
      --topic $t --partitions 3 --replication-factor 1 > /dev/null 2>&1
  done
  echo "topics ok"
  ;;
stop)
  for n in $SVCS; do
    [ -f run/$n.pid ] && kill "$(cat run/$n.pid)" 2>/dev/null && echo "$n stopped"; rm -f run/$n.pid
  done
  if [ "$2" = "all" ] && [ -f run/kafka.pid ]; then
    $KAFKA_HOME/bin/kafka-server-stop.sh > /dev/null 2>&1; sleep 3
    kill "$(cat run/kafka.pid)" 2>/dev/null; rm -f run/kafka.pid; echo "kafka stopped"
  fi
  ;;
status)
  for n in kafka $SVCS; do
    if [ -f run/$n.pid ] && kill -0 "$(cat run/$n.pid)" 2>/dev/null; then echo "$n up"; else echo "$n down"; fi
  done
  ;;
esac
