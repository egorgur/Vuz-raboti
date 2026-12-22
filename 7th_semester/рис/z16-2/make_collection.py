"""Генерация коллекции Postman (формат v2.1) для задания 16-2: reqres.in, страницы 1 и 2, запросы GET и POST."""
import json
import uuid

COMMON = """pm.test("Время ответа меньше 3 с", () => pm.expect(pm.response.responseTime).to.be.below(3000));
pm.test("Ответ в формате JSON", () => pm.expect(pm.response.headers.get("Content-Type")).to.match(/^application\\/json/));"""

LIST_TESTS = """const body = pm.response.json();
pm.test("Код 200", () => pm.response.to.have.status(200));
pm.test("Номер страницы = {page}", () => pm.expect(body.page).to.eql({page}));
pm.test("На странице per_page записей", () => pm.expect(body.data.length).to.eql(body.per_page));
pm.test("total_pages = ceil(total / per_page)", () => pm.expect(body.total_pages).to.eql(Math.ceil(body.total / body.per_page)));
pm.test("id пользователей {first}..{last}", () => pm.expect(body.data.map(u => u.id)).to.eql([...Array(body.per_page).keys()].map(i => i + {first})));
pm.test("У каждого пользователя все поля и корректный email", () => body.data.forEach(u => {
    pm.expect(u).to.have.all.keys("id", "email", "first_name", "last_name", "avatar");
    pm.expect(u.email).to.match(/^[^@\\s]+@[^@\\s]+\\.[a-z]+$/);
    pm.expect(u.avatar).to.match(/^https:\\/\\//);
}));
pm.collectionVariables.set("firstUserPage{page}", body.data[0].first_name);"""

CREATE_TESTS = """const body = pm.response.json();
const sent = JSON.parse(pm.request.body.raw);
pm.test("Код 201 Created", () => pm.response.to.have.status(201));
pm.test("Сервер вернул отправленные name и job", () => {
    pm.expect(body.name).to.eql(sent.name);
    pm.expect(body.job).to.eql(sent.job);
});
pm.test("Присвоен id", () => pm.expect(body.id).to.match(/^\\d+$/));
pm.test("createdAt – текущее время ISO 8601", () => {
    pm.expect(body.createdAt).to.match(/^\\d{4}-\\d\\d-\\d\\dT\\d\\d:\\d\\d:\\d\\d\\.\\d{3}Z$/);
    pm.expect(Math.abs(Date.now() - Date.parse(body.createdAt))).to.be.below(5 * 60 * 1000);
});"""

NOT_FOUND = """pm.test("Код 404 для несуществующего пользователя", () => pm.response.to.have.status(404));"""
EMPTY_PAGE = """const body = pm.response.json();
pm.test("Код 200", () => pm.response.to.have.status(200));
pm.test("Страница за пределами данных пуста", () => pm.expect(body.data).to.be.an("array").that.is.empty);"""


def req(name, method, path, tests, body=None, desc=""):
    item = {"name": name,
            "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": tests.splitlines()}}],
            "request": {"method": method, "header": [], "description": desc,
                        "url": {"raw": "{{baseUrl}}" + path, "host": ["{{baseUrl}}"],
                                "path": path.split("?")[0].strip("/").split("/"),
                                "query": [{"key": k, "value": v} for k, v in
                                          (p.split("=") for p in path.split("?")[1].split("&"))] if "?" in path else []}}}
    if body is not None:
        item["request"]["header"].append({"key": "Content-Type", "value": "application/json"})
        item["request"]["body"] = {"mode": "raw", "raw": json.dumps(body, ensure_ascii=False, indent=2),
                                   "options": {"raw": {"language": "json"}}}
    return item


collection = {
    "info": {"_postman_id": str(uuid.uuid5(uuid.NAMESPACE_URL, "ris-z16-2")), "name": "РИС 16-2 reqres.in",
             "description": "Тестирование https://reqres.in/api/users: страница 1 и страница 2, запросы GET и POST.",
             "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": COMMON.splitlines()}}],
    "variable": [{"key": "baseUrl", "value": "https://reqres.in/api"}],
    "item": [
        {"name": "1 Главная страница /api/users", "item": [
            req("GET список пользователей, страница 1", "GET", "/users", LIST_TESTS.replace("{page}", "1").replace("{first}", "1").replace("{last}", "6")),
            req("POST создать пользователя", "POST", "/users", CREATE_TESTS, {"name": "Иван Петров", "job": "тестировщик"}),
        ]},
        {"name": "2 Вторая страница /api/users?page=2", "item": [
            req("GET список пользователей, страница 2", "GET", "/users?page=2", LIST_TESTS.replace("{page}", "2").replace("{first}", "7").replace("{last}", "12")),
            req("POST создать пользователя (запрос к ?page=2)", "POST", "/users?page=2", CREATE_TESTS, {"name": "Анна Смирнова", "job": "аналитик"}),
        ]},
        {"name": "3 Негативные проверки", "item": [
            req("GET несуществующий пользователь 23", "GET", "/users/23", NOT_FOUND),
            req("GET страница 3 за пределами данных", "GET", "/users?page=3", EMPTY_PAGE),
        ]},
    ],
}
json.dump(collection, open("reqres.postman_collection.json", "w"), ensure_ascii=False, indent=2)
print("запросов:", sum(len(f["item"]) for f in collection["item"]),
      "| тестов:", sum(s.count("pm.test(") for s in [COMMON] * 6 + [LIST_TESTS] * 2 + [CREATE_TESTS] * 2 + [NOT_FOUND, EMPTY_PAGE]))
