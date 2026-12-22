#!/bin/bash
# пересобрать все отчёты; печатает суффикс и число страниц
cd "$(dirname "$0")/.."
while read -r src suf; do
  n=$(tools/make.sh "$PWD/$src" "$suf" 2>&1 | tail -1)
  echo "$suf $n"
done <<'LIST'
pr1/report/report.txt ПР1
pr2/report/report.txt ПР2
pr3/report/report.txt ПР3
pr4/report/report.txt ПР4
z01/report.txt З1
z02/report.txt З2
z03/report.txt З3
z04/report.txt З4
z05/report.txt З5
http/report.txt ОпросHTTP
ar3/report.txt АР3
z06/report.txt З6
ar4/report.txt АР4
z07/report.txt З7
ar5/report.txt АР5
z08/report.txt З8
z09/report.txt З9
ar6/report.txt АР6
ar7/report.txt АР7
ar8/report.txt АР8
z10/report.txt З10
ar9/report.txt АР9_СА
ar10/report.txt АР10
z12/report.txt З12
z13/report.txt З13
z14/report.txt З14
l11/report.txt Лекция11-1
z15/report.txt З15
z16/report.txt З16-1
z16-2/report.txt З16-2
z17/report.txt З17
exam/report.txt Экзамен
z18/report.txt З18
z11/report.txt З11
ar9b/report.txt АР9_Брокеры
sr8/report.txt СР_Webсервис
LIST
