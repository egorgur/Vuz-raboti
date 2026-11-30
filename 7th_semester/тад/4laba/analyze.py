"""Анализ Sepsis Cases: python analyze.py (пути по умолчанию — рядом со скриптом).

Этапы Process mining в этом скрипте:
1. Извлечение данных — ensure_dataset, pm4py.read_xes в main.
2. Предобработка журнала событий — prepare_events (Задание 1).
3. Обнаружение модели процесса (discovery) — пары соседних событий в analyze_events
   и DFG в save_figures (Задание 2).
4. Улучшение (enhancement) — частоты и время на рёбрах DFG, длительности, узкие места,
   циклы, оптимальные пути, долгие случаи (Задания 2–3).
5. Отклонения — варианты процесса; это неформальная замена проверки соответствия
   (conformance checking): эталонной модели нет, fitness и precision не считаются.
Отслеживание (operational support) не реализовано: анализ выполняется по завершённому журналу.
"""

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import tempfile
import urllib.request
from importlib.metadata import version
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from graphviz import Digraph
import pandas as pd
import pm4py

BASE = Path(__file__).resolve().parent
DATA_URL = (
    "https://data.4tu.nl/file/33632f3c-5c48-40cf-8d8f-2db57f5a6ce7/"
    "643dccf2-985a-459e-835c-a82bce1c0339"
)
DATA_DOI = "https://doi.org/10.4121/uuid:915d2bfb-7e84-49ad-a286-dc35f063a460"
DATA_SHA256 = "709c52340306415952811b9b9c5dc6bcc8f8d47d583eba39df9a538459dc543a"
CASE = "case:concept:name"
ACTIVITY = "concept:name"
TIME = "time:timestamp"
RELEASES = {f"Release {letter}" for letter in "ABCDE"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


#  Этап 1. Извлечение данных: получение журнала событий XES и проверка целостности 
def ensure_dataset(path: Path) -> None:
    if path.exists():
        if sha256(path) != DATA_SHA256:
            raise ValueError(f"Контрольная сумма {path} не совпадает с официальным журналом")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / "sepsis.xes.gz"
        with urllib.request.urlopen(DATA_URL, timeout=120) as source:
            with temporary.open("wb") as target:
                shutil.copyfileobj(source, target)
        if sha256(temporary) != DATA_SHA256:
            raise ValueError("Источник вернул файл с другой контрольной суммой")
        temporary.replace(path)


#  Этап 2. Предобработка журнала событий (Задание 1) 
# Оставляем три обязательных поля (случай, действие, время), чистим пропуски и даты,
# упорядочиваем события внутри случая. Повторы не удаляем — это циклы процесса.
def prepare_events(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    missing = {CASE, ACTIVITY, TIME} - set(raw.columns)
    if missing:
        raise ValueError(f"Отсутствуют обязательные поля: {sorted(missing)}")
    events = raw[[CASE, ACTIVITY, TIME]].copy()
    events["source_order"] = range(len(events))
    for column in (CASE, ACTIVITY):
        events[column] = events[column].astype("string").str.strip().replace("", pd.NA)
    events[TIME] = pd.to_datetime(events[TIME], utc=True, errors="coerce")
    invalid = events[[CASE, ACTIVITY, TIME]].isna().any(axis=1)
    duplicates = int(events.duplicated([CASE, ACTIVITY, TIME]).sum())
    events = events.loc[~invalid].copy()
    backwards = int((events.groupby(CASE, sort=False)[TIME].diff() < pd.Timedelta(0)).sum())
    # При одинаковых метках времени сохраняется исходный порядок XES.
    events = events.sort_values([CASE, TIME, "source_order"], kind="stable").reset_index(drop=True)
    if events.empty:
        raise ValueError("После очистки не осталось событий")
    quality = {
        "input_events": len(raw),
        "removed_invalid_events": int(invalid.sum()),
        "identical_rows_preserved": duplicates,
        "backward_timestamps_in_source": backwards,
        "cases_before_cleaning": int(raw[CASE].nunique()),
        "cases_after_cleaning": int(events[CASE].nunique()),
    }
    return events, quality


#  Этапы 3–5. Обнаружение, улучшение и поиск отклонений 
def analyze_events(events: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], dict]:
    grouped = events.groupby(CASE, sort=False)
    # --- Улучшение: длительность каждого случая (трассы), время до и после первой выписки ---
    cases = grouped.agg(
        start=(TIME, "first"),
        end=(TIME, "last"),
        event_count=(ACTIVITY, "size"),
        unique_activities=(ACTIVITY, "nunique"),
        first_activity=(ACTIVITY, "first"),
        last_activity=(ACTIVITY, "last"),
    )
    cases["duration_days"] = (cases["end"] - cases["start"]).dt.total_seconds() / 86400
    cases["repeated_events"] = cases["event_count"] - cases["unique_activities"]
    cases["variant"] = grouped[ACTIVITY].agg(lambda values: " → ".join(values))
    cases["ends_with_release"] = cases["last_activity"].isin(RELEASES)
    first_release = events.loc[events[ACTIVITY].isin(RELEASES)].groupby(CASE)[TIME].min()
    cases["first_release"] = first_release
    cases["days_to_first_release"] = (
        cases["first_release"] - cases["start"]
    ).dt.total_seconds() / 86400
    cases["days_after_first_release"] = (
        cases["end"] - cases["first_release"]
    ).dt.total_seconds() / 86400
    # --- Улучшение: долгие экземпляры — длительность строго выше 95-го процентиля ---
    threshold = float(cases["duration_days"].quantile(0.95))
    cases["is_long"] = cases["duration_days"] > threshold

    # --- Обнаружение: пары непосредственно следующих событий одного случая = рёбра DFG ---
    # Улучшение: на каждое ребро наносятся частота и статистика интервала (медиана, P95...).
    steps = events.copy()
    steps["target"] = grouped[ACTIVITY].shift(-1)
    steps["next_time"] = grouped[TIME].shift(-1)
    steps["elapsed_hours"] = (steps["next_time"] - steps[TIME]).dt.total_seconds() / 3600
    steps = steps.loc[steps["target"].notna()].rename(columns={ACTIVITY: "source"})
    pairs = steps.groupby(["source", "target"], sort=True)
    transitions = (
        pairs.agg(
            count=(CASE, "size"),
            case_count=(CASE, "nunique"),
            mean_hours=("elapsed_hours", "mean"),
            median_hours=("elapsed_hours", "median"),
            p95_hours=("elapsed_hours", lambda values: values.quantile(0.95)),
            max_hours=("elapsed_hours", "max"),
        )
        .reset_index()
        .sort_values(["count", "source", "target"], ascending=[False, True, True])
    )

    # --- Отклонения: варианты процесса (уникальные последовательности действий) ---
    # Неформальная замена проверки соответствия: редкие варианты, нетипичные начала
    # и окончания ищутся относительно основного потока, эталонной модели нет.
    variants = (
        cases.groupby("variant", sort=True)
        .agg(
            case_count=("event_count", "size"),
            median_days=("duration_days", "median"),
            min_days=("duration_days", "min"),
            max_days=("duration_days", "max"),
            event_count=("event_count", "first"),
            last_activity=("last_activity", "first"),
            ends_with_release=("ends_with_release", "first"),
        )
        .reset_index()
        .sort_values(["case_count", "variant"], ascending=[False, True])
    )
    variants["share_percent"] = 100 * variants["case_count"] / len(cases)
    variants["is_rare"] = variants["case_count"] == 1
    # --- Улучшение: оптимальные пути — повторяющиеся (≥ 3 случаев) варианты с выпиской
    # в конце, по возрастанию медианной длительности ---
    # Это только сравнение наблюдаемых маршрутов с выпиской в конце, не клиническая оценка.
    min_route_cases = 3
    release_routes = variants.loc[
        variants["ends_with_release"] & (variants["case_count"] >= min_route_cases)
    ].sort_values(
        ["last_activity", "median_days", "case_count", "variant"],
        ascending=[True, True, False, True],
    )

    # --- Улучшение: циклы — повторы действий в случае, самопереходы A → A,
    # короткие возвраты A → B → A ---
    activity_counts = events.groupby([CASE, ACTIVITY]).size().rename("count").reset_index()
    activities = (
        activity_counts.groupby(ACTIVITY)
        .agg(
            event_count=("count", "sum"),
            case_count=(CASE, "size"),
            repeat_cases=("count", lambda values: int((values > 1).sum())),
            repeated_events=("count", lambda values: int((values - 1).sum())),
        )
        .reset_index()
        .sort_values(["event_count", ACTIVITY], ascending=[False, True])
    )
    self_loops = steps.loc[steps["source"] == steps["target"]]
    previous = grouped[ACTIVITY].shift(1)
    two_back = grouped[ACTIVITY].shift(2)
    short_return_mask = events[ACTIVITY].eq(two_back) & events[ACTIVITY].ne(previous)
    short_returns = events.loc[short_return_mask.fillna(False)]
    cases["self_loops"] = self_loops.groupby(CASE).size().reindex(cases.index, fill_value=0)
    cases["short_returns"] = short_returns.groupby(CASE).size().reindex(cases.index, fill_value=0)

    long_cases = cases.loc[cases["is_long"]].sort_values(
        ["duration_days", CASE], ascending=[False, True]
    )
    # --- Улучшение: узкие места — частые переходы (≥ 1 % случаев, но не меньше 5)
    # по убыванию медианного интервала ---
    min_transition_count = max(5, int(len(cases) * 0.01))
    bottlenecks = transitions.loc[transitions["count"] >= min_transition_count].sort_values(
        ["median_hours", "count", "source", "target"], ascending=[False, False, True, True]
    )
    # --- Улучшение: разбор отдельных трасс — типичная по длительности,
    # с максимумом повторов и три самых долгих; интервал до каждого события ---
    median = float(cases["duration_days"].median())
    typical = (cases["duration_days"] - median).abs().idxmin()
    repeat_case = cases.sort_values(
        ["repeated_events", "duration_days", CASE], ascending=[False, False, True]
    ).index[0]
    selected = list(dict.fromkeys([typical, repeat_case, *long_cases.head(3).index]))
    examples = events.loc[events[CASE].isin(selected)].copy()
    examples["gap_hours"] = examples.groupby(CASE)[TIME].diff().dt.total_seconds() / 3600
    examples["role"] = examples[CASE].map(
        lambda key: "; ".join(
            role
            for condition, role in [
                (key == typical, "typical"),
                (key == repeat_case, "most_repetitions"),
                (key in long_cases.head(3).index, "top3_long"),
            ]
            if condition
        )
    )
    summary = {
        "events": len(events),
        "cases": len(cases),
        "activities": len(activities),
        "transitions": len(transitions),
        "variants": len(variants),
        "singleton_variants": int(variants["is_rare"].sum()),
        "duration_median_days": median,
        "duration_mean_days": float(cases["duration_days"].mean()),
        "duration_p95_days": threshold,
        "duration_max_days": float(cases["duration_days"].max()),
        "long_cases": len(long_cases),
        "cases_with_repeats": int((cases["repeated_events"] > 0).sum()),
        "repeated_events": int(cases["repeated_events"].sum()),
        "self_loop_occurrences": len(self_loops),
        "short_return_occurrences": len(short_returns),
        "zero_time_transitions": int((steps["elapsed_hours"] == 0).sum()),
        "bottleneck_min_transition_count": min_transition_count,
        "cases_with_release": int(cases["first_release"].notna().sum()),
        "cases_ending_with_release": int(cases["ends_with_release"].sum()),
        "cases_ending_with_return_er": int((cases["last_activity"] == "Return ER").sum()),
        "median_days_to_first_release": (
            float(cases["days_to_first_release"].median())
            if cases["first_release"].notna().any()
            else None
        ),
        "release_route_min_cases": min_route_cases,
        "frequent_release_routes": len(release_routes),
        "typical_case": str(typical),
        "most_repetitions_case": str(repeat_case),
        "top3_long_cases": [str(key) for key in long_cases.head(3).index],
    }
    tables = {
        "events": events,
        "cases": cases.reset_index(),
        "transitions": transitions,
        "bottlenecks": bottlenecks,
        "variants": variants,
        "release_routes": release_routes,
        "activities": activities,
        "long_cases": long_cases.reset_index(),
        "examples": examples,
    }
    return tables, summary


#  Этап 3. Обнаружение модели процесса и её визуализация (Задание 2) 
def save_figures(events: pd.DataFrame, tables: dict, output: Path) -> dict:
    # --- Обнаружение: DFG средствами PM4Py и сверка с независимым расчётом переходов ---
    dfg, starts, ends = pm4py.discover_dfg(events)
    transitions = tables["transitions"]
    expected = {(row.source, row.target): row.count for row in transitions.itertuples()}
    if dfg != expected:
        raise AssertionError("DFG PM4Py не совпадает с независимо рассчитанными переходами")
    medians = {(row.source, row.target): row.median_hours for row in transitions.itertuples()}
    counts = events[ACTIVITY].value_counts().to_dict()
    selected = set(zip(transitions.head(25)["source"], transitions.head(25)["target"]))
    # --- Улучшение: на граф наносятся частоты (frequency) или медианные интервалы (median);
    # full — все 115 рёбер, top25 — упрощённый граф только для читаемости ---
    # Graphviz сохраняет точные частоты вершин даже при фильтрации рёбер.
    for suffix, edges in (("full", set(dfg)), ("top25", selected)):
        nodes = sorted({node for edge in edges for node in edge})
        for measure in ("frequency", "median"):
            extension = "svg" if suffix == "full" else "png"
            graph = Digraph(format=extension)
            graph.attr(rankdir="LR", label=f"Sepsis: {measure} ({suffix})", labelloc="t")
            graph.attr("node", shape="box", style="rounded,filled", fillcolor="#edf3f6")
            for node in nodes:
                label = f"{node}\\n{counts[node]} events" if measure == "frequency" else node
                graph.node(node, label)
            graph.node("__start", "start", shape="circle", fillcolor="#dcebdc")
            graph.node("__end", "end", shape="doublecircle", fillcolor="#eadede")
            for node in nodes:
                if node in starts:
                    graph.edge("__start", node, label=str(starts[node]))
                if node in ends:
                    graph.edge(node, "__end", label=str(ends[node]))
            for edge in sorted(edges):
                hours = medians[edge]
                label = (
                    str(dfg[edge])
                    if measure == "frequency"
                    else f"{hours / 24:.2f} d"
                    if hours >= 24
                    else f"{hours:.2f} h"
                    if hours >= 1
                    else f"{hours * 60:.2f} min"
                )
                graph.edge(
                    *edge,
                    label=label,
                    penwidth=f"{1 + 3 * dfg[edge] / max(dfg.values()):.2f}",
                    color="#a54237" if measure == "median" and hours >= 24 else "#52616b",
                )
            graph.render(str(output / f"dfg_{measure}_{suffix}"), cleanup=True)
    # --- Улучшение: распределения полной длительности и времени до первой выписки ---
    cases = tables["cases"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4), layout="constrained")
    axes[0].hist(cases["duration_days"], bins=45, color="#397b96", edgecolor="white")
    axes[0].axvline(cases["duration_days"].quantile(0.95), color="#b33d32", label="95-й процентиль")
    axes[0].set(xlabel="Первое — последнее событие, дни", ylabel="Количество случаев")
    axes[0].legend()
    axes[1].hist(
        cases["days_to_first_release"].dropna(), bins=35, color="#508665", edgecolor="white"
    )
    axes[1].set(xlabel="Первое событие — первая выписка, дни", ylabel="Количество случаев")
    fig.suptitle("Длительность наблюдаемого маршрута и время до выписки")
    fig.savefig(output / "durations.png", dpi=150)
    plt.close(fig)
    return {
        "simplified_graph_edges": len(selected),
        "simplified_graph_transition_coverage_percent": 100
        * sum(dfg[e] for e in selected)
        / sum(dfg.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=BASE / "data" / "sepsis.xes.gz")
    parser.add_argument("--output", type=Path, default=BASE / "output")
    args = parser.parse_args()
    if shutil.which("dot") is None:
        parser.error("Для графов нужен системный Graphviz (команда dot)")
    # Этап 1. Извлечение данных: журнал событий в формате XES.
    if args.input.resolve() == (BASE / "data" / "sepsis.xes.gz").resolve():
        ensure_dataset(args.input)
    raw = pm4py.read_xes(str(args.input), show_progress_bar=False)
    # Этап 2. Предобработка.
    events, quality = prepare_events(raw)
    # Этапы 3–5. Переходы, варианты, узкие места, циклы, оптимальные пути, долгие случаи.
    tables, summary = analyze_events(events)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(args.output / f"{name}.csv", index=False, float_format="%.9f")
    # Этап 3 (визуализация) и улучшение: графы DFG и гистограммы длительностей.
    summary.update(save_figures(events, tables, args.output))
    summary["quality"] = quality
    summary["source"] = {
        "doi": DATA_DOI if sha256(args.input) == DATA_SHA256 else None,
        "sha256": sha256(args.input),
        "file": args.input.name,
    }
    summary["environment"] = {
        "python": platform.python_version(),
        **{package: version(package) for package in ("pm4py", "pandas", "matplotlib")},
        "graphviz": subprocess.run(
            ["dot", "-V"], capture_output=True, text=True, check=True
        ).stderr.strip(),
    }
    (args.output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Результаты сохранены в {args.output.resolve()}")


if __name__ == "__main__":
    main()
