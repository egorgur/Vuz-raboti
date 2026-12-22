"""Схема потоков данных OMS «Магнолия»: номера на рёбрах соответствуют строкам таблицы потоков в отчёте."""
import subprocess

N = lambda k, l, extra="": f'{k} [label="{l}"{extra}];'
g = ['digraph F { graph [fontname="Liberation Serif", rankdir=LR, nodesep=0.45, ranksep=0.55, dpi=150];',
     'node [fontname="Liberation Serif", fontsize=21, shape=box, style="rounded", margin="0.18,0.1"];',
     'edge [fontname="Liberation Serif", fontsize=19, arrowsize=0.8];',
     N("ui", "Сайт и мобильное\\nприложение"),
     N("oms", "OMS\\n(управление заказами)", ', style="rounded,bold", fontsize=23'),
     N("wms", "WMS\\n(склад)"), N("pay", "Платёжный\\nшлюз"), N("log", "Система\\nдоставки"),
     N("crm", "CRM"), N("ntf", "Сервис\\nуведомлений\\n(email, push)"),
     N("bus", "Брокер сообщений\\n(Kafka)", ', shape=cylinder, style=""'),
     '{rank=same; wms; pay;} {rank=same; bus;} {rank=same; log; crm; ntf;}']
sync = 'color="black"'
asyn = 'style=dashed'
E = [("ui", "oms", "1", sync), ("oms", "ui", "2", sync), ("oms", "wms", "3, 4, 10", sync), ("oms", "pay", "5, 11", sync),
     ("pay", "oms", "6", asyn), ("oms", "bus", "7, 9, 12", asyn), ("bus", "log", "7", asyn), ("bus", "ntf", "9", asyn),
     ("log", "bus", "8", asyn), ("bus", "oms", "8", asyn), ("bus", "crm", "9, 12", asyn)]
for a, b, lab, st in E:
    g.append(f'{a} -> {b} [label=" {lab} ", {st}];')
g.append("}")
subprocess.run(["dot", "-Tpng", "-o", "fig/flows.png"], input="\n".join(g).encode(), check=True)
