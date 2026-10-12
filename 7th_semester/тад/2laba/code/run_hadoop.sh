#!/usr/bin/env bash
set -euo pipefail

INPUT="${INPUT:-/work/data/log_7.txt}"
OUT=/work/output
HADOOP_HOME="${HADOOP_HOME:-/opt/hadoop}"
export PATH="$HADOOP_HOME/bin:$PATH"
JAR=$(ls "$HADOOP_HOME"/share/hadoop/tools/lib/hadoop-streaming-*.jar)

command -v python3 >/dev/null || { echo "В образе нет python3" >&2; exit 1; }
hadoop version | head -1

rm -rf "$OUT/step1" "$OUT/step2"

echo "=== Шаг 1: подсчёт одинаковых запросов каждого пользователя"
hadoop jar "$JAR" -fs file:/// -jt local \
    -files /work/code/step1/mapper.py,/work/code/step1/reducer.py \
    -input "$INPUT" \
    -output "$OUT/step1" \
    -mapper "python3 mapper.py" \
    -reducer "python3 reducer.py" \
    2>&1 | tee "$OUT/step1.log"

echo "=== Шаг 2: четыре строки с максимальным числом одинаковых запросов"
hadoop jar "$JAR" -fs file:/// -jt local \
    -D mapreduce.job.reduces=1 \
    -files /work/code/step2/mapper.py,/work/code/step2/reducer.py \
    -input "$OUT/step1" \
    -output "$OUT/step2" \
    -mapper "python3 mapper.py" \
    -reducer "python3 reducer.py" \
    2>&1 | tee "$OUT/step2.log"

echo "=== Результат шага 1"
cat "$OUT"/step1/part-*
echo "=== Результат шага 2"
cat "$OUT"/step2/part-*
