#!/usr/bin/env bash
# Сценарии демонстрации. Запуск: ./demo.sh <команда>
set -e
cd "$(dirname "$0")"
source env.sh

case "$1" in
  install)   # один раз: окружение + Airflow 3.4.0
    uv venv --python 3.12 .venv
    VIRTUAL_ENV=.venv uv pip install "apache-airflow==3.4.0" pandas \
      --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.4.0/constraints-3.12.txt
    airflow db migrate ;;
  start)     # планировщик + веб-интерфейс на http://localhost:8080
    airflow standalone ;;
  normal)    # 1. обычный запуск за дату (по умолчанию – вчера)
    airflow variables set demo_mode normal
    airflow dags unpause cbr_rates
    airflow dags trigger cbr_rates --logical-date "${2:-$(date -d yesterday +%F)}T00:00:00+00:00" ;;
  flaky)     # 2. сбой сети: extract падает 2 раза, затем проходит (retries)
    airflow variables set demo_mode flaky
    airflow dags trigger cbr_rates --logical-date "${2:-$(date -d '2 days ago' +%F)}T00:00:00+00:00"
    echo "После завершения верните режим: ./demo.sh mode normal" ;;
  backfill)  # 3. дозапуск за прошлую неделю
    airflow variables set demo_mode normal
    airflow backfill create --dag-id cbr_rates --max-active-runs 3 \
      --from-date "${2:-$(date -d '10 days ago' +%F)}" --to-date "${3:-$(date -d '4 days ago' +%F)}" \
      ${REPROCESS:+--reprocess-behavior completed} ;;
  rerun)     # 4. идемпотентность: повторный backfill тех же дат + проверка, что дублей нет
    REPROCESS=1 "$0" backfill "$2" "$3" ;;
  broken)    # 5. «пустой ответ» источника: проверка качества останавливает конвейер
    airflow variables set demo_mode broken
    airflow dags trigger cbr_rates --logical-date "${2:-$(date -d '3 days ago' +%F)}T00:00:00+00:00"
    echo "После завершения верните режим: ./demo.sh mode normal" ;;
  mode)
    airflow variables set demo_mode "$2" ;;
  db)        # содержимое хранилища
    sqlite3 -header -column data/dwh.sqlite \
      "SELECT date, rate_date, COUNT(*) AS n,
              MAX(CASE WHEN code='USD' THEN rate END) AS usd,
              MAX(CASE WHEN code='EUR' THEN rate END) AS eur
       FROM rates GROUP BY date ORDER BY date;"
    sqlite3 data/dwh.sqlite "SELECT 'всего строк: ' || COUNT(*) || ', уникальных (дата, валюта): ' || COUNT(DISTINCT date||code) FROM rates;" ;;
  *)
    grep -E '^  [a-z]+\)' "$0" ;;
esac
