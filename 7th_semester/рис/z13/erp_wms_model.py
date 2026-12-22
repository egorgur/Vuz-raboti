"""Модель нагрузки ERP ↔ WMS за один час: исходная схема и схема с кэшем, пакетами и событиями.

Параметры нагрузки заданы явно (это не измерения реальной системы):
2000 заказов в час по 10 позиций (из 5000 товаров), 30 000 движений товара в час,
справочник 5000 товаров по 1 КБ, из них за час меняется 50.
"""
import random

random.seed(7)
ORDERS, LINES, SKU, MOVES, CHANGED, ITEM_KB = 2000, 10, 5000, 30000, 50, 1.0


def before():
    calls = ORDERS * LINES              # синхронный GET остатка на каждую позицию каждого заказа
    calls += MOVES                      # POST на каждое движение
    calls += 4                          # полная выгрузка справочника каждые 15 минут
    volume_kb = ORDERS * LINES * 0.3 + MOVES * 0.5 + 4 * SKU * ITEM_KB
    sync_calls = ORDERS * LINES + MOVES
    return calls, volume_kb, sync_calls


def after():
    cache, hits, misses, events = {}, 0, 0, 0
    for _minute in range(60):           # движения меняют остатки: событие StockChanged обновляет кэш;
        moved = {random.randrange(SKU) for _ in range(MOVES // 60)}
        events += len(moved)            # в окне 1 минута события по одному товару схлопываются в одно
    for _ in range(ORDERS):
        for _ in range(LINES):
            sku = random.randrange(SKU)
            if sku in cache:
                hits += 1
            else:
                misses += 1             # первый запрос товара: загрузка в кэш из WMS
                cache[sku] = True
    batches = 60                        # движения отправляются пачкой раз в минуту
    delta = 4                           # дельта справочника вместо полной выгрузки
    calls = misses + events + batches + delta
    volume_kb = misses * 0.3 + events * 0.2 + MOVES * 0.5 * 0.6 + delta * CHANGED / 4 * ITEM_KB   # пачки сжаты ~на 40 %
    return calls, volume_kb, misses, hits, events


b_calls, b_kb, b_sync = before()
a_calls, a_kb, a_sync, hits, events = after()
print(f"Нагрузка: {ORDERS} заказов/ч × {LINES} позиций, {MOVES} движений/ч, справочник {SKU} товаров")
print(f"{'':34}{'до':>12}{'после':>12}{'изменение':>12}")
print(f"{'обращений между системами за час':34}{b_calls:>12,}{a_calls:>12,}{a_calls / b_calls - 1:>12.0%}".replace(",", " "))
print(f"{'синхронных запросов к WMS':34}{b_sync:>12,}{a_sync:>12,}{a_sync / b_sync - 1:>12.0%}".replace(",", " "))
print(f"{'передано данных, МБ':34}{b_kb / 1024:>12.1f}{a_kb / 1024:>12.1f}{a_kb / b_kb - 1:>12.0%}")
print(f"попадания в кэш: {hits} из {hits + a_sync} ({hits / (hits + a_sync):.0%}), событий StockChanged: {events}")
