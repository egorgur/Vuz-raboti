import subprocess
HEAD = ('digraph G {{ graph [fontname="Liberation Serif", rankdir={rd}, nodesep=0.3, ranksep=0.5]; '
        'node [fontname="Liberation Serif", fontsize=15, shape=box, style="rounded,filled", fillcolor="#f4f4f4"]; '
        'edge [fontname="Liberation Serif", fontsize=12]; ')
Q = 'shape=cylinder, fillcolor="#e6e6e6"'
D = {
 "shop": ("TB", f'''c [label="Клиент (веб, мобильное приложение)"]; gw [label="API Gateway"];
  ops [label="Order Processing System\\n(оркестратор саги)"]; inv [label="Inventory Management"]; pay [label="Payment Gateway\\n(внешний)"];
  br [label="Брокер сообщений\\nтопики: order.events, shipping.commands", {Q}];
  sh [label="Shipping Service"]; nt [label="Customer Notification\\n(email, SMS, push)"]; bi [label="Отчётная система / BI"];
  dbo [label="БД заказов", {Q}];
  c -> gw [label="REST"]; gw -> ops [label="Request-Reply"]; ops -> inv [label="Request-Reply:\\nпроверка и резерв"]; ops -> pay [label="Request-Reply:\\nоплата"];
  ops -> br [label="Async Messaging:\\nкоманда доставки,\\nсобытия заказа"]; br -> sh [label="Point-to-Point"]; sh -> br [label="события доставки", style=dashed];
  br -> nt [label="Publish-Subscribe"]; br -> ops [label="статусы доставки", style=dashed]; ops -> dbo;
  dbo -> bi [label="File Transfer:\\nночная выгрузка CSV"];'''),
 "lost_before": ("LR", '''crm [label="CRM"]; erp [label="ERP"]; crm -> erp [label="Point-to-Point HTTP\\nбез подтверждения и повторов\\n(сбой сети или ERP = заказ потерян)"];'''),
 "lost_after": ("TB", f'''crm [label="CRM"]; ob [label="Outbox\\n(таблица в БД CRM)", {Q}]; rel [label="Relay\\n(публикация с\\nподтверждением)"];
  br [label="Брокер: устойчивая очередь\\ncrm.orders (репликация)", {Q}]; erp [label="ERP-адаптер\\n(идемпотентный\\nпотребитель)"]; erpdb [label="ERP"];
  dlq [label="DLQ\\ncrm.orders.dlq", {Q}]; mon [label="Мониторинг:\\nlag, DLQ, сверка"];
  crm -> ob [label="в одной транзакции\\nс заказом"]; ob -> rel; rel -> br [label="publisher confirms"]; br -> erp [label="ручной ack\\nпосле записи"]; erp -> erpdb;
  erp -> dlq [label="после N повторов", style=dashed]; br -> mon [style=dotted]; dlq -> mon [style=dotted];'''),
 "impl": ("TB", f'''web [label="Веб-приложение\\nPython / Django\\nPOST /orders,\\nGET /customers/{{id}}/check"];
  k [label="Apache Kafka 4.4 (KRaft)", {Q}];
  leg [label="Legacy-система\\nJava / Spring Boot,\\nspring-kafka, SQLite"]; nt [label="Сервис уведомлений\\nNode.js / kafkajs"];
  web -> k [label="1 legacy.orders (P2P)\\n2 order.events (Pub-Sub)\\n3 legacy.requests (запрос)"];
  k -> leg [label="1 группа legacy-orders\\n2 группа legacy-audit\\n3 группа legacy-requests"];
  k -> nt [label="2 группа notifications"];
  leg -> k [label="3 web.replies (ответ)\\nlegacy.orders-dlt", style=dashed]; nt -> k [label="order.events-notify-dlt", style=dashed];
  k -> web [label="3 web.replies", style=dashed];'''),
}
for name, (rd, body) in D.items():
    subprocess.run(["dot", "-Tpng", "-Gdpi=150", "-o", f"{name}.png"], input=(HEAD.format(rd=rd) + body + "}").encode(), check=True)
