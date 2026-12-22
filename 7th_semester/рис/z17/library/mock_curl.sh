#!/bin/bash
# Проверка mock-сервера Library API запросами curl (вывод сохранён в mock_out.txt).
B=http://127.0.0.1:3000/api
echo '$ curl "'$B'/books?genre=Fantasy&limit=2"'; curl -s "$B/books?genre=Fantasy&limit=2"; echo
echo '$ curl -X POST '$B'/books -d {"title":"Солярис","author":"Станислав Лем"}'; curl -s -i -X POST $B/books -H 'Content-Type: application/json' -d '{"title":"Солярис","author":"Станислав Лем"}' | tr -d '\r' | grep -iv "^date\|^server\|^access"; echo
echo '$ curl -X POST '$B'/books -d {"author":"Без названия"}'; curl -s -w ' [%{http_code}]' -X POST $B/books -H 'Content-Type: application/json' -d '{"author":"Без названия"}'; echo
echo '$ curl "'$B'/books?limit=500"'; curl -s -w ' [%{http_code}]' "$B/books?limit=500"; echo
echo '$ curl -X DELETE '$B'/books/1'; curl -s -o /dev/null -w '[%{http_code}]' -X DELETE $B/books/1; echo
echo '$ curl -H "Prefer: code=404" '$B'/books/99'; curl -s -w ' [%{http_code}]' -H 'Prefer: code=404' $B/books/99; echo
echo '$ curl '$B'/books/abc'; curl -s -w ' [%{http_code}]' $B/books/abc; echo
echo '$ curl -X POST '$B'/authors -d {"firstName":"Борис","lastName":"Стругацкий"}'; curl -s -w ' [%{http_code}]' -X POST $B/authors -H 'Content-Type: application/json' -d '{"firstName":"Борис","lastName":"Стругацкий"}'; echo
