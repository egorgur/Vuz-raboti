#!/bin/bash
# make.sh <report.txt> <Суффикс> : собрать отчёт out/Гуртякин_ЕА_КИ23-16_1б_РИС_<Суффикс>.docx и монтаж страниц
set -e
ROOT=/home/master/Work/Vuz-raboti/7th_semester/рис
OUT="$ROOT/out/Гуртякин_ЕА_КИ23-16_1б_РИС_$2.docx"
"$ROOT/.venv/bin/python" "$ROOT/tools/build.py" "$1" "$OUT"
"$ROOT/tools/render.sh" "$OUT"
cd "$ROOT/out/render" && rm -f page-*.png && pdftoppm -r 60 -png "$(basename "${OUT%.docx}").pdf" page && "$ROOT/.venv/bin/python" "$ROOT/tools/montage.py" . "m_$2.png"
