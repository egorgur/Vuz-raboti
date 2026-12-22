# Прототип интеграции платформы доставки еды (Задание 18)

## Состав

| Компонент | Файл | Порт | Роль |
|---|---|---|---|
| API Gateway | services/gateway.py | 8080 | JWT (HS256, exp, scope), rate limiting (token bucket 5/с, всплеск 10), X-Correlation-ID, журнал доступа |
| Order Service | services/order_service.py | 8081 | REST API заказов, идемпотентный POST, Transactional Outbox -> Kafka, Saga, Circuit Breaker/Retry/тайм-аут/fallback к банку, /health, /metrics |
| Restaurant Service | services/restaurant_service.py | – | order.paid -> order.confirmed / order.rejected; ручной commit, retry с backoff, DLQ restaurant.dlq, идемпотентность по messageId |
| Courier Service | services/courier_service.py | – | order.confirmed -> order.courier.assigned -> order.delivered |
| Notification Service | services/notification_service.py | – | все order.*; идемпотентность, DLQ notification.dlq; уведомления в logs/notifications.log |
| Банк (заглушка) | services/bank_stub.py | 8090 | SOAP 1.1 по contracts/bank.wsdl: Charge, Refund, WS-Security UsernameToken, SOAP Fault, режимы отказа |

Контракты: `contracts/openapi.yaml` (OpenAPI 3.0.3), `contracts/asyncapi.yaml` (AsyncAPI 3.0.0),
`contracts/bank.wsdl` (WSDL 1.1 + XSD), примеры SOAP в `contracts/examples/`.
Схемы: `docs/architecture.dot` (Graphviz), `docs/*.mmd` (Mermaid: последовательности и состояния).

## Запуск

Docker:

    docker compose up --build
    TOKEN=$(python make_token.py cust_ivan)

Без Docker (локальная Kafka, Python 3.13):

    pip install -r requirements.txt
    ./run.sh start          # Kafka (если не запущена), топики, 6 сервисов
    ../.venv/bin/python demo.py            # сценарии S1–S9, вывод в demo/
    ../.venv/bin/python check_contracts.py # проверка ответов и событий по контрактам
    ./run.sh stop all

## Пример

    curl -i -X POST http://localhost:8080/api/v1/orders \
      -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: $(uuidgen)" \
      -H "Content-Type: application/json" \
      -d '{"restaurantId":"rest_pizza_1","items":[{"sku":"sku_margherita","name":"Пицца","quantity":2,"price":550}],
           "deliveryAddress":"Красноярск, ул. Киренского, 26","paymentToken":"tok_TESTCARD0001"}'

Управление отказами банка: `curl -X POST "http://localhost:8090/admin/mode?m=down|slow|ok"`.
Отказ ресторана: restaurantId `rest_closed` или позиция `sku_sold_out`. Отказ карты: токен `tok_DECLINE...`.

Учётные данные банка, секрет JWT и токены в прототипе тестовые; в эксплуатации они передаются через
секреты окружения, а JWT выдаёт сервер авторизации OAuth 2.0 / OIDC.
