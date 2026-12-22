"""Схемы паттернов EIP для отчёта (Graphviz)."""
import subprocess

HEAD = ('digraph G {{ graph [fontname="Liberation Serif", rankdir={rd}, nodesep=0.25, ranksep=0.45]; '
        'node [fontname="Liberation Serif", fontsize=15, shape=box, style="rounded"]; '
        'edge [fontname="Liberation Serif", fontsize=13]; ')
P = 'shape=box, style="filled", fillcolor="#dcdcdc", penwidth=1.5'      # узел-паттерн
M = 'shape=note, style="filled", fillcolor="#fafafa", fontsize=13'     # сообщение

D = {
 "cbr_life": ('LR', f'''in [label="Письма\\nи посылки"]; s [label="Сортировщик\\nна почте:\\nсмотрит индекс", {P}];
   a [label="Красноярск\\n660xxx"]; b [label="Новосибирск\\n630xxx"]; c [label="Москва\\n1xxxxx"]; o [label="Остальные\\nрегионы"];
   in -> s; s -> a; s -> b; s -> c; s -> o;'''),
 "cbr": ('LR', f'''in [label="Входной\\nканал"]; r [label="Content-Based\\nRouter", {P}];
   a [label="Канал A"]; b [label="Канал B"]; c [label="Канал C"];
   in -> r; r -> a [label="условие 1"]; r -> b [label="условие 2"]; r -> c [label="иначе"];'''),
 "rl": ('LR', f'''in [label="Входной\\nканал"]; r [label="Recipient\\nList", {P}]; rules [label="правила или\\nсписок в заголовке", {M}];
   a [label="Получатель A"]; b [label="Получатель B"]; c [label="Получатель C"];
   in -> r; rules -> r [style=dashed, arrowhead=none]; r -> a; r -> b; r -> c [label="копия\\nкаждому"];'''),
 "split": ('LR', f'''in [label="Заказ\\n[A, B, C]", {M}]; s [label="Splitter", {P}];
   a [label="A + orderId", {M}]; b [label="B + orderId", {M}]; c [label="C + orderId", {M}];
   in -> s; s -> a; s -> b; s -> c;'''),
 "agg": ('LR', f'''a [label="часть 1\\norderId=7", {M}]; b [label="часть 2\\norderId=7", {M}]; c [label="часть 3\\norderId=7", {M}];
   g [label="Aggregator\\nключ: orderId\\nждёт 3 части", {P}]; o [label="Итог\\nпо заказу 7", {M}];
   a -> g; b -> g; c -> g; g -> o;'''),
 "tr": ('LR', f'''a [label="Система A"]; x [label="<Order>...</Order>", {M}]; t [label="Message\\nTranslator", {P}];
   j [label="{{\\"order\\": ...}}", {M}]; b [label="Система B"];
   a -> x -> t -> j -> b;'''),
 "enr": ('LR', f'''in [label="Заказ\\n{{customerId}}", {M}]; e [label="Content\\nEnricher", {P}]; out [label="Заказ + имя,\\nemail", {M}];
   crm [label="CRM / БД /\\nвнешний API", shape=cylinder]; in -> e -> out; e -> crm [dir=both, label="запрос /\\nответ"];'''),
 "reseq": ('LR', f'''in [label="3, 1, 4, 2", {M}]; r [label="Resequencer\\nбуфер, ждёт\\nследующий seq", {P}]; out [label="1, 2, 3, 4", {M}];
   in -> r -> out;'''),
 "norm": ('LR', f'''a [label="Формат A"]; b [label="Формат B"]; c [label="Формат C"];
   n [label="Normalizer", {P}]; ta [label="Translator A"]; tb [label="Translator B"]; tc [label="Translator C"];
   out [label="Канонический\\nформат"];
   a -> n; b -> n; c -> n; n -> ta [label="тип A"]; n -> tb [label="тип B"]; n -> tc [label="тип C"];
   ta -> out; tb -> out; tc -> out;'''),
 "t21": ('LR', f'''in [label="Заказ\\n{{total}}", {M}]; r [label="Content-Based\\nRouter", {P}];
   v [label="VIP-отдел"]; l [label="Отдел крупных\\nзаказов"]; s [label="Стандартный\\nотдел"];
   in -> r; r -> v [label="total > 100 000"]; r -> l [label="50 000 ≤ total ≤ 100 000"]; r -> s [label="total < 50 000"];'''),
 "t22": ('LR', f'''in [label="Новый заказ\\n{{type}}", {M}]; r [label="Recipient\\nList", {P}];
   cfg [label="таблица правил:\\nтип заказа →\\nполучатели", shape=cylinder];
   w [label="Склад"]; acc [label="Бухгалтерия"]; lg [label="Логистика"]; em [label="Email клиенту"]; m [label="Персональный\\nменеджер"];
   in -> r; cfg -> r [style=dashed]; r -> w; r -> acc; r -> lg; r -> em; r -> m [label="только VIP", style=dashed];'''),
 "t31": ('LR', f'''x [label="<Order>\\n <OrderId>ORD-001</OrderId>\\n <Customer>Иван Петров</Customer>\\n <Total>5000</Total>\\n</Order>", {M}];
   t [label="Message\\nTranslator\\n(xmltodict,\\nJackson, XSLT)", {P}];
   j [label="{{\\"orderId\\": \\"ORD-001\\",\\n \\"customer\\": \\"Иван Петров\\",\\n \\"total\\": 5000}}", {M}];
   x -> t -> j;'''),
 "t32": ('LR', f'''in [label="{{orderId, customerId: 123,\\n total}}", {M}]; e [label="Content\\nEnricher", {P}];
   out [label="{{orderId, customerId,\\n customerName, customerEmail,\\n total}}", {M}];
   crm [label="CRM: GET /customers/123", shape=cylinder]; in -> e -> out; e -> crm [dir=both];'''),
 "t33": ('LR', f'''a [label="CRM-A\\nclient_name, client_phone"]; b [label="CRM-B\\nname, phone (8…)"]; c [label="CRM-C\\nfullName, contact{{}}"];
   n [label="Normalizer\\n(определяет\\nисточник)", {P}];
   ta [label="A: переименовать"]; tb [label="B: 8… → +7…"]; tc [label="C: развернуть\\ncontact"];
   out [label="{{name, phone: +7XXXXXXXXXX}}", {M}];
   a -> n; b -> n; c -> n; n -> ta; n -> tb; n -> tc; ta -> out; tb -> out; tc -> out;'''),
 "t41": ('LR', f'''in [label="ORD-001\\nitems: P100×2,\\nP200×1, P300×5", {M}]; s [label="Splitter", {P}];
   a [label="{{orderId: ORD-001, seq 1/3,\\n P100, qty 2}}", {M}]; b [label="{{orderId: ORD-001, seq 2/3,\\n P200, qty 1}}", {M}];
   c [label="{{orderId: ORD-001, seq 3/3,\\n P300, qty 5}}", {M}];
   in -> s; s -> a; s -> b; s -> c;'''),
 "t42": ('LR', f'''a [label="P100: true", {M}]; b [label="P200: false", {M}]; c [label="P300: true", {M}];
   g [label="Aggregator\\nкорреляция: orderId\\nзавершение: 3 из 3\\nили тайм-аут", {P}];
   o [label="{{ORD-001,\\n allAvailable: false,\\n items[3]}}", {M}];
   a -> g; b -> g; c -> g; g -> o;'''),
 "t43": ('LR', f'''in [label="seq: 3, 1, 4, 2", {M}]; r [label="Resequencer\\nсортировка по seq,\\nбуфер", {P}];
   out [label="1 Первое\\n2 Второе\\n3 Третье\\n4 Четвёртое", {M}]; in -> r -> out;'''),
 "t5": ('TB', f'''x [label="XML-заказ от партнёра", {M}];
   n [label="1. Normalizer", {P}]; r [label="2. Content-Based Router", {P}];
   s [label="3. Splitter", {P}]; e [label="4. Content Enricher", {P}]; st [label="Склад: остатки", shape=cylinder];
   a [label="5. Aggregator", {P}]; t [label="6. Message Translator", {P}]; l [label="7. Recipient List", {P}];
   c [label="Клиент"]; crm [label="CRM"]; lg [label="Логистика"]; mg [label="Менеджер (VIP)"];
   x -> n; n -> r [label=" канонический заказ"]; r -> s [label=" VIP-канал"]; r -> s [label=" обычный канал"];
   s -> e [label=" позиции с orderId, seq, size"]; e -> st [dir=both]; e -> a [label=" позиции + наличие"];
   a -> t [label=" заказ с результатами"]; t -> l [label=" JSON для клиента"];
   l -> c; l -> crm; l -> lg; l -> mg [style=dashed];'''),
}

for name, (rd, body) in D.items():
    src = HEAD.format(rd=rd) + body + "}"
    subprocess.run(["dot", "-Tpng", "-Gdpi=150", "-o", f"fig/{name}.png"], input=src.encode(), check=True)
print("ok", len(D))
