"""Схемы внешней и внутренней интеграции для четырёх систем (Graphviz)."""
import subprocess

HEAD = ('digraph G {{ graph [fontname="Liberation Serif", rankdir={rd}, nodesep=0.25, ranksep={rs}]; '
        'node [fontname="Liberation Serif", fontsize=16, shape=box, style="filled", fillcolor="#f4f4f4", margin="0.12,0.06"]; '
        'edge [fontname="Liberation Serif", fontsize=13, arrowsize=0.7]; ')
INNER = 'style="rounded,filled", fillcolor="#e4e4e4"'
BUS = 'shape=cylinder, fillcolor="#d6d6d6"'


def external(name, ext, gate, inner, edges):
    """ext: внешние участники, gate: шлюзы на границе, inner: внутренние системы, edges: (a, b, подпись, доп. атрибуты)."""
    s = 'subgraph cluster_ext { label="Внешняя среда"; fontname="Liberation Serif"; fontsize=16; style=dashed; '
    s += " ".join(f'{k} [label="{v}"];' for k, v in ext) + " } "
    s += f'subgraph cluster_in {{ label="{name}"; fontname="Liberation Serif"; fontsize=16; style="dotted"; penwidth=2; '
    s += " ".join(f'{k} [label="{v}", shape=box, style="filled", fillcolor="#ffffff", penwidth=1.5];' for k, v in gate)
    s += " ".join(f'{k} [label="{v}", {INNER}];' for k, v in inner) + " } "
    rank = {**{k: 0 for k, _ in ext}, **{k: 1 for k, _ in gate}, **{k: 2 for k, _ in inner}}
    fixed = []
    for a, b, label, *extra in edges:          # раскладка всегда слева направо: внешняя среда → шлюз → системы
        ex = extra[0] if extra else ""
        if rank[a] > rank[b]:
            a, b = b, a
            if "dir=both" not in ex:
                ex = (ex + ", " if ex else "") + "dir=back"
        elif rank[a] == rank[b]:
            ex = (ex + ", " if ex else "") + "constraint=false"
        fixed.append((a, b, label, ex) if ex else (a, b, label))
    return s + edges_dot(fixed)


def internal(groups, edges):
    s = ""
    for title, nodes in groups:
        if title:
            s += f'subgraph cluster_{abs(hash(title))} {{ label="{title}"; fontname="Liberation Serif"; fontsize=15; style=dashed; '
        for k, v, *kind in nodes:
            attrs = BUS if kind and kind[0] == "bus" else (INNER if not kind else 'fillcolor="#ffffff"')
            s += f'{k} [label="{v}", {attrs}]; '
        if title:
            s += "} "
    return s + edges_dot(edges)


def edges_dot(edges):
    out = ""
    for a, b, label, *extra in edges:
        out += f'{a} -> {b} [label="{label}"{", " + extra[0] if extra else ""}]; '
    return out


D = {}
# ------------------------------------------------------------------ АВТОВОКЗАЛ
D["bus_ext"] = ("LR", 0.9, external("Автовокзал", [
    ("pas", "Пассажиры:\\nсайт, приложение"), ("agg", "Агрегаторы\\nпродажи билетов"), ("bank", "Банк-эквайер"),
    ("ofd", "ОФД → ФНС\\n(онлайн-касса)"), ("carr", "Перевозчики:\\nGPS-трекеры автобусов"),
    ("egis", "Минтранс:\\nАЦБПДП (данные\\nпассажиров)"), ("epl", "ГИС ЭПД\\n(электронные\\nпутевые листы)")],
    [("gw", "API Gateway\\n+ BFF"), ("acl", "ACL-адаптеры\\nгосударственных систем")],
    [("tick", "Билетная система"), ("disp", "Диспетчерская\\nсистема"), ("pay", "Платёжный\\nсервис")],
    [("pas", "gw", "REST, WebSocket"), ("agg", "gw", "REST\\n(Idempotency)"), ("gw", "tick", "REST"),
     ("pay", "bank", "REST / SOAP\\n(Circuit Breaker)", "dir=both"), ("tick", "pay", "REST"),
     ("tick", "ofd", "REST\\n(фискальные чеки)"), ("carr", "disp", "MQTT → Kafka\\n(Streaming)"),
     ("tick", "acl", ""), ("disp", "acl", ""), ("acl", "egis", "SOAP"), ("acl", "epl", "SOAP / XML")]))
D["bus_int"] = ("LR", 0.6, internal([
    ("", [("k", "Kafka:\\nschedule, trips, gps, tickets, notify", "bus")]),
    ("Продажи", [("tick", "Билетная система\\n(места, брони)"), ("pay", "Платёжный сервис"), ("kassa", "Кассовые\\nтерминалы", "ext")]),
    ("Движение", [("disp", "Диспетчерская\\n(расписание, рейсы)"), ("gps", "GPS-трекинг\\n(прогноз прибытия)"), ("plat", "Платформы\\n(посадка, досмотр)")]),
    ("Обслуживание", [("tech", "Техслужба\\n(ТО, допуск)"), ("erp", "1С / ERP\\n(финансы, отчёты)")]),
    ("Информирование", [("board", "Табло на вокзале", "ext"), ("ntf", "Уведомления\\n(push, SMS)")])],
    [("kassa", "tick", "REST"), ("tick", "pay", "REST\\nIdempotency, Saga"), ("tick", "k", "TicketSold\\n(Outbox)"),
     ("disp", "k", "Расписание\\n(Pub/Sub)"), ("gps", "k", "Позиции\\n(Streaming)"), ("k", "disp", "Опоздания\\n(Event-driven)"),
     ("k", "board", "WebSocket", "style=dashed"), ("k", "ntf", "Pub/Sub", "style=dashed"), ("k", "plat", "Посадочные\\nсписки"),
     ("tech", "disp", "REST: допуск\\nавтобуса"), ("k", "erp", "продажи, рейсы\\n(DLQ)"), ("k", "tick", "Отмена рейса →\\nвозвраты")]))
# ------------------------------------------------------------------ ПОЛИКЛИНИКА
D["clinic_ext"] = ("LR", 0.9, external("Поликлиника", [
    ("pat", "Пациенты:\\nпортал, приложение"), ("gu", "Госуслуги\\n(запись к врачу)"), ("egisz", "ЕГИСЗ / РЭМД\\n(Минздрав)"),
    ("tfoms", "ТФОМС и страховые\\n(реестры счетов)"), ("hosp", "Больницы\\n(направления,\\nвыписки)"),
    ("lab", "Внешняя\\nлаборатория"), ("drug", "Поставщики\\nлекарств"), ("ses", "Роспотребнадзор\\n(инфекционные\\nизвещения)")],
    [("gw", "API Gateway\\n+ BFF"), ("acl", "ACL / ИЭМК-шлюз\\n(HL7 FHIR, СЭМД)")],
    [("mis", "МИС\\n(расписание, ЭМК)"), ("lis", "ЛИС\\n(лаборатория)"), ("ph", "Аптечный\\nсклад")],
    [("pat", "gw", "REST, push"), ("gu", "acl", "SOAP / REST\\n(Idempotency)"), ("gw", "mis", "REST"), ("acl", "mis", ""),
     ("mis", "acl", "СЭМД, подпись"), ("acl", "egisz", "SOAP\\n(Circuit Breaker)"), ("acl", "tfoms", "XML-реестры\\n(File Transfer)"),
     ("acl", "hosp", "HL7 FHIR", "dir=both"), ("lis", "lab", "HL7 / REST\\n(async)", "dir=both"),
     ("ph", "drug", "EDI / REST", "dir=both"), ("acl", "ses", "SOAP")]))
D["clinic_int"] = ("TB", 0.55, internal([
    ("", [("k", "Шина событий (Kafka):\\nappointments, results, prescriptions", "bus")]),
    ("Приём пациентов", [("reg", "Регистратура\\n(запись, очередь)"), ("emk", "ЭМК врача\\n(осмотры,\\nназначения)"), ("kiosk", "Инфомат и\\nэлектронная очередь", "ext")]),
    ("Диагностика", [("lis", "ЛИС\\n(анализы)"), ("pacs", "PACS\\n(УЗИ, рентген)"), ("dev", "Анализаторы,\\nаппараты", "ext")]),
    ("Обеспечение", [("ph", "Аптечный склад"), ("stat", "Статистика\\nи отчёты (CQRS)"), ("bill", "Расчёты по ОМС\\nи платным услугам")])],
    [("kiosk", "reg", "REST"), ("reg", "emk", "REST\\n(талон)"), ("emk", "k", "Назначения\\n(Outbox)"),
     ("k", "lis", "Направление\\nна анализ"), ("dev", "lis", "HL7 / ASTM"), ("lis", "k", "Результат готов\\n(Pub/Sub)"),
     ("k", "emk", "Результаты\\n(Event-driven)"), ("pacs", "emk", "DICOM / REST"), ("k", "ph", "Рецепты"),
     ("k", "stat", "все события\\n(read model)"), ("k", "bill", "Оказанные услуги\\n(DLQ)")]))
# ------------------------------------------------------------------ ВУЗ
D["uni_ext"] = ("LR", 0.9, external("Вуз", [
    ("abit", "Абитуриенты"), ("ss", "Суперсервис\\n«Поступление в вуз»"), ("fis", "ФИС ГИА и приёма"),
    ("frdo", "ФИС ФРДО\\n(дипломы)"), ("mon", "Минобрнауки\\n(мониторинг,\\nотчёты)"), ("emp", "Работодатели\\n(практики,\\nвакансии)"),
    ("grant", "Фонды и гранты\\n(заявки, отчёты)"), ("bank", "Банк\\n(оплата, стипендии)"), ("ebs", "ЭБС\\n(электронные\\nбиблиотеки)")],
    [("gw", "API Gateway\\n+ BFF (портал,\\nприложение)"), ("acl", "ACL-адаптеры\\nгосударственных\\nсистем")],
    [("adm", "Система приёма"), ("dean", "Деканат / контингент"), ("fin", "1С: бухгалтерия\\nи зарплата"), ("lms", "LMS (еКурсы)")],
    [("abit", "gw", "REST"), ("gw", "adm", "REST"), ("ss", "acl", "REST / XML\\n(Idempotency)"), ("acl", "adm", ""),
     ("adm", "acl", ""), ("acl", "fis", "SOAP"), ("dean", "acl", ""), ("acl", "frdo", "XML-пакеты\\n(File Transfer)"),
     ("acl", "mon", "XML / Excel"), ("emp", "gw", "REST"), ("gw", "dean", ""), ("fin", "bank", "REST / ISO 20022\\n(Circuit Breaker)", "dir=both"),
     ("grant", "gw", "REST / вручную", "style=dashed"), ("lms", "ebs", "SAML / LTI", "dir=both")]))
D["uni_int"] = ("TB", 0.55, internal([
    ("", [("k", "Шина событий (Kafka / RabbitMQ):\\nstudents, grades, payments", "bus"), ("sso", "SSO (OpenID Connect)")]),
    ("Учебный процесс", [("adm", "Система приёма"), ("dean", "Деканат:\\nконтингент, приказы"), ("lms", "LMS\\n(курсы, оценки)"), ("sch", "Расписание")]),
    ("Обеспечение", [("fin", "1С: бухгалтерия,\\nстипендии, оплата"), ("lib", "Библиотека"), ("dorm", "Общежития"), ("ntf", "Уведомления")]),
    ("Наука и аналитика", [("sci", "Наука: НИР,\\nпубликации, гранты"), ("bi", "Аналитика и отчёты\\n(CQRS, витрины)")])],
    [("adm", "k", "StudentEnrolled\\n(Outbox)"), ("k", "dean", "зачисление →\\n← приказы о переводе\\nи отчислении", "dir=both"),
     ("k", "lms", "группы и курсы →\n← оценки сессии", "dir=both"), ("k", "fin", "Стипендии, оплата\\n(Idempotency, DLQ)"),
     ("k", "lib", "Pub/Sub"), ("k", "dorm", "Pub/Sub"), ("k", "ntf", "Pub/Sub"), ("sch", "lms", "REST"),
     ("k", "bi", "все события"), ("sci", "bi", "REST"), ("sso", "lms", "OIDC", "style=dashed"), ("sso", "dean", "OIDC", "style=dashed")]))
# ------------------------------------------------------------------ БАНК
D["bank_ext"] = ("LR", 0.9, external("Банк", [
    ("cli", "Клиенты:\\nмобильный и\\nинтернет-банк"), ("biz", "Корпоративные\\nклиенты (1С:\\nDirectBank, API)"), ("cbr", "ЦБ РФ:\\nСБП, СПФС,\\nотчётность"),
    ("swift", "Банки-корреспонденты"), ("nspk", "НСПК «Мир»,\\nпроцессинг карт"), ("bki", "БКИ\\n(кредитные\\nистории)"),
    ("fns", "ФНС, Росфинмониторинг\\n(115-ФЗ)"), ("exch", "Московская биржа"), ("gu", "ЕСИА / ЕБС\\n(Госуслуги)")],
    [("gw", "API Gateway\\n(OAuth 2.0, mTLS)\\n+ BFF"), ("acl", "ACL-шлюзы\\nрегуляторов и\\nплатёжных систем")],
    [("abs", "АБС\\n(счета, проводки)"), ("proc", "Процессинг\\nкарт и платежей"), ("risk", "Скоринг и\\nфрод-мониторинг")],
    [("cli", "gw", "REST, WebSocket"), ("biz", "gw", "REST (Open API)\\nIdempotency"), ("gw", "proc", "REST"), ("gw", "abs", ""),
     ("proc", "nspk", "ISO 8583\\n(Circuit Breaker)", "dir=both"), ("abs", "acl", ""), ("proc", "acl", ""),
     ("acl", "cbr", "ISO 20022 (СПФС),\\nXBRL", "dir=both"), ("acl", "swift", "ISO 20022", "dir=both"),
     ("risk", "bki", "SOAP / REST"), ("acl", "fns", "XML\\n(File Transfer)"), ("abs", "exch", "FIX", "dir=both"),
     ("gw", "gu", "OIDC / SAML", "dir=both")]))
D["bank_int"] = ("LR", 0.6, internal([
    ("", [("k", "Шина событий (Kafka):\\ntransactions, cards, loans, alerts", "bus")]),
    ("Фронт-офис", [("mb", "Мобильный и\\nинтернет-банк (BFF)"), ("crm", "CRM\\n(клиенты, заявки)"), ("branch", "Рабочие места\\nотделений", "ext")]),
    ("Ядро и операции", [("abs", "АБС: счета,\\nпроводки, вклады"), ("proc", "Процессинг\\nплатежей"), ("loan", "Кредитный\\nконвейер")]),
    ("Риски и контроль", [("fraud", "Антифрод\\n(ML-модели)"), ("risk", "Риск-менеджмент"), ("dwh", "DWH и отчётность\\nв ЦБ (CQRS)")])],
    [("mb", "proc", "REST: перевод\\n(Idempotency-Key)"), ("proc", "fraud", "gRPC: проверка\\n(< 100 мс)"), ("proc", "abs", "Saga:\\nсписание, зачисление"),
     ("abs", "k", "TransactionPosted\\n(Outbox)"), ("k", "fraud", "Streaming"), ("k", "risk", "Event-driven"), ("k", "dwh", "все события\\n(DLQ)"),
     ("k", "mb", "push-уведомления\\n(Pub/Sub)", "style=dashed"), ("crm", "loan", "REST: заявка"), ("loan", "risk", "gRPC: скоринг"),
     ("loan", "abs", "REST: выдача"), ("branch", "crm", "REST")]))

for name, (rd, rs, body) in D.items():
    dot = HEAD.format(rd=rd, rs=rs) + body + "}"
    subprocess.run(["dot", "-Tpng", "-Gdpi=150", "-o", f"fig/{name}.png"], input=dot.encode(), check=True)
