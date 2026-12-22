"""UML-диаграммы интеграции веб-приложения заказов и legacy-системы (задание 7): прецеденты, дорожки, последовательность."""
import subprocess

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle, Polygon

plt.rcParams["font.family"] = "Liberation Serif"


# ------------------------------------------------------------------ фигурка актора для Graphviz
def actor_png(path):
    fig, ax = plt.subplots(figsize=(0.5, 0.8), dpi=150)
    ax.add_patch(plt.Circle((0.5, 0.85), 0.12, fill=False, lw=1.5))
    ax.plot([0.5, 0.5], [0.73, 0.4], "k", lw=1.5)
    ax.plot([0.2, 0.8], [0.62, 0.62], "k", lw=1.5)
    ax.plot([0.5, 0.25], [0.4, 0.05], "k", lw=1.5)
    ax.plot([0.5, 0.75], [0.4, 0.05], "k", lw=1.5)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    fig.savefig(path, transparent=True); plt.close(fig)


# ------------------------------------------------------------------ 1. диаграмма прецедентов
def use_case():
    actor_png("fig/actor.png")
    A = lambda k, l: f'{k} [label="{l}", shape=none, image="fig/actor.png", imagepos=tc, labelloc=b, height=1.25, fontsize=17]; '
    U = lambda k, l: f'{k} [label="{l}", shape=ellipse, margin="0.02,0.02", style=filled, fillcolor="#ffffff", fontsize=17]; '
    g = ('digraph U { graph [fontname="Liberation Serif", rankdir=LR, nodesep=0.2, ranksep=0.35]; '
         'node [fontname="Liberation Serif"]; edge [fontname="Liberation Serif", fontsize=15, arrowsize=0.7]; ')
    g += A("cust", "Покупатель") + A("op", "Оператор\\nконтакт-центра")
    g += 'subgraph cluster_s { label="Интеграция веб-приложения и legacy-системы"; fontname="Liberation Serif"; fontsize=18; style=solid; '
    g += (U("u1", "Оформить заказ") + U("u2", "Передать\\nзаказ в legacy-\\nсистему") + U("u3", "Гарантировать\\nдоставку\\nсообщения")
          + U("u4", "Опубликовать\\nсобытие\\nOrderCreated") + U("u5", "Обработать\\nзаказ\\nв legacy") + U("u6", "Повторить\\nобработку при\\nвременном сбое")
          + U("u7", "Переместить\\nсообщение\\nв DLQ") + U("u8", "Записать\\nаудит") + U("u9", "Отправить\\nуведомление\\nклиенту")
          + U("u10", "Проверить\\nклиента\\n(Request-Reply)") + U("u11", "Контролировать\\nотставание\\nи DLQ") + " } ")
    g += A("legacy", "Legacy-система\\n(Spring)") + A("ntf", "Сервис\\nуведомлений") + A("adm", "Администратор\\nинтеграции")
    inc = 'style=dashed, arrowhead=open, label="«include»"'
    ext = 'style=dashed, arrowhead=open, label="«extend»"'
    g += ("cust -> u1 [arrowhead=none]; op -> u10 [arrowhead=none]; u1 -> u2 [" + inc + "]; u1 -> u4 [" + inc + "]; "
          "u2 -> u3 [" + inc + "]; u5 -> legacy [dir=back, arrowtail=none]; u8 -> legacy [arrowhead=none]; "
          "u10 -> legacy [arrowhead=none]; u9 -> ntf [arrowhead=none]; u11 -> adm [arrowhead=none]; "
          "u6 -> u5 [" + ext + "]; u7 -> u5 [" + ext + "]; u2 -> u5 [style=dotted, arrowhead=open, label=\"запускает\"]; "
          "u4 -> u8 [style=dotted, arrowhead=open]; u4 -> u9 [style=dotted, arrowhead=open]; u5 -> legacy [style=invis]; ")
    g += "}"
    subprocess.run(["dot", "-Tpng", "-Gdpi=150", "-o", "fig/usecase.png"], input=g.encode(), check=True)


# ------------------------------------------------------------------ 2. диаграмма деятельности с дорожками
def swimlanes():
    lanes = ["Покупатель", "Веб-приложение\n(Django)", "Брокер Kafka", "Legacy-система\n(Spring)", "Сервис уведомлений\n(Node.js)"]
    LWS = [3.0, 3.2, 2.9, 6.4, 3.5]
    W, H = sum(LWS), 13.2
    LX = [sum(LWS[:i]) for i in range(len(LWS))]
    fig, ax = plt.subplots(figsize=(W / 1.5, H / 1.5), dpi=150)
    ax.set_xlim(0, W); ax.set_ylim(1.5, H); ax.axis("off")
    for i, name in enumerate(lanes):
        ax.add_patch(Rectangle((LX[i], 2.1), LWS[i], H - 2.1, fill=False, lw=1))
        ax.add_patch(Rectangle((LX[i], H - 0.9), LWS[i], 0.9, facecolor="#e6e6e6", edgecolor="black", lw=1))
        ax.text(LX[i] + LWS[i] / 2, H - 0.45, name, ha="center", va="center", fontsize=12.5, weight="bold")
    cx = lambda lane: LX[int(lane)] + LWS[int(lane)] / 2 + {3.0: 0, 3.1: -1.6, 3.2: 1.6}.get(lane, 0)
    N = {}

    def act(k, lane, y, text, w=3.0, h=0.66):
        ax.add_patch(FancyBboxPatch((cx(lane) - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.25",
                                    facecolor="white", edgecolor="black", lw=1.2, zorder=2))
        ax.text(cx(lane), y, text, ha="center", va="center", fontsize=11, zorder=3)
        N[k] = (cx(lane), y, w, h)

    def dec(k, lane, y, text, left=False):
        s = 0.3
        ax.add_patch(Polygon([(cx(lane), y + s), (cx(lane) + s, y), (cx(lane), y - s), (cx(lane) - s, y)],
                             facecolor="white", edgecolor="black", lw=1.2, zorder=2))
        N[k] = (cx(lane), y, 2 * s, 2 * s)
        ax.text(cx(lane) + (-s - 0.08 if left else s + 0.08), y + 0.2, text, fontsize=10, va="bottom", ha="right" if left else "left")

    def dot(k, lane, y, final=False):
        if final:
            ax.add_patch(plt.Circle((cx(lane), y), 0.2, fill=False, lw=1.3)); ax.add_patch(plt.Circle((cx(lane), y), 0.12, color="black"))
        else:
            ax.add_patch(plt.Circle((cx(lane), y), 0.17, color="black"))
        N[k] = (cx(lane), y, 0.4, 0.4)

    def pt(k, side):
        x, y, w, h = N[k]
        return {"t": (x, y + h / 2), "b": (x, y - h / 2), "l": (x - w / 2, y), "r": (x + w / 2, y)}[side]

    def arrow(a, sa, b, sb, label="", lx=0.08, ly=0.05, ha="left", path=None, p0=None):
        p0, p1 = p0 or pt(a, sa), pt(b, sb)
        pts = [p0] + (path or []) + [p1]
        xs, ys = zip(*pts)
        ax.plot(xs[:-1] + (xs[-1],), ys[:-1] + (ys[-1],), color="black", lw=1, zorder=1)
        ax.annotate("", xy=pts[-1], xytext=pts[-2], arrowprops=dict(arrowstyle="-|>", lw=1, shrinkA=0, shrinkB=0), zorder=1)
        if label:
            mx, my = (pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2
            ax.text(mx + lx, my + ly, label, fontsize=10, ha=ha, va="bottom")

    dot("start", 0, 11.9)
    act("a1", 0, 11.0, "Оформить заказ", w=2.7)
    act("a2", 1, 11.0, "Проверить запрос\n(есть поле amount)")
    dec("d1", 1, 9.95, "запрос верен?")
    act("e422", 0, 9.95, "Получить 400\n(ошибка запроса)", w=2.7)
    act("a3", 1, 8.9, "Опубликовать заказ\n(acks=all, idempotence)")
    act("k1", 2, 8.9, "Сохранить в\nlegacy.orders\nи order.events", h=0.9)
    dec("d2", 1, 7.75, "ack\nза 6 с?")
    act("e503", 0, 7.75, "Получить 503\n(повторить позже)", w=2.7)
    act("ok", 0, 6.7, "Получить 202\n(заказ принят)", w=2.7)
    act("n1", 4, 8.9, "Прочитать событие\n(группа notifications)", w=3.3)
    act("n2", 4, 7.75, "Отправить письмо\n(3 попытки, затем DLQ)", w=3.3)
    dot("end2", 4, 6.85, final=True)
    act("l1", 3.1, 6.7, "Прочитать заказ\n(группа legacy-orders)")
    act("l2", 3.1, 5.65, "Записать заказ\n(INSERT OR IGNORE)")
    dec("d3", 3.1, 4.6, "записан?", left=True)
    act("l3", 3.2, 4.6, "Повтор через\n200, 400, 800 мс")
    act("dlq", 3.2, 3.3, "Переместить\nв legacy.orders-dlt")
    act("l4", 3.1, 3.55, "Зафиксировать\nсмещение")
    dot("end", 3.1, 2.6, final=True)
    act("au", 3.2, 8.05, "Записать аудит\nиз order.events\n(группа legacy-audit)", h=0.9)

    arrow("start", "b", "a1", "t"); arrow("a1", "r", "a2", "l"); arrow("a2", "b", "d1", "t")
    arrow("d1", "l", "e422", "r", "нет", ha="center", lx=0)
    arrow("d1", "b", "a3", "t", "да"); arrow("a3", "r", "k1", "l"); arrow("a3", "b", "d2", "t")
    arrow("d2", "l", "e503", "r", "нет", ha="center", lx=0)
    arrow("d2", "b", "ok", "r", "да", path=[(N["d2"][0], 6.7)])
    arrow("k1", "r", "n1", "l", "order.events", ha="center", lx=0.9)
    arrow("k1", "b", "l1", "l", "legacy.orders", path=[(N["k1"][0], 6.7)])
    arrow("n1", "b", "n2", "t"); arrow("n2", "b", "end2", "t")
    arrow("l1", "b", "l2", "t"); arrow("l2", "b", "d3", "t"); arrow("d3", "r", "l3", "l", "временный\nсбой", ha="center", lx=0)
    rx = N["l3"][0]
    arrow("l3", "t", "l2", "r", "повтор", p0=(rx, N["l3"][1] + N["l3"][3] / 2), path=[(rx, 5.65)], lx=0.1, ly=-0.05)
    arrow("l3", "b", "dlq", "t", "3 повтора\nне помогли", ly=-0.3)
    k1x, k1b = N["k1"][0] + 0.8, N["k1"][1] - N["k1"][3] / 2
    arrow("k1", "b", "au", "l", p0=(k1x, k1b), path=[(k1x, 8.05)])
    arrow("d3", "b", "l4", "t", "да"); arrow("l4", "b", "end", "t")
    ax.text(0.15, 1.75, "Битое сообщение (amount ≤ 0, PoisonMessageException) legacy-система переносит в legacy.orders-dlt сразу, без повторов.",
            fontsize=10)
    fig.savefig("fig/swimlanes.png", bbox_inches="tight", facecolor="white"); plt.close(fig)


def sequence():
    parts = ["Покупатель", "Веб-приложение\n(Django)", "Kafka", "Legacy\n(слушатель заказов)", "Legacy\n(Request-Reply)", "Сервис\nуведомлений"]
    X = [1.15, 4.1, 7.0, 10.0, 12.95, 15.7]
    msgs = [
        (1, 0, 1, "POST /orders {orderId, amount}", "sync"),
        (2, 1, 2, "produce legacy.orders (key = orderId)", "async"),
        (3, 1, 2, "produce order.events: OrderCreated", "async"),
        (4, 2, 1, "подтверждение записи (acks=all)", "reply"),
        (5, 1, 0, "202 Accepted {orderId}", "reply"),
        (6.4, 2, 3, "запись из legacy.orders", "async"),
        (7.2, 3, 3, "INSERT OR IGNORE, commit offset", "self"),
        (8.6, 2, 5, "OrderCreated", "async"),
        (9.4, 5, 5, "отправка письма, журнал", "selfl"),
        (11.0, 0, 1, "GET /customers/{id}/check", "sync"),
        (12.0, 1, 2, "produce legacy.requests\n[correlationId, replyTopic]", "async"),
        (13.0, 2, 4, "запрос", "async"),
        (14.0, 4, 2, "@SendTo web.replies [correlationId]", "async"),
        (15.2, 2, 1, "ответ, найден по correlationId", "reply"),
        (16.0, 1, 0, "200 {customerId, allowed, ordersInLegacy}", "reply"),
        (17.4, 1, 0, "504 Gateway Timeout", "reply"),
    ]
    top, step = 0.9, 0.7
    Y = lambda k: top + k * step
    H = Y(18.3)
    fig, ax = plt.subplots(figsize=(16.9 / 1.45, H / 1.45), dpi=150)
    ax.set_xlim(0, 16.9); ax.set_ylim(H, -0.1); ax.axis("off")
    for x, p in zip(X, parts):
        ax.add_patch(Rectangle((x - 1.3, 0), 2.6, 0.75, facecolor="#e6e6e6", edgecolor="black", lw=1.2))
        ax.text(x, 0.37, p, ha="center", va="center", fontsize=11)
        ax.plot([x, x], [0.75, H - 0.1], ls="--", lw=0.8, color="#555555")
    for x, y0, y1 in [(X[1], Y(1), Y(5)), (X[3], Y(6.4), Y(7.2) + 0.35), (X[5], Y(8.6), Y(9.4) + 0.35),
                      (X[1], Y(11), Y(17.4)), (X[4], Y(13), Y(14))]:
        ax.add_patch(Rectangle((x - 0.08, y0), 0.16, y1 - y0, facecolor="white", edgecolor="black", lw=1, zorder=3))

    def frag(kind, y0, y1, seps=(), guards=()):
        ax.add_patch(Rectangle((0.15, Y(y0)), 16.65, Y(y1) - Y(y0), fill=False, lw=0.9))
        ax.add_patch(Polygon([(0.15, Y(y0)), (0.85, Y(y0)), (0.85, Y(y0) + 0.22), (0.72, Y(y0) + 0.35), (0.15, Y(y0) + 0.35)],
                             facecolor="white", edgecolor="black", lw=0.9))
        ax.text(0.2, Y(y0) + 0.18, kind, fontsize=10.5, va="center", weight="bold")
        for s in seps:
            ax.plot([0.15, 16.8], [Y(s), Y(s)], ls="--", lw=0.9, color="black")
        for gy, g in guards:
            ax.text(16.7, Y(gy) + 0.05, g, fontsize=10, ha="right", va="top", style="italic")

    frag("par", 5.8, 10.1, seps=[7.95], guards=[(5.8, "[обработка заказа в legacy]"), (7.95, "[уведомление клиента]")])
    frag("alt", 14.6, 18.0, seps=[16.7], guards=[(14.6, "[ответ получен за 5 с]"), (16.7, "[нет ответа за 5 с]")])
    for k, a, b, text, kind in msgs:
        y = Y(k)
        if kind in ("self", "selfl"):
            sgn = 1 if kind == "self" else -1
            x = X[a] + 0.08 * sgn
            ax.plot([x, x + 0.5 * sgn, x + 0.5 * sgn, x + 0.1 * sgn], [y, y, y + 0.32, y + 0.32], color="black", lw=1)
            ax.annotate("", xy=(x, y + 0.32), xytext=(x + 0.12 * sgn, y + 0.32), arrowprops=dict(arrowstyle="-|>", lw=1))
            ax.text(x + 0.6 * sgn, y + 0.16, text, fontsize=10, va="center", ha="left" if sgn > 0 else "right")
            continue
        xa = X[a] + (0.08 if b > a else -0.08); xb = X[b] - (0.08 if b > a else -0.08)
        style = dict(arrowstyle="-|>" if kind == "sync" else "->", lw=1, ls="--" if kind == "reply" else "-")
        ax.annotate("", xy=(xb, y), xytext=(xa, y), arrowprops=style)
        ax.text(min(xa, xb) + 0.25, y - 0.06, text, ha="left", va="bottom", fontsize=10)
    fig.savefig("fig/sequence.png", bbox_inches="tight", facecolor="white"); plt.close(fig)


use_case(); swimlanes(); sequence()
