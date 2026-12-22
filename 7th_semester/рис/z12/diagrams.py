"""Схемы задания 12: модель состава, структурная схема, карта потоков, DFD контекстная и уровня 1."""
import subprocess

HEAD = ('digraph G {{ graph [fontname="Liberation Serif", rankdir={rd}, nodesep={ns}, ranksep={rs}]; '
        'node [fontname="Liberation Serif", fontsize=15, shape=box, style="rounded,filled", fillcolor="#f4f4f4"]; '
        'edge [fontname="Liberation Serif", fontsize=13, arrowsize=0.7]; ')
CL = 'fontname="Liberation Serif"; fontsize=16; style="dashed";'
D = {}

# ---- 1. модель состава (дерево)
tree = {"edu": ("Образовательная", ["«Мой СФУ»", "«еКурсы»", "IMind, SaluteJazz", "АСУУП", "АИС «Студенческий офис»", "АИС «Абитуриент»", "«еСибирь»"]),
        "sci": ("Научная", ["«Научный Атлас»", "«Прометей»", "Электронная библиотека (DSpace)", "ИРБИС"]),
        "fin": ("Финансово-хозяйственная\\n(1С:Предприятие)", ["1С:БГУ", "1С:ЗКГУ КОРП", "1С:Управление торговлей", "1С:Общепит", "1С:Документооборот", "Финансовое планирование"]),
        "mgm": ("Управленческая", ["КИС «Флагман»", "Цифровой профиль (HCM)"]),
        "inf": ("Инфраструктурная", ["ЦОД, серверы NERPA 5000", "Шина обмена данными", "Открытый API api.sfu-kras.ru", "Единая учётная запись (SSO)"])}
b = 'root [label="ИС СФУ", fillcolor="#cfcfcf", penwidth=2, fontsize=17]; '
for k, (name, items) in tree.items():
    b += f'{k} [label="{name}", fillcolor="#e2e2e2"]; root -> {k}; '
    for i, it in enumerate(items):
        b += f'{k}{i} [label="{it}", shape=box, style=filled, fillcolor="#ffffff", fontsize=14, width=2.9]; {k} -> {k}{i}; '
D["tree"] = ("LR", 0.08, 0.5, b)

# ---- 2. структурная схема по уровням
def row(cid, title, nodes, fill):
    s = f'subgraph cluster_{cid} {{ label="{title}"; {CL} '
    s += " ".join(f'{k} [label="{v}", fillcolor="{fill}"];' for k, v in nodes)
    return s + " } "
b = row("u", "Пользователи", [("st", "Студенты"), ("tc", "Преподаватели"), ("em", "Сотрудники"), ("ab", "Абитуриенты"), ("pt", "Партнёры")], "#ffffff")
b += row("f", "Фронтальный уровень", [("my", "«Мой СФУ»"), ("ek", "«еКурсы»"), ("web", "Вебинары\\nIMind, SaluteJazz"), ("por", "Веб-порталы"), ("api", "api.sfu-kras.ru")], "#ececec")
b += row("i", "Интеграционный уровень", [("bus", "Шина обмена данными"), ("isv", "Интеграционные\\nсервисы 1С"), ("acl", "Адаптеры (ACL)\\nвнешних систем"), ("sso", "SSO")], "#dcdcdc")
b += row("c", "Ядро", [("asuup", "АСУУП"), ("so", "АИС «Студенческий\\nофис»"), ("abit", "АИС «Абитуриент»"), ("atl", "«Научный Атлас»"), ("pr", "«Прометей»"), ("c1", "1С:БГУ, ЗКГУ,\\nДокументооборот"), ("flag", "КИС «Флагман»")], "#ececec")
b += row("e", "Внешние системы", [("fis", "ФИС ГИА и приёма"), ("epgu", "ЕПГУ «Поступление\\nв вуз онлайн»"), ("bib", "Scopus, WoS,\\neLIBRARY.RU"), ("par", "Партнёрские\\nсервисы")], "#ffffff")
b += ("st -> my; tc -> my; tc -> ek; em -> por; ab -> por; pt -> api; my -> bus; ek -> bus; api -> bus; web -> sso; por -> sso; "
      "bus -> asuup; bus -> atl; bus -> pr; bus -> flag; isv -> c1; acl -> abit; bus -> so; "
      "abit -> fis [dir=back]; abit -> epgu [dir=back]; pr -> bib [dir=back]; api -> par [style=invis]; flag -> fis [style=invis]; ")
D["struct"] = ("TB", 0.2, 0.45, b)

# ---- 3. карта потоков данных (номера = строки таблицы интеграций)
b = ('abit [label="АИС «Абитуриент»"]; fis [label="ФИС ГИА\\nи приёма", shape=box, style=filled, fillcolor="#ffffff"]; '
     'epgu [label="ЕПГУ", shape=box, style=filled, fillcolor="#ffffff"]; so [label="АИС «Студенческий\\nофис»"]; '
     'asuup [label="АСУУП"]; my [label="«Мой СФУ»"]; ek [label="«еКурсы»"]; flag [label="КИС «Флагман»"]; '
     'zk [label="1С:ЗКГУ КОРП"]; bgu [label="1С:БГУ"]; ut [label="1С:Управление\\nторговлей"]; op [label="1С:Общепит"]; '
     'atl [label="«Научный Атлас»"]; pr [label="«Прометей»"]; bib [label="Scopus, WoS,\\neLIBRARY.RU", shape=box, style=filled, fillcolor="#ffffff"]; '
     'api [label="api.sfu-kras.ru"]; par [label="Партнёры", shape=box, style=filled, fillcolor="#ffffff"]; '
     'epgu -> abit [label="1"]; abit -> fis [label="2"]; abit -> so [label="3"]; so -> asuup [label="4"]; asuup -> my [label="5"]; '
     'ek -> asuup [label="6"]; asuup -> ek [label="7"]; flag -> atl [label="8"]; atl -> pr [label="9"]; pr -> atl [label="10"]; '
     'bib -> pr [label="11"]; zk -> bgu [label="12"]; ut -> bgu [label="13"]; op -> bgu [label="14"]; flag -> zk [label="15"]; '
     'asuup -> api [label="16"]; api -> par [label="17"]; ')
D["flows"] = ("LR", 0.25, 0.7, b)

# ---- 4. DFD: внешняя сущность – прямоугольник, процесс – скруглённый, хранилище – открытый прямоугольник
EXT = 'shape=box, style="filled", fillcolor="#e6e6e6", penwidth=1.5'
PROC = 'shape=box, style="rounded,filled", fillcolor="#ffffff", penwidth=1.5'
STORE = 'shape=record, style="filled", fillcolor="#f7f7f7"'
b = (f'tch [label="Преподаватель", {EXT}]; stu [label="Студент", {EXT}]; dean [label="Деканат", {EXT}]; '
     f'p0 [label="0\\nПередача оценок\\nв «Мой СФУ»", {PROC}, width=2.4, height=1.2]; '
     'tch -> p0 [label="ведомость: оценки,\\nподписание"]; p0 -> tch [label="статус ведомости"]; '
     'p0 -> stu [label="оценки, уведомление\\nо новой оценке"]; dean -> p0 [label="закрытие ведомости,\\nисправления"]; '
     'p0 -> dean [label="сводка по сессии"]; ')
D["dfd0"] = ("LR", 0.5, 1.4, b)
b = (f'tch [label="Преподаватель", {EXT}]; stu [label="Студент", {EXT}]; dean [label="Деканат", {EXT}]; '
     f'p1 [label="1\\nВвод и подписание\\nведомости (АСУУП)", {PROC}]; p2 [label="2\\nПубликация события\\nGradesPublished\\n(outbox → шина)", {PROC}]; '
     f'p3 [label="3\\nПриём и преобразование\\n(ACL «Мой СФУ»)", {PROC}]; p4 [label="4\\nОтображение и\\nуведомление", {PROC}]; '
     f'p5 [label="5\\nСверка и разбор\\nошибок", {PROC}]; '
     f'd1 [label="<a>D1|Ведомости АСУУП", {STORE}]; d2 [label="<a>D2|Outbox", {STORE}]; '
     f'd3 [label="<a>D3|Успеваемость «Мой СФУ»", {STORE}]; d4 [label="<a>D4|Обработанные eventId", {STORE}]; d5 [label="<a>D5|DLQ", {STORE}]; '
     'tch -> p1 [label="оценки"]; dean -> p1 [label="закрытие,\\nисправления"]; p1 -> d1 [label="ведомость"]; '
     'p1 -> d2 [label="событие в той же\\nтранзакции"]; d2 -> p2; p2 -> p3 [label="GradesPublished\\n(JSON, AMQP)"]; '
     'p3 -> d4 [label="eventId", dir=both]; p3 -> d3 [label="оценки"]; p3 -> d5 [label="после 5 повторов"]; '
     'd3 -> p4; p4 -> stu [label="оценки, push"]; d5 -> p5; d1 -> p5 [label="эталон"]; d3 -> p5; p5 -> dean [label="расхождения"]; {rank=same; tch; dean;} ')
D["dfd1"] = ("TB", 0.4, 0.5, b)

for name, (rd, ns, rs, body) in D.items():
    subprocess.run(["dot", "-Tpng", "-Gdpi=150", "-o", f"fig/{name}.png"],
                   input=(HEAD.format(rd=rd, ns=ns, rs=rs) + body + "}").encode(), check=True)
