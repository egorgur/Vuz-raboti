#!/bin/sh
# Тест-кейсы задания 16-1 в виде curl; вместо https://api.library.example.com используется локальный сервис
B=${1:-http://127.0.0.1:8016}
run() { printf '%s\t' "$1"; shift; curl -s -o /tmp/claude-1000/s/412747170563/scratchpad/body -w '%{http_code}\t' "$@"; cat /tmp/claude-1000/s/412747170563/scratchpad/body; echo; }
J='Content-Type: application/json'
echo "1.1 Позитивные GET /books"
run "page=1&limit=10"            "$B/books?page=1&limit=10"
run "author=Толстой"             -G "$B/books" --data-urlencode "author=Толстой"
run "sort=year&order=desc"       "$B/books?sort=year&order=desc"
echo "1.2 Негативные GET /books"
run "page=-1&limit=1000"         "$B/books?page=-1&limit=1000"
run "sort=invalid_field"         "$B/books?sort=invalid_field"
run "author='OR 1=1--"           -G "$B/books" --data-urlencode "author='OR 1=1--"
echo "2.1 Позитивные POST /books"
run "минимальные данные"         -X POST "$B/books" -H "$J" -d '{"title": "Война и мир", "author": "Толстой Л.Н.", "isbn": "978-5-699-12014-7", "year": 1869}'
run "все поля"                   -X POST "$B/books" -H "$J" -d '{"title": "Преступление и наказание", "author": "Достоевский Ф.М.", "isbn": "978-5-17-090084-9", "year": 1866, "genre": "Роман"}'
echo "2.2 Негативные POST /books"
run "нет title"                  -X POST "$B/books" -H "$J" -d '{"author": "Толстой Л.Н.", "isbn": "978-5-699-12014-7", "year": 1869}'
run "isbn=invalid-isbn"          -X POST "$B/books" -H "$J" -d '{"title": "Война и мир", "author": "Толстой Л.Н.", "isbn": "invalid-isbn", "year": 1869}'
run "year=1000"                  -X POST "$B/books" -H "$J" -d '{"title": "Война и мир", "author": "Толстой Л.Н.", "isbn": "978-5-699-12014-7", "year": 1000}'
run "XSS в title"                -X POST "$B/books" -H "$J" -d "{\"title\": \"<script>alert('xss')</script>\", \"author\": \"Толстой Л.Н.\", \"isbn\": \"978-5-699-12014-7\", \"year\": 1869}"
