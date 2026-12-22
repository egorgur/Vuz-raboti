import subprocess
HEAD = ('digraph G {{ graph [fontname="Liberation Serif", rankdir={rd}, nodesep=0.3, ranksep=0.55]; '
        'node [fontname="Liberation Serif", fontsize=15, shape=box, style="rounded,filled", fillcolor="#f4f4f4"]; '
        'edge [fontname="Liberation Serif", fontsize=14, arrowsize=0.7]; ')
CL = 'fontname="Liberation Serif"; fontsize=16; style="rounded,dashed";'
cmap = f'''
subgraph cluster_core {{ label="Core"; {CL}
  trip [label="Trip Management\\n(поездки)", fillcolor="#d0d0d0", penwidth=2];
  disp [label="Dispatch\\n(подбор водителя)", fillcolor="#d0d0d0", penwidth=2];
  price [label="Pricing\\n(тарифы, surge)", fillcolor="#d0d0d0", penwidth=2]; }}
subgraph cluster_sup {{ label="Supporting"; {CL}
  pas [label="Passengers\\n(профили, адреса)", fillcolor="#ececec"];
  drv [label="Drivers\\n(допуск, смены)", fillcolor="#ececec"];
  fleet [label="Fleet\\n(автомобили, ТО)", fillcolor="#ececec"];
  geo [label="Tracking\\n(геопозиции)", fillcolor="#ececec"];
  pay [label="Payments\\n(оплата, выплаты)", fillcolor="#ececec"];
  rate [label="Ratings & Support\\n(оценки, жалобы)", fillcolor="#ececec"]; }}
subgraph cluster_gen {{ label="Generic"; {CL}
  iam [label="Identity\\n(SSO, OAuth 2.0)", fillcolor="#ffffff"];
  ntf [label="Notifications", fillcolor="#ffffff"];
  acc [label="Accounting\\n(1С)", fillcolor="#ffffff"];
  bi [label="Analytics\\n(DWH)", fillcolor="#ffffff"]; }}
maps [label="Картографический\\nсервис", shape=box, style=filled, fillcolor="#f7f7f7"];
bank [label="Платёжный\\nшлюз", shape=box, style=filled, fillcolor="#f7f7f7"];
fgis [label="Региональный\\nреестр такси, ЭПЛ", shape=box, style=filled, fillcolor="#f7f7f7"];
pas -> trip [label="1"]; trip -> price [label="2", dir=back]; trip -> disp [label="3", dir=both];
geo -> disp [label="4"]; drv -> disp [label="5"]; trip -> pay [label="6"]; trip -> rate [label="7"];
trip -> ntf [label="8", style=dashed]; trip -> bi [label="9", style=dashed]; pay -> acc [label="10"];
fleet -> drv [label="11"]; geo -> maps [label="12"]; price -> maps [label="12"]; pay -> bank [label="13", dir=both];
drv -> fgis [label="14"];
pas -> geo [style=invis]; rate -> pay [style=invis]; geo -> iam [style=invis]; pay -> acc [style=invis]; iam -> pas [label="15", style=dashed]; iam -> drv [label="15", style=dashed];
'''
states = '''
node [shape=box, style="rounded,filled", fillcolor="#efefef"];
s0 [label="", shape=circle, style=filled, fillcolor=black, width=0.2];
req [label="REQUESTED\\nзаказана"]; asg [label="DRIVER_ASSIGNED\\nводитель назначен"]; arr [label="DRIVER_ARRIVED\\nводитель на месте"];
inp [label="IN_PROGRESS\\nв пути"]; done [label="COMPLETED\\nзавершена", fillcolor="#d8d8d8"]; canc [label="CANCELLED\\nотменена", fillcolor="#d8d8d8"];
s0 -> req [label="request()\\nRideRequested"]; req -> asg [label="assign_driver()\\nDriverAssigned"];
asg -> arr [label="driver_arrived()\\nDriverArrived"]; arr -> inp [label="start()\\nRideStarted"];
inp -> done [label="complete()\\nRideCompleted, расчёт fare"];
req -> canc [label="cancel()", style=dashed]; asg -> canc [label="cancel()", style=dashed];
arr -> canc [label="cancel(): после 3 мин\\nожидания штраф 99 ₽", style=dashed];
'''
for name, rd, body in [("cmap", "TB", cmap), ("states", "TB", states)]:
    subprocess.run(["dot", "-Tpng", "-Gdpi=150", "-o", f"{name}.png"], input=(HEAD.format(rd=rd) + body + "}").encode(), check=True)
