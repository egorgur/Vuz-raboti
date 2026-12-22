#!/bin/bash
# render.sh file.docx -> PDF и PNG страниц в каталоге render/ рядом с файлом
set -e
f="$1"; d="$(dirname "$f")/render"; mkdir -p "$d"
soffice --headless --convert-to pdf --outdir "$d" "$f" >/dev/null 2>&1
pdf="$d/$(basename "${f%.docx}").pdf"
rm -f "$d"/page-*.png
pdftoppm -r 50 -png "$pdf" "$d/page"
echo "pages: $(pdfinfo "$pdf" | awk '/Pages/{print $2}')"
