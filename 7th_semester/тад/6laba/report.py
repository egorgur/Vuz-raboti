"""Generate an evidence-checked Russian report; never train or accept smoke results."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import statistics
import tomllib
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
TOPIC = "Мультиагентное обучение. Вариант Б1 «Командная награда»"
TOPIC_TITLE = TOPIC
POLICIES = ("random", "ppo_global", "ppo_mixed")
LEARNED = POLICIES[1:]
METRICS = ("team_return", "coverage_distance", "collision_pairs")
LABELS = {
    "random": "Random",
    "ppo_global": "PPO global",
    "ppo_mixed": "PPO mixed",
}


def number(value) -> float:
    if isinstance(value, bool):
        raise ValueError("Булево значение вместо числа")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Результаты содержат NaN или бесконечность")
    return result


def integer(value) -> int:
    result = number(value)
    if result != int(result):
        raise ValueError(f"Ожидалось целое число: {value}")
    return int(result)


def fmt(value, digits=3, sign=False) -> str:
    """Russian number style for the report: decimal comma and a true minus sign."""
    value = number(value)
    if round(value, digits) == 0:
        value, sign = 0.0, False
    text = f"{value:{'+' if sign else ''}.{digits}f}"
    return text.replace("-", "\u2212").replace(".", ",")


def require(condition, message: str) -> None:
    if not condition:
        raise ValueError(message)


def equal(actual, expected, context: str) -> None:
    require(
        math.isclose(number(actual), number(expected), rel_tol=1e-8, abs_tol=1e-7),
        f"Несогласованные данные: {context} ({actual} != {expected})",
    )


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    require(bool(rows), f"Пустая таблица {path.name}")
    return rows


def keyed(rows, key: str, expected) -> dict:
    result = {row[key]: row for row in rows}
    require(len(result) == len(rows) and set(result) == set(expected), f"Неверный набор {key}")
    return result


def aggregate(rows: list[dict]) -> dict:
    result = {"n_episodes": len(rows)}
    for metric in METRICS:
        values = [number(row[metric]) for row in rows]
        result[f"{metric}_mean"] = statistics.mean(values)
        result[f"{metric}_std"] = statistics.stdev(values) if len(values) > 1 else 0.0
    return result


def check_aggregate(saved: dict, calculated: dict, context: str) -> None:
    for key, value in calculated.items():
        equal(saved[key], value, f"{context}/{key}")


def check_episode(row: dict, seed: int) -> None:
    require(integer(row["seed"]) == seed, "Не совпадает seed эпизода")
    require(integer(row["steps"]) == 50, "Нужны полные эпизоды по 50 совместных шагов")
    equal(row["local_ratio"], 0.5, "local_ratio итоговой оценки")
    for metric in (*METRICS, "final_coverage_distance"):
        number(row[metric])
    require(number(row["coverage_distance"]) >= 0, "Отрицательное расстояние")
    require(number(row["final_coverage_distance"]) >= 0, "Отрицательное конечное расстояние")
    collisions = integer(row["collision_pairs"])
    require(0 <= collisions <= 150, "Неверный счёт неупорядоченных пар за 50 шагов")
    equal(
        row["team_return"],
        -25 * number(row["coverage_distance"]) - collisions / 3,
        "R = -25 coverage_distance - collision_pairs/3",
    )


def check_image(path: Path, gif=False) -> None:
    from PIL import Image

    require(path.is_file() and path.stat().st_size > 0, f"Нет изображения: {path}")
    with Image.open(path) as image:
        if gif:
            require(image.format == "GIF", f"Не GIF: {path}")
            duration = 0
            for index in range(image.n_frames):
                image.seek(index)
                image.load()
                duration += image.info.get("duration", 0)
            require(duration == 5100, f"GIF должен содержать 51 × 100 мс: {path}")
        else:
            require(image.format == "PNG", f"Не PNG: {path}")
            image.verify()


def load_results(output: Path) -> dict:
    """Cross-check saved artifacts and their raw episode/iteration measurements."""
    summary = read_json(output / "summary.json")
    require(summary.get("complete") is True, "Эксперимент ещё не завершён")
    require(summary.get("smoke") is False, "Smoke не является источником итоговых выводов")
    protocol = summary["protocol"]
    require(protocol == read_json(ROOT / "protocol.json"), "Протокол отличается от protocol.json")
    require(protocol["recorded_before_training"] is True, "Нет предварительно заданной гипотезы")
    require(protocol["training_local_ratios"] == [0.0, 0.5], "Нужен вариант Б1")
    require(protocol["training_seed"] == 42, "Неверный seed обучения")
    require(
        protocol["environment"]
        == {
            "name": "mpe2.simple_spread_v3",
            "interface": "PettingZoo Parallel API",
            "N": 3,
            "max_cycles": 50,
            "continuous_actions": False,
        },
        "Изменена конфигурация среды",
    )
    seeds = protocol["evaluation_seeds"]
    require(len(seeds) >= 10, "Нужно не менее десяти тестовых эпизодов на стратегию")
    require(seeds == list(range(2001, 2021)), "Нужны 20 заранее заданных общих seed")
    require(
        protocol["random_baseline_seeds"] == list(range(1001, 1006)), "Нужны пять baseline seed"
    )
    equal(protocol["evaluation_local_ratio"], 0.5, "протокол оценки")
    equal(summary["evaluation_local_ratio"], 0.5, "summary оценки")
    equal(summary["evaluation_episodes_per_policy"], len(seeds), "число тестовых эпизодов")
    equal(summary["baseline_episodes"], 5, "число baseline эпизодов")
    budget = protocol["training_budget"]
    expected_budget = {
        "environment_steps_per_regime": 100000,
        "expected_agent_steps_per_regime": 300000,
        "count_steps_by": "env_steps",
        "train_batch_size": 2000,
        "rollout_fragment_length": 50,
        "num_epochs": 10,
        "minibatch_size": 300,
        "learning_rate": 0.0003,
        "gamma": 0.99,
        "lambda": 0.95,
        "entropy_coeff": 0.01,
        "clip_param": 0.2,
        "hidden_layers": [64, 64],
        "activation": "tanh",
        "num_env_runners": 0,
        "torch_threads": 2,
        "device": "cpu",
    }
    require(budget == expected_budget, "Не совпадает зафиксированный бюджет или настройки PPO")
    config = read_json(output / "config.json")
    require(config["protocol"] == protocol and config["smoke"] is False, "Не совпадает config.json")
    for name in ("experiment.py", "spread.py", "protocol.json", "pyproject.toml", "uv.lock"):
        require(
            config["source_sha256"][name] == hashlib.sha256((ROOT / name).read_bytes()).hexdigest(),
            f"Изменён код, протокол или зависимости после запуска: {name}",
        )
    environment = summary["environment"]
    require(environment == read_json(output / "environment.json"), "Не совпадает environment.json")
    require(environment["python"].startswith("3.11."), "Нужен Python 3.11")
    for package, version in {
        "mpe2": "1.1.0",
        "pettingzoo": "1.25.0",
        "ray": "2.40.0",
        "torch": "2.5.1",
        "numpy": "1.26.4",
    }.items():
        require(
            environment["packages"][package].split("+", 1)[0] == version,
            f"Несогласованная версия {package}",
        )
    require(
        environment["device"] == "cpu"
        and environment["torch_threads"] == 2
        and environment["remote_env_runners"] == 0
        and environment["deterministic_algorithms"] is True
        and environment["observation_shape"] == [18]
        and environment["action_space"] == "Discrete(5)",
        "Не совпадают условия исполнения/наблюдения/действия",
    )
    training = keyed(summary["training"], "regime", LEARNED)
    histories = {}
    require(summary["identical_initial_weights"] is True, "Разные начальные веса")
    for name, ratio in zip(LEARNED, (0.0, 0.5), strict=True):
        metadata = training[name]
        require(metadata == read_json(output / f"training_{name}.json"), "Разные метаданные PPO")
        equal(metadata["training_local_ratio"], ratio, f"{name}/training_local_ratio")
        equal(metadata["training_seed"], 42, f"{name}/training_seed")
        equal(metadata["env_steps"], 100000, f"{name}/env_steps")
        equal(metadata["agent_steps"], 300000, f"{name}/agent_steps")
        equal(metadata["iterations"], 50, f"{name}/iterations")
        require(integer(metadata["parameters"]) > 0, "Неверное число параметров")
        require(metadata["checkpoint_reload_equal"] is True, "Не проверена загрузка чекпойнта")
        require(
            metadata["final_weights_sha256"] == metadata["restored_weights_sha256"],
            "Весы после загрузки не совпадают",
        )
        for key in ("initial_weights_sha256", "final_weights_sha256"):
            digest = metadata[key]
            require(
                len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "Нет SHA-256"
            )
        checkpoint = (output / metadata["checkpoint"]).resolve()
        require(checkpoint.is_relative_to(output.resolve()), "Чекпойнт вне каталога результатов")
        require((checkpoint / "algorithm_state.pkl").is_file(), "Нет полного RLlib чекпойнта")
        require(metadata == read_json(checkpoint / "completed.json"), "Не завершена стадия PPO")
        history = read_csv(output / f"training_{name}.csv")
        require(len(history) == 50, "Нужны 50 завершённых итераций PPO")
        previous_seconds = 0.0
        for iteration, row in enumerate(history, 1):
            equal(row["iteration"], iteration, f"{name}/iteration")
            equal(row["env_steps"], iteration * 2000, f"{name}/env_steps")
            equal(row["agent_steps"], iteration * 6000, f"{name}/agent_steps")
            equal(row["episode_len_mean"], 50, f"{name}/episode_len_mean")
            number(row["train_team_return"])
            seconds = number(row["seconds"])
            require(seconds >= previous_seconds, "Время обучения должно возрастать")
            previous_seconds = seconds
        require(number(metadata["seconds"]) >= previous_seconds, "Неверное время стадии PPO")
        histories[name] = history
    require(
        training[LEARNED[0]]["initial_weights_sha256"]
        == training[LEARNED[1]]["initial_weights_sha256"],
        "Начальные веса двух режимов не совпадают",
    )
    equal(training[LEARNED[0]]["parameters"], training[LEARNED[1]]["parameters"], "размер сетей")
    episodes = read_csv(output / "evaluation.csv")
    require(len(episodes) == 3 * len(seeds), "Неполная итоговая оценка")
    require({row["policy"] for row in episodes} == set(POLICIES), "Неверный набор стратегий")
    groups = {}
    metrics = {}
    sources = [
        keyed(rows, "policy", POLICIES)
        for rows in (
            summary["metrics"],
            read_json(output / "metrics.json"),
            read_csv(output / "metrics.csv"),
        )
    ]
    for name in POLICIES:
        rows = [row for row in episodes if row["policy"] == name]
        groups[name] = keyed(rows, "seed", [str(seed) for seed in seeds])
        for seed in seeds:
            check_episode(groups[name][str(seed)], seed)
        metrics[name] = aggregate(rows)
        for source in sources:
            check_aggregate(source[name], metrics[name], name)
    baseline = read_csv(output / "random_baseline.csv")
    baseline_by_seed = keyed(baseline, "seed", [str(seed) for seed in range(1001, 1006)])
    for seed in range(1001, 1006):
        check_episode(baseline_by_seed[str(seed)], seed)
    baseline_metrics = aggregate(baseline)
    check_aggregate(
        read_json(output / "random_baseline_summary.json"), baseline_metrics, "baseline"
    )
    paired = keyed(
        read_csv(output / "paired_differences.csv"), "seed", [str(seed) for seed in seeds]
    )
    paired_summary = read_json(output / "paired_summary.json")
    require(paired_summary == summary["paired_differences"], "Не совпадают парные сводки")
    for metric in METRICS:
        differences = []
        for seed in seeds:
            value = number(groups["ppo_mixed"][str(seed)][metric]) - number(
                groups["ppo_global"][str(seed)][metric]
            )
            equal(paired[str(seed)][f"delta_{metric}"], value, f"парная разность/{metric}/{seed}")
            differences.append(value)
        check_aggregate(
            paired_summary[metric],
            {
                "mean_difference": statistics.mean(differences),
                "sample_std": statistics.stdev(differences),
                "mixed_better_episodes": sum(
                    v > 0 if metric == "team_return" else v < 0 for v in differences
                ),
                "n_episodes": len(seeds),
            },
            f"парная сводка/{metric}",
        )
    repeat = read_json(output / "reproducibility.json")
    repeated = keyed(repeat["policies"], "policy", POLICIES)
    for name in POLICIES:
        require(repeated[name]["all_metrics_equal"] is True, f"Не воспроизведена оценка {name}")
        equal(repeated[name]["n_episodes"], len(seeds), "повтор оценки")
    visuals = read_json(output / "visual_analysis.json")
    require(visuals == summary["visual_analysis"], "Не совпадает visual_analysis.json")
    visual_by_name = keyed(visuals, "policy", POLICIES)
    for name in POLICIES:
        row = visual_by_name[name]
        equal(row["seed"], seeds[0], "seed визуального эпизода")
        for metric in ("coverage_distance", "final_coverage_distance", "collision_pairs"):
            equal(row[metric], groups[name][str(seeds[0])][metric], f"визуальный эпизод/{metric}")
        require(row["gif"] == f"replays/{name}_seed{seeds[0]}.gif", "Неверный путь повтора")
        check_image(output / row["gif"], gif=True)
    for filename in ("comparison.png", "training.png"):
        check_image(output / filename)
    critic = read_json(output / "critic_diagnostics.json")
    require(critic["evaluation_seeds"] == seeds, "Диагностика критика: другие тестовые seed")
    equal(critic["gamma"], budget["gamma"], "диагностика критика/gamma")
    critic_rows = keyed(critic["policies"], "policy", LEARNED)
    for name, ratio in zip(LEARNED, (0.0, 0.5), strict=True):
        row = critic_rows[name]
        equal(row["training_local_ratio"], ratio, f"диагностика критика/{name}/ratio")
        equal(row["n_states"], 3 * 50 * len(seeds), f"диагностика критика/{name}/n_states")
        for prefix in ("value", "return_to_go"):
            require(
                number(row[f"{prefix}_min"]) <= number(row[f"{prefix}_max"])
                and number(row[f"{prefix}_std"]) >= 0,
                f"Диагностика критика: неверный диапазон {prefix}",
            )
        require(0 <= number(row["saturated_share"]) <= 1, "Диагностика критика: доля насыщения")
    return {
        "critic": {"vf_clip_param": number(critic["vf_clip_param"]), "rows": critic_rows},
        "summary": summary,
        "metrics": metrics,
        "groups": groups,
        "histories": histories,
        "training": training,
        "paired": paired_summary,
        "baseline": baseline_metrics,
        "repeat": repeat,
        "visuals": visual_by_name,
    }


def contact_sheet(source: Path, destination: Path) -> None:
    """Extract time-based snapshots, accounting for GIF merging of identical frames."""
    from PIL import Image, ImageDraw

    with Image.open(source) as gif:
        frames, elapsed = [], 0
        for index in range(gif.n_frames):
            gif.seek(index)
            duration = gif.info.get("duration", 100)
            frames.append((elapsed, elapsed + duration, gif.convert("RGB").copy()))
            elapsed += duration
        selected = []
        for timestamp in (0, 2500, 5000):
            frame = next(frame for start, end, frame in frames if start <= timestamp < end)
            frame.thumbnail((500, 500))
            selected.append(frame)
        width, height = (
            max(frame.width for frame in selected),
            max(frame.height for frame in selected),
        )
        sheet = Image.new("RGB", (3 * width, height + 30), "white")
        draw = ImageDraw.Draw(sheet)
        for index, (frame, step) in enumerate(zip(selected, (0, 25, 50), strict=True)):
            sheet.paste(frame, (index * width, 30))
            draw.text((index * width + 8, 8), f"step {step}", fill="black")
        destination.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(destination)


def nbsp_int(value) -> str:
    return f"{integer(value):,}".replace(",", "\u00a0")


def pm(row: dict, metric: str) -> str:
    return f"{fmt(row[f'{metric}_mean'])} ± {fmt(row[f'{metric}_std'])}"


ACCESSED = "21.12.2026"
SOURCES = [
    "Мультиагентное обучение : задание к практической работе № 6 по дисциплине "
    "«Технологии анализа данных» / Сибирский федеральный университет. – Красноярск, "
    "2026. – 8 с.",
    "Lowe, R. Multi-Agent Actor-Critic for Mixed Cooperative-Competitive Environments "
    "/ R. Lowe, Y. Wu, A. Tamar [et al.] // Advances in Neural Information Processing "
    "Systems 30 (NIPS 2017). – 2017. – P. 6379–6390. – URL: "
    f"https://arxiv.org/abs/1706.02275 (дата обращения: {ACCESSED}).",
    "MPE2: Multi-Particle Environments : репозиторий программного обеспечения / Farama "
    "Foundation. – Текст : электронный // GitHub. – URL: "
    f"https://github.com/Farama-Foundation/MPE2 (дата обращения: {ACCESSED}).",
    "Terry, J. K. PettingZoo: Gym for Multi-Agent Reinforcement Learning / J. K. Terry, "
    "B. Black, N. Grammel [et al.] // Advances in Neural Information Processing Systems 34 "
    "(NeurIPS 2021). – 2021. – P. 15032–15043. – URL: https://arxiv.org/abs/2009.14471 "
    f"(дата обращения: {ACCESSED}).",
    "Parallel API. – Текст : электронный // PettingZoo Documentation. – URL: "
    f"https://pettingzoo.farama.org/api/parallel/ (дата обращения: {ACCESSED}).",
    "Schulman, J. Proximal Policy Optimization Algorithms / J. Schulman, F. Wolski, "
    "P. Dhariwal [et al.]. – 2017. – arXiv:1707.06347. – URL: "
    f"https://arxiv.org/abs/1707.06347 (дата обращения: {ACCESSED}).",
    "Liang, E. RLlib: Abstractions for Distributed Reinforcement Learning / E. Liang, "
    "R. Liaw, R. Nishihara [et al.] // Proceedings of the 35th International Conference "
    "on Machine Learning (ICML 2018). – 2018. – P. 3053–3062. – URL: "
    f"https://arxiv.org/abs/1712.09381 (дата обращения: {ACCESSED}).",
    "RLlib: Industry-Grade, Scalable Reinforcement Learning. – Текст : электронный // "
    "Ray 2.40.0 Documentation. – URL: https://docs.ray.io/en/releases-2.40.0/rllib/ "
    f"(дата обращения: {ACCESSED}).",
    "Schulman, J. High-Dimensional Continuous Control Using Generalized Advantage "
    "Estimation / J. Schulman, P. Moritz, S. Levine [et al.]. – 2015. – arXiv:1506.02438. "
    f"– URL: https://arxiv.org/abs/1506.02438 (дата обращения: {ACCESSED}).",
]


def build_blocks(data: dict, output: Path) -> list[tuple]:
    """Report content as format-neutral blocks shared by REPORT.md and the DOCX."""
    summary, metrics = data["summary"], data["metrics"]
    protocol, environment = summary["protocol"], summary["environment"]
    paired, training = data["paired"], data["training"]
    blocks: list[tuple] = []
    count = {"table": 0, "figure": 0, "formula": 0}

    def upcoming(kind: str) -> int:
        return count[kind] + 1

    def heading(text):
        blocks.append(("heading", text))

    def paragraph(text):
        blocks.append(("paragraph", text))

    def items(entries):
        blocks.append(("list", list(entries)))

    def table(caption, headers, rows, widths=None):
        count["table"] += 1
        blocks.append(("table", count["table"], caption, headers, rows, widths))

    def figure(path, caption):
        count["figure"] += 1
        blocks.append(("image", count["figure"], path, caption))

    def formula(expression, where=()):
        count["formula"] += 1
        blocks.append(("formula", count["formula"], expression, list(where)))

    seeds = protocol["evaluation_seeds"]
    n_seeds = len(seeds)

    heading("1 Цель и задачи работы")
    paragraph(
        "Цель работы – исследовать поведение нескольких взаимодействующих агентов, освоить "
        "методы программного управления и обучения с подкреплением, спланировать "
        "воспроизводимый эксперимент и обосновать выводы численными результатами [1]."
    )
    paragraph(
        "Выполнен вариант Б1 «Командная награда». Используется кооперативная среда "
        "Simple Spread [2] из библиотеки MPE2 [3] с интерфейсом PettingZoo Parallel API "
        "[4; 5]. Три агента должны распределиться по трём целевым точкам, избегая "
        "столкновений. Политики обучаются алгоритмом проксимальной оптимизации стратегии "
        "(Proximal Policy Optimization, PPO) [6] из библиотеки Ray RLlib [7; 8]. "
        "Сравниваются два режима обучения, различающиеся только параметром local_ratio "
        "(доля локальной составляющей награды): 0,0 и 0,5. Контролем служит стратегия "
        "Random – равномерно случайные дискретные действия."
    )
    paragraph("Для достижения цели решены следующие задачи:")
    items(
        [
            "зафиксировать гипотезу, тестовые значения seed (начальные значения генератора "
            "псевдослучайных чисел) и бюджет обучения до запуска опыта",
            "выполнить контрольную серию случайных действий на пяти seed",
            "обучить PPO с общей политикой при local_ratio = 0,0 и local_ratio = 0,5 "
            "в одинаковых условиях",
            f"оценить обе политики и Random на {n_seeds} общих новых seed при единой "
            "тестовой конфигурации local_ratio = 0,5",
            "сравнить награду, качество покрытия целей и число столкновений, "
            "проанализировать визуальные эпизоды и проверить гипотезу",
        ]
    )

    heading("2 Гипотеза и протокол эксперимента")
    hypothesis_text = re.sub(r"(\d)\.(\d)", r"\1,\2", protocol["hypothesis"])
    paragraph(f"Гипотеза, записанная до обучения: {hypothesis_text}")
    paragraph(
        "Гипотеза и протокол сохранены в файле protocol.json до запуска обучения. "
        "Между режимами меняется только local_ratio обучения: начальные веса идентичны "
        "(совпадение проверено по хэшу SHA-256), seed обучения равен 42, архитектура, "
        "бюджет и настройки PPO одинаковы. Для оценки берётся финальный чекпойнт после "
        "фиксированного бюджета, а не лучший по тестовой награде; тестовые seed в выборе "
        f"модели не участвуют. Параметры протокола приведены в таблице {upcoming('table')}."
    )
    table(
        "Параметры среды, обучения и оценки",
        ["Параметр", "Значение"],
        [
            ["Среда", "mpe2.simple_spread_v3, PettingZoo Parallel API"],
            ["Эпизод", "3 агента, 3 цели, 50 совместных шагов, дискретные действия"],
            ["Награда обучения", "PPO global: local_ratio = 0,0; PPO mixed: local_ratio = 0,5"],
            [
                "Бюджет на режим",
                "100\u00a0000 шагов среды = 300\u00a0000 переходов агентов, 50 итераций",
            ],
            ["Пакет обучения / фрагмент", "2000 / 50 шагов среды"],
            ["Стохастический градиентный спуск", "10 эпох, мини-пакет 300 переходов агентов"],
            ["Скорость обучения", "0,0003"],
            ["Коэффициент дисконтирования γ", "0,99"],
            ["Параметр GAE λ", "0,95"],
            ["Порог отсечения PPO", "0,2"],
            ["Коэффициент энтропии", "0,01"],
            ["Нейронные сети", "общая политика MLP 64–64, tanh; отдельная сеть ценности 64–64"],
            ["Вычисления", "CPU, 2 потока Torch, без удалённых исполнителей среды"],
            ["Контрольная серия Random", "5 seed: 1001–1005, отдельно от итоговой оценки"],
            [
                "Итоговая оценка",
                f"{n_seeds} общих seed: {seeds[0]}–{seeds[-1]}, local_ratio = 0,5 для всех "
                "стратегий",
            ],
            ["Выбор действий при оценке", "PPO – наиболее вероятное действие; Random – равномерно"],
        ],
        widths=(6.5, 10.5),
    )

    heading("3 Наблюдения, действия и организация обучения")
    paragraph(
        "Вектор наблюдения агента содержит 18 чисел: собственную скорость (2), позицию (2), "
        "относительные позиции трёх целей (6), двух других агентов (4) и их сообщения (4). "
        "Пространство действий Discrete(5): 0 – без действия, 1 – влево, 2 – вправо, "
        "3 – вниз, 4 – вверх. Parallel API принимает словарь действий всех активных агентов "
        "за один совместный шаг. Поэтому различаются два счётчика опыта: шаги среды "
        "(env_steps) и переходы отдельных агентов (agent_steps), которых на каждом шаге три."
    )
    paragraph(
        "Все три агента используют одну общую политику shared без идентификатора агента "
        "на входе (разделение параметров). Сеть ценности той же ширины отделена от "
        "политики; на вход обеим сетям подаются только локальные наблюдения агента, "
        "централизованный критик не применяется. Разделение параметров сокращает число "
        "обучаемых весов и использует опыт всех трёх агентов, но не передаёт политике "
        "действия соседей."
    )
    paragraph(
        "PPO обновляет политику по ограниченной (clipped) суррогатной целевой функции [6]; "
        "преимущество действий оценивается методом обобщённой оценки преимущества "
        "(Generalized Advantage Estimation, GAE) [9] с помощью сети ценности. Энтропийная "
        "добавка поддерживает исследование при обучении. При тестировании исследование "
        "отключено (explore = False), поэтому оценка фиксированного чекпойнта "
        "детерминирована."
    )

    heading("4 Функция награды и показатели поведения")
    paragraph(
        "Сумма расстояний от каждой цели до ближайшего агента на шаге t вычисляется "
        f"по формуле ({upcoming('formula')})."
    )
    formula(
        "D_{t} = Σ_{l} min_{i} ‖p_{i}(t) − q_{l}‖,",
        [
            ("p_{i}(t)", "позиция агента i на шаге t"),
            ("q_{l}", "позиция цели l"),
        ],
    )
    paragraph(
        f"Число пересекающихся пар агентов на шаге t определяется по формуле ({upcoming('formula')})."
    )
    formula(
        "C_{t} = Σ_{i<j} I(‖p_{i}(t) − p_{j}(t)‖ < r_{i} + r_{j}),",
        [
            ("I(·)", "индикатор: 1, если условие выполнено, иначе 0"),
            ("r_{i}", "радиус агента i"),
        ],
    )
    paragraph(
        f"Среда возвращает агенту i награду по формуле ({upcoming('formula')}). "
        "Глобальная составляющая поощряет уменьшение расстояний до целей, локальная "
        "штрафует контакт с соседями; столкновения агента с самим собой не учитываются."
    )
    formula(
        "r_{i}(t) = −(1 − a)·D_{t} − a·c_{i}(t),",
        [
            ("a", "параметр local_ratio"),
            ("c_{i}(t)", "число других агентов, пересекающихся с агентом i на шаге t"),
        ],
    )
    paragraph(
        "Для сравнения стратегий используются три показателя эпизода. Командная награда "
        f"R вычисляется по формуле ({upcoming('formula')}): награды усредняются по трём "
        "агентам, затем суммируются по 50 шагам. RLlib записывает в журнал сумму наград "
        "агентов, поэтому при сохранении кривой обучения она делится на 3."
    )
    formula("R = Σ_{t=1}^{50} (1/3)·Σ_{i} r_{i}(t).")
    paragraph(
        f"Качество покрытия целей D̄ определяется по формуле ({upcoming('formula')}) как "
        "среднее D_{t} по состояниям после каждого совместного шага. Меньшее значение "
        "лучше; это расстояние, а не процент покрытия и не число занятых целей."
    )
    formula("D̄ = (1/50)·Σ_{t=1}^{50} D_{t}.")
    paragraph(
        f"Число столкновений C вычисляется по формуле ({upcoming('formula')}): каждая "
        "неупорядоченная пара учитывается один раз на шаге, поэтому длительный контакт "
        "засчитывается на каждом шаге. C не равно числу отдельных аварий или числу "
        "столкнувшихся агентов; максимум равен 150."
    )
    formula("C = Σ_{t=1}^{50} C_{t}.")
    paragraph(
        f"При a = 0,5 и 50 шагах из формул (3)–(6) следует связь ({upcoming('formula')}), "
        "которая проверяется генератором отчёта для каждого тестового эпизода."
    )
    formula("R = −25·D̄ − C/3.")
    paragraph(
        "Все итоговые стратегии оцениваются с одной и той же наградой при a = 0,5, поэтому "
        "различия отражают поведение, а не формулу оценки. Средние значения и выборочное "
        "среднеквадратическое отклонение (СКО, с поправкой n − 1) рассчитываются "
        "по эпизодам, а не по отдельным агентам. Награды обучения при разных a имеют "
        "разный масштаб и напрямую не сравниваются."
    )

    heading("5 Программная среда и сохранение моделей")
    paragraph(
        f"Фактические версии программного обеспечения приведены в таблице {upcoming('table')}."
    )
    table(
        "Программная среда эксперимента",
        ["Компонент", "Версия или значение"],
        [
            ["Python", environment["python"]],
            *[[name, version] for name, version in environment["packages"].items()],
            ["Операционная система", environment["platform"]],
            ["Процессор", environment["cpu"]],
            ["Интерфейс RLlib", "старый API: RLModule/Learner и ConnectorV2 отключены"],
        ],
        widths=(6.5, 10.5),
    )
    paragraph(
        "Версия MPE2 1.1.0 закреплена намеренно: она содержит simple_spread_v3, а в версии "
        "1.2.0 этого модуля нет; переход на v4 изменил бы задание. Объект Algorithm "
        "работает локально, без ray.init, кластера Ray и удалённых акторов. Включены "
        "детерминированные алгоритмы Torch. Полный чекпойнт RLlib сохраняется вместе "
        "с метаданными, политика shared загружается методом Policy.from_checkpoint; хэши "
        "весов до сохранения и после загрузки совпадают. Фактический объём и время "
        f"обучения приведены в таблице {upcoming('table')}."
    )
    table(
        "Фактический объём обучения",
        ["Режим", "Шаги среды", "Переходы агентов", "Итерации", "Параметры", "Время, с"],
        [
            [
                LABELS[name],
                nbsp_int(row["env_steps"]),
                nbsp_int(row["agent_steps"]),
                row["iterations"],
                nbsp_int(row["parameters"]),
                fmt(row["seconds"], 1),
            ]
            for name, row in training.items()
        ],
        widths=(3.4, 2.5, 2.9, 2.6, 2.8, 2.8),
    )

    heading("6 Контрольная серия и обучение")
    baseline = data["baseline"]
    paragraph(
        "Предварительная серия Random на пяти seed дала R = "
        f"{pm(baseline, 'team_return')}, D̄ = {pm(baseline, 'coverage_distance')}, "
        f"C = {pm(baseline, 'collision_pairs')} (среднее ± СКО по эпизодам). Это "
        "отдельная контрольная серия; на итоговых тестовых seed Random оценивается заново."
    )
    paragraph(
        f"Кривые обучения обоих режимов представлены на рисунке {upcoming('figure')}. По оси "
        "абсцисс отложены накопленные шаги среды, по оси ординат – сглаженная RLlib "
        "командная награда обучения."
    )
    figure(output / "training.png", "Кривые обучения PPO при local_ratio = 0,0 и 0,5")
    paragraph(
        "Уровни кривых двух режимов несопоставимы, поскольку функции награды обучения "
        "различны. Рост кривой не доказывает улучшения покрытия или превосходства одного "
        "режима над другим: выводы делаются только по независимой оценке."
    )

    heading("7 Итоговая независимая оценка")
    paragraph(
        f"Результаты оценки трёх стратегий на {n_seeds} общих seed приведены в таблице "
        f"{upcoming('table')} и на рисунке {upcoming('figure')}. Для R лучше большее "
        "значение, для D̄ и C – меньшее."
    )
    results_table = upcoming("table")
    table(
        "Результаты итоговой оценки (среднее ± СКО по эпизодам)",
        ["Стратегия", "Эпизоды", "Награда R", "Покрытие D̄", "Столкновения C"],
        [
            [
                LABELS[name],
                metrics[name]["n_episodes"],
                *[pm(metrics[name], metric) for metric in METRICS],
            ]
            for name in POLICIES
        ],
        widths=(4.0, 2.2, 3.8, 3.4, 3.6),
    )
    figure(
        output / "comparison.png",
        f"Сравнение стратегий на {n_seeds} общих тестовых seed",
    )
    for name in LEARNED:
        delta = {
            metric: metrics[name][f"{metric}_mean"] - metrics["random"][f"{metric}_mean"]
            for metric in METRICS
        }
        paragraph(
            f"Разность «{LABELS[name]} минус Random» на тех же seed: "
            f"ΔR = {fmt(delta['team_return'], sign=True)}, "
            f"ΔD̄ = {fmt(delta['coverage_distance'], sign=True)}, "
            f"ΔC = {fmt(delta['collision_pairs'], sign=True)}."
        )

    heading("8 Парное сравнение и проверка гипотезы")
    paragraph(
        "Обе PPO-политики оценены на одних и тех же seed, поэтому для каждого seed "
        "вычислена разность «mixed минус global». Сводка разностей приведена в таблице "
        f"{upcoming('table')}; seed засчитывается в пользу mixed только при строгом "
        "улучшении."
    )
    metric_names = {
        "team_return": "Награда R",
        "coverage_distance": "Покрытие D̄",
        "collision_pairs": "Столкновения C",
    }
    table(
        "Парные разности «mixed минус global»",
        ["Показатель", "Средняя разность", "СКО разностей", f"Mixed лучше, seed из {n_seeds}"],
        [
            [
                metric_names[metric],
                fmt(row["mean_difference"], sign=True),
                fmt(row["sample_std"]),
                f"{row['mixed_better_episodes']}",
            ]
            for metric, row in paired.items()
        ],
        widths=(4.4, 4.0, 3.8, 4.8),
    )
    dc = paired["collision_pairs"]["mean_difference"]
    dd = paired["coverage_distance"]["mean_difference"]
    collision_result = "меньше" if dc < 0 else "больше" if dc > 0 else "столько же"
    coverage_result = "хуже" if dd > 0 else "лучше" if dd < 0 else "такое же"
    hypothesis_holds = dc < 0 and dd > 0
    hypothesis = "наблюдается" if hypothesis_holds else "наблюдается не полностью"
    paragraph(
        f"В среднем у mixed столкновений {collision_result} (ΔC = {fmt(dc, sign=True)}), "
        f"а покрытие {coverage_result} (ΔD̄ = {fmt(dd, sign=True)}). Предсказанный "
        f"компромисс «меньше столкновений, но хуже покрытие» {hypothesis} в этой серии. "
        "Это описание полученных разностей, а не доказательство причинного механизма "
        "или статистической значимости."
    )
    paragraph(
        "Парность устраняет различие начальных условий между сравниваемыми стратегиями, "
        f"а СКО разностей описывает неоднородность эффекта по начальным условиям. {n_seeds} "
        f"тестовых seed – это не {n_seeds} независимых обучений: каждая PPO-политика "
        "обучена один раз с seed 42. Проверка значимости не выполнялась; устойчивость "
        "к другим инициализациям обучения неизвестна."
    )

    heading("9 Анализ визуальных эпизодов")
    first = upcoming("figure")
    paragraph(
        f"Для каждой стратегии сохранён эпизод с одним и тем же seed {seeds[0]}: начальное "
        "состояние и 50 шагов. На рисунках "
        f"{first}–{first + len(POLICIES) - 1} приведены кадры шагов 0, 25 и 50, "
        "извлечённые из анимаций этих эпизодов. Эпизод не подбирался по результату. "
        "Численные характеристики взяты из того же эпизода; по отдельным кадрам нельзя "
        "установить число контактов за весь эпизод или устойчивую специализацию агентов."
    )
    for name in POLICIES:
        visual = data["visuals"][name]
        image_path = ROOT / "report" / "figures" / f"{name}_seed{seeds[0]}.png"
        contact_sheet(output / visual["gif"], image_path)
        figure(image_path, f"Эпизод {LABELS[name]}, seed {seeds[0]}, шаги 0, 25 и 50")
        final, average = (
            number(visual["final_coverage_distance"]),
            number(visual["coverage_distance"]),
        )
        trend = (
            "ниже среднего по эпизоду"
            if final < average
            else "выше среднего по эпизоду"
            if final > average
            else "равна среднему по эпизоду"
        )
        collisions = integer(visual["collision_pairs"])
        paragraph(
            f"{LABELS[name]}: D̄ = {fmt(average)}, конечная сумма расстояний "
            f"D_{{50}} = {fmt(final)}, C = {collisions}. Конечная сумма расстояний {trend}; "
            "это сравнение конечного состояния со средним, а не доказательство монотонного "
            "сближения с целями. "
            + (
                "Пересечения агентов на измеренных шагах не зарегистрированы."
                if collisions == 0
                else "На измеренных шагах зарегистрированы пересечения пар агентов; "
                "показатель не различает длительный контакт и повторные сближения."
            )
            + f" Полная анимация: {os.path.relpath(output / visual['gif'], ROOT)}."
        )
        if visual.get("qualitative_observation"):
            note = visual["qualitative_observation"]
            paragraph(f"Наблюдение автора при просмотре анимации: {note[0].lower()}{note[1:]}")
    global_first, mixed_first = (data["visuals"][name] for name in LEARNED)
    visual_dd = number(mixed_first["coverage_distance"]) - number(global_first["coverage_distance"])
    visual_dc = number(mixed_first["collision_pairs"]) - number(global_first["collision_pairs"])
    paragraph(
        f"В визуальном эпизоде разность «mixed минус global» составляет "
        f"ΔD̄ = {fmt(visual_dd, sign=True)}, ΔC = {fmt(visual_dc, 0, sign=True)}. Этот "
        f"частный результат дополняет, но не заменяет оценку по {n_seeds} эпизодам "
        f"из таблицы {results_table}."
    )

    heading("10 Воспроизводимость и ограничения")
    paragraph(
        f"Повторная оценка тех же сохранённых чекпойнтов на тех же {n_seeds} seed дала "
        "полное совпадение показателей для Random и обеих PPO-политик (файл "
        "reproducibility.json). Это проверка детерминированности оценки и загрузки "
        "моделей, а не независимый повтор обучения. Одинаковые начальные веса и равные "
        "бюджеты проверены отдельно. Режим --resume повторно использует только "
        "завершённые стадии при совпадении хэшей SHA-256 кода, lock-файла и протокола."
    )
    critic = data["critic"]
    gamma = protocol["training_budget"]["gamma"]
    states = critic["rows"][LEARNED[0]]["n_states"]
    paragraph(
        "Дополнительно проверена сеть ценности (критик) обученных политик: скрипт "
        "critic_check.py проигрывает собственные тестовые эпизоды каждой политики "
        f"на тех же {n_seeds} seed и сохраняет результат в critic_diagnostics.json. "
        f"Для {states} состояний агентов сравнивались выход критика V(s) и фактическая "
        f"дисконтированная будущая награда (γ = {fmt(gamma, 2)}) при награде, с которой "
        f"обучалась политика. Результаты приведены в таблице {upcoming('table')}."
    )
    table(
        "Диагностика сети ценности обученных политик",
        [
            "Режим",
            "V(s), мин … макс",
            "СКО V(s)",
            "Будущая награда, мин … макс",
            "СКО будущей награды",
            "Насыщение нейронов, %",
        ],
        [
            [
                LABELS[name],
                f"{fmt(row['value_min'], 2)} … {fmt(row['value_max'], 2)}",
                fmt(row["value_std"], 4),
                f"{fmt(row['return_to_go_min'], 1)} … {fmt(row['return_to_go_max'], 1)}",
                fmt(row["return_to_go_std"], 1),
                fmt(100 * number(row["saturated_share"]), 1),
            ]
            for name, row in critic["rows"].items()
        ],
        widths=(2.4, 3.8, 2.0, 3.8, 2.4, 2.6),
    )
    fixed_points = {
        name: number(data["histories"][name][-1]["train_team_return"]) / 50 / (1 - gamma)
        for name in LEARNED
    }
    paragraph(
        "Критик выродился в константу: на всех состояниях он выдаёт практически одно и то "
        "же число, тогда как фактическая будущая награда меняется в широких пределах, а все "
        "нейроны последнего скрытого слоя критика находятся в насыщении tanh "
        "(|h| > 0,99). Значение константы близко к r̄/(1 − γ), где r̄ – средняя награда "
        "агента на шаге в последней итерации обучения: "
        + "; ".join(
            f"{LABELS[name]}: {fmt(fixed_points[name], 1)} при наблюдаемом "
            f"{fmt(critic['rows'][name]['value_min'], 1)}"
            for name in LEARNED
        )
        + ". Это согласуется с тем, что эпизод Simple Spread всегда обрывается по лимиту "
        "50 шагов, а RLlib для оборванного эпизода подставляет в цель обучения оценку V "
        "последнего состояния, как для бесконечного эпизода; номера шага в наблюдении нет. "
        "Вероятный дополнительный фактор – ограничение ошибки критика "
        f"vf_clip_param = {fmt(critic['vf_clip_param'], 0)} при масштабе наград в десятки "
        "единиц: при квадратичной ошибке больше этого порога градиент критика равен нулю. "
        "Причины отдельным экспериментом не проверялись."
    )
    paragraph(
        "При постоянном V(s) преимущество A_{t} сводится к взвешенной сумме будущих наград "
        "за вычетом постоянной величины, и PPO работает как градиент стратегии с постоянной "
        "базовой линией. Сигнал обучения сохраняется, поэтому обе политики превзошли "
        "Random, но становится более шумным и хуже указывает, какой именно ход был удачным. "
        "Это вероятная причина того, что ни одна политика не научилась надёжно занимать "
        "все три цели. На сравнение режимов недостаток влияет одинаково, поскольку "
        "присутствует в обоих. Для исправления следует нормировать награды, увеличить "
        "vf_clip_param или добавить в наблюдение оставшееся время эпизода."
    )
    paragraph(
        "Выводы ограничены средой Simple Spread v3, общей политикой, одним seed обучения "
        "и бюджетом 100\u00a0000 шагов среды на режим. Малая сеть и ограниченное "
        "исследование могут не найти согласованного распределения целей. Расстояния "
        "и контакты не исчерпывают качество кооперации. Время обучения зависит от "
        "загрузки процессора и не является сравнением производительности. Для обобщения "
        "нужны несколько независимых seed обучения, больший бюджет и статистическая "
        "проверка гипотезы."
    )
    paragraph("Эксперимент и отчёт воспроизводятся из каталога 6laba следующими командами:")
    blocks.append(
        (
            "code",
            "uv sync --locked\n"
            "uv run --locked python experiment.py\n"
            "uv run --locked python critic_check.py\n"
            "uv run --locked python report.py --output ./output\n"
            "uv run --locked pytest -q",
        )
    )
    paragraph(
        "Генератор отчёта не запускает обучение и отказывается от неполных, "
        "несогласованных или пробных (smoke) результатов: метрики пересчитываются "
        "из сырых эпизодов, сводки и парные разности сверяются с сохранёнными файлами."
    )

    heading("11 Выводы")
    random_r = metrics["random"]["team_return_mean"]
    learned_better = [name for name in LEARNED if metrics[name]["team_return_mean"] > random_r]
    paragraph(
        (
            "Обе PPO-политики превзошли"
            if len(learned_better) == len(LEARNED)
            else "Не все PPO-политики превзошли"
        )
        + f" Random по средней командной награде на {n_seeds} новых seed "
        f"(Random: R = {fmt(random_r)}; PPO global: "
        f"{fmt(metrics['ppo_global']['team_return_mean'])}; PPO mixed: "
        f"{fmt(metrics['ppo_mixed']['team_return_mean'])})."
    )
    paragraph(
        "Влияние настройки вознаграждения обнаружено: при обучении с local_ratio = 0,5 "
        f"среднее число столкновений {collision_result}, чем при local_ratio = 0,0 "
        f"(ΔC = {fmt(dc, sign=True)}, mixed лучше на "
        f"{paired['collision_pairs']['mixed_better_episodes']} из {n_seeds} seed), "
        f"а покрытие {coverage_result} (ΔD̄ = {fmt(dd, sign=True)}, mixed лучше на "
        f"{paired['coverage_distance']['mixed_better_episodes']} из {n_seeds} seed). "
        f"Гипотеза о компромиссе {'подтверждается' if hypothesis_holds else 'подтверждается не полностью'} "
        "в данной серии."
        if dc != 0 or dd != 0
        else "Влияние настройки вознаграждения на средние показатели не обнаружено."
    )
    paragraph(
        "Постоянными удерживались среда и её параметры, начальные веса, seed обучения, "
        "архитектура, бюджет, настройки PPO, тестовые seed и тестовая награда; менялся "
        "только local_ratio обучения. Устойчивость отличия оценена только по начальным "
        f"условиям ({n_seeds} seed) для одного обучения на режим; устойчивость "
        "к повторным обучениям не проверялась. Сеть ценности в обоих режимах выродилась "
        "в константу, поэтому обучение опиралось на более шумный сигнал; полученные "
        "политики следует считать результатом ограниченного обучения, а не пределом "
        "возможностей PPO в этой задаче."
    )
    blocks.append(("sources", SOURCES))
    return blocks


def plain(text: str) -> str:
    """Formula markup to plain text: X_{ab} -> X_ab."""
    return text.replace("_{", "_").replace("^{", "^").replace("}", "")


def markdown(blocks: list[tuple]) -> str:
    lines = [f"# Практическая работа № 6. {TOPIC}", ""]
    for kind, *values in blocks:
        if kind == "heading":
            lines += [f"## {values[0]}", ""]
        elif kind == "paragraph":
            lines += [plain(values[0]), ""]
        elif kind == "list":
            entries = values[0]
            lines += [
                f"- {entry}{'.' if index == len(entries) - 1 else ';'}"
                for index, entry in enumerate(entries)
            ] + [""]
        elif kind == "formula":
            number_, expression, where = values
            lines += [f"`{plain(expression)}` ({number_})", ""]
            if where:
                lines += [
                    f"{'где ' if index == 0 else ''}{plain(symbol)} – {text}"
                    f"{'.' if index == len(where) - 1 else ';'}  "
                    for index, (symbol, text) in enumerate(where)
                ] + [""]
        elif kind == "code":
            lines += ["```bash", values[0], "```", ""]
        elif kind == "image":
            number_, path, caption = values
            relative = quote(os.path.relpath(path, ROOT), safe="/ .:").replace(" ", "%20")
            lines += [f"![Рисунок {number_} – {caption}]({relative})", ""]
            lines += [f"*Рисунок {number_} – {caption}*", ""]
        elif kind == "table":
            number_, caption, headers, rows, _ = values
            lines += [f"Таблица {number_} – {caption}", ""]
            for row in [headers, ["---"] * len(headers), *rows]:
                lines.append(
                    "| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |"
                )
            lines.append("")
        elif kind == "sources":
            lines += ["## Список использованных источников", ""]
            lines += [f"{index}. {entry}" for index, entry in enumerate(values[0], 1)] + [""]
    return "\n".join(lines)


def write_docx(blocks: list[tuple], metadata: dict, destination: Path) -> None:
    """Lay out the report by СТУ 7.5–07–2021 (title page by appendix М)."""
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    font_name = "Times New Roman"
    line = Pt(21)  # one blank line of 14 pt text at 1.5 spacing
    doc = Document()

    def set_fonts(rpr, name=font_name):
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.insert(0, fonts)
        for attribute in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{attribute}"), None)
        for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
            fonts.set(qn(f"w:{attribute}"), name)

    defaults = doc.styles.element.find(qn("w:docDefaults"))
    default_rpr = defaults.find(qn("w:rPrDefault")).find(qn("w:rPr"))
    set_fonts(default_rpr)
    language = default_rpr.find(qn("w:lang"))
    if language is None:
        language = OxmlElement("w:lang")
        default_rpr.append(language)
    language.set(qn("w:val"), "ru-RU")

    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2)
    section.left_margin, section.right_margin = Cm(3), Cm(1)
    section.footer_distance = Cm(1)
    section.different_first_page_header_footer = True
    text_width = 17.0

    normal = doc.styles["Normal"]
    set_fonts(normal.element.get_or_add_rPr())
    normal.font.size = Pt(14)
    normal_format = normal.paragraph_format
    normal_format.line_spacing = 1.5
    normal_format.first_line_indent = Cm(1.25)
    normal_format.space_before = normal_format.space_after = Pt(0)
    normal_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal_format.widow_control = True

    heading_style = doc.styles["Heading 1"]
    heading_rpr = heading_style.element.get_or_add_rPr()
    set_fonts(heading_rpr)
    color = heading_rpr.find(qn("w:color"))
    if color is not None:
        for attribute in ("themeColor", "themeShade", "themeTint"):
            color.attrib.pop(qn(f"w:{attribute}"), None)
    heading_style.font.size, heading_style.font.bold = Pt(14), True
    heading_style.font.italic = False
    heading_style.font.color.rgb = RGBColor(0, 0, 0)
    heading_format = heading_style.paragraph_format
    heading_format.first_line_indent = Cm(1.25)
    heading_format.left_indent = Cm(0)
    heading_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    heading_format.line_spacing = 1.5
    heading_format.space_before = heading_format.space_after = line
    heading_format.keep_with_next = True

    def run_text(paragraph, text, size=None, bold=False, italic=False, mono=False):
        """Add text, turning _{...} and ^{...} into subscript and superscript runs."""
        for part in re.split(r"([_^]\{[^}]*\})", text):
            if not part:
                continue
            script = part[0] if re.fullmatch(r"[_^]\{[^}]*\}", part) else ""
            run = paragraph.add_run(part[2:-1] if script else part)
            run.bold, run.italic = bold, italic
            if size:
                run.font.size = Pt(size)
            if mono:
                set_fonts(run._r.get_or_add_rPr(), "Courier New")
            if script == "_":
                run.font.subscript = True
            elif script == "^":
                run.font.superscript = True

    def para(
        text="",
        align=None,
        indent=True,
        size=None,
        bold=False,
        spacing=None,
        before=0,
        after=0,
        keep=False,
    ):
        p = doc.add_paragraph()
        p_format = p.paragraph_format
        if align is not None:
            p.alignment = align
        if not indent:
            p_format.first_line_indent = Cm(0)
        if spacing is not None:
            p_format.line_spacing = spacing
        p_format.space_before, p_format.space_after = Pt(before), Pt(after)
        p_format.keep_with_next = keep
        if text:
            run_text(p, text, size=size, bold=bold)
        return p

    def border(element_pr, edge, value="single", size=4):
        tag = "w:tcBorders" if element_pr.tag == qn("w:tcPr") else "w:pBdr"
        borders = element_pr.find(qn(tag))
        if borders is None:
            borders = OxmlElement(tag)
            element_pr.append(borders)
        mark = OxmlElement(f"w:{edge}")
        for key, val in (("val", value), ("sz", str(size)), ("space", "0"), ("color", "000000")):
            mark.set(qn(f"w:{key}"), val)
        borders.append(mark)

    # Footer: page number at bottom centre, TNR 14, no number on the title page.
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.paragraph_format.first_line_indent = Cm(0)
    footer.paragraph_format.line_spacing = 1.0
    page_run = footer.add_run()
    set_fonts(page_run._r.get_or_add_rPr())
    page_run.font.size = Pt(14)
    for kind, text in (("begin", None), ("instr", "PAGE"), ("end", None)):
        if kind == "instr":
            element = OxmlElement("w:instrText")
            element.set(qn("xml:space"), "preserve")
            element.text = text
        else:
            element = OxmlElement("w:fldChar")
            element.set(qn("w:fldCharType"), kind)
        page_run._r.append(element)

    # Title page, СТУ 7.5–07–2021, appendix М.
    meta = metadata["meta"]
    center = WD_ALIGN_PARAGRAPH.CENTER

    def title(text, size=14, bold=False, after=0, before=0, underline=False):
        p = para(align=center, indent=False, spacing=1.0, before=before, after=after)
        run = p.add_run(text)
        run.font.size, run.bold, run.underline = Pt(size), bold, underline
        return p

    def labelled(text, label, before=0, after=0):
        p = title(text, before=before)
        border(p._p.get_or_add_pPr(), "bottom")
        title(label, size=10, after=after)

    title("Министерство науки и высшего образования РФ")
    title("Федеральное государственное автономное")
    title("образовательное учреждение высшего образования")
    title("«СИБИРСКИЙ ФЕДЕРАЛЬНЫЙ УНИВЕРСИТЕТ»", bold=True)
    labelled("Институт космических и информационных технологий", "институт", before=12)
    labelled("Кафедра «Программная инженерия»", "кафедра", before=6)
    title(metadata["kinds"]["практическая"]["meta"]["document_type"], bold=True, before=130)
    labelled(TOPIC_TITLE, "тема", before=24)

    signatures = doc.add_table(rows=4, cols=4)
    signatures.alignment = WD_TABLE_ALIGNMENT.CENTER
    signatures.autofit = False
    rows = [
        ["Преподаватель", "", "", meta["teacher"]],
        ["", "", "подпись, дата", "инициалы, фамилия"],
        ["Студент", f"{meta['group']}, {meta['record_book']}", "", meta["student"]],
        ["", "номер группы, зачетной книжки", "подпись, дата", "инициалы, фамилия"],
    ]
    widths = (3.6, 5.4, 3.6, 4.4)
    for column, width in zip(signatures.columns, widths, strict=True):
        column.width = Cm(width)
    for row_index, (row, texts) in enumerate(zip(signatures.rows, rows, strict=True)):
        for col_index, (cell, text) in enumerate(zip(row.cells, texts, strict=True)):
            cell.width = Cm(widths[col_index])
            p = cell.paragraphs[0]
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_before = Pt(18 if row_index in (0, 2) else 0)
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if col_index == 0 else center
            run = p.add_run(text)
            run.font.size = Pt(14 if row_index in (0, 2) else 10)
            if row_index in (0, 2) and col_index > 0 and not (row_index == 0 and col_index == 1):
                border(cell._tc.get_or_add_tcPr(), "bottom")
    title(f"{meta['city']} {meta['year']}", before=255)

    # The main part starts on a new page; the title page is counted but not numbered.
    blocks = list(blocks)
    for index, (kind, *values) in enumerate(blocks):
        if kind == "heading":
            heading = doc.add_heading(values[0], level=1)
            heading.paragraph_format.page_break_before = index == 0
        elif kind == "paragraph":
            para(values[0])
        elif kind == "list":
            entries = values[0]
            for position, entry in enumerate(entries):
                end = "." if position == len(entries) - 1 else ";"
                para(f"- {entry}{end}")
        elif kind == "formula":
            number_, expression, where = values
            p = para(before=21, after=0 if where else 21, keep=bool(where))
            p.paragraph_format.tab_stops.add_tab_stop(Cm(text_width), WD_TAB_ALIGNMENT.RIGHT)
            run_text(p, expression)
            p.add_run(f"\t({number_})")
            for position, (symbol, text) in enumerate(where):
                end = "." if position == len(where) - 1 else ";"
                q = para(indent=False, after=21 if position == len(where) - 1 else 0)
                q.alignment = WD_ALIGN_PARAGRAPH.LEFT
                if position:
                    q.paragraph_format.left_indent = Cm(0.9)
                run_text(q, f"{'где ' if position == 0 else ''}{symbol} – {text}{end}")
        elif kind == "code":
            for code_line in values[0].splitlines():
                p = para(indent=False, spacing=1.0, align=WD_ALIGN_PARAGRAPH.LEFT)
                p.paragraph_format.left_indent = Cm(1.25)
                run_text(p, code_line, size=12, mono=True)
            para(spacing=1.0)
        elif kind == "image":
            number_, path, caption = values
            p = para(align=center, indent=False, spacing=1.0, before=21, keep=True)
            p.add_run().add_picture(str(path), width=Cm(16))
            para(f"Рисунок {number_} – {caption}", align=center, indent=False, before=6, after=21)
        elif kind == "table":
            number_, caption, headers, rows_, widths_ = values
            para(
                f"Таблица {number_} – {caption}",
                align=WD_ALIGN_PARAGRAPH.LEFT,
                indent=False,
                before=21,
                keep=True,
            )
            table = doc.add_table(rows=1, cols=len(headers))
            table.style = "Table Grid"
            table.autofit = False
            for column, width in zip(table.columns, widths_ or (), strict=False):
                column.width = Cm(width)
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            header_pr = table.rows[0]._tr.get_or_add_trPr()
            header_pr.append(OxmlElement("w:tblHeader"))
            size = 12 if len(headers) <= 4 else 11
            for row_index, row_values in enumerate([headers, *rows_]):
                cells = table.rows[0].cells if row_index == 0 else table.add_row().cells
                if row_index:
                    table.rows[row_index]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
                for col_index, (cell, value) in enumerate(zip(cells, row_values, strict=True)):
                    if widths_:
                        cell.width = Cm(widths_[col_index])
                    p = cell.paragraphs[0]
                    p.paragraph_format.first_line_indent = Cm(0)
                    p.paragraph_format.line_spacing = 1.0
                    numeric = re.fullmatch(r"[\d\s\u00a0,.+±\u2212/–…-]+", str(value))
                    p.alignment = center if row_index == 0 or numeric else WD_ALIGN_PARAGRAPH.LEFT
                    p.paragraph_format.keep_with_next = row_index == 0
                    run_text(p, str(value), size=size, bold=row_index == 0)
                    if row_index == 0:
                        border(cell._tc.get_or_add_tcPr(), "bottom", "double")
            # Next element after a table is separated by one line.
            if index + 1 < len(blocks) and blocks[index + 1][0] in ("paragraph", "list"):
                para(spacing=1.0)
        elif kind == "sources":
            p = para(
                "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ",
                align=center,
                indent=False,
                bold=True,
                after=21,
                keep=True,
            )
            p.paragraph_format.page_break_before = True
            for number_, entry in enumerate(values[0], 1):
                para(f"{number_} {entry}")
    doc.core_properties.title = f"Практическая работа № 6. {TOPIC}"
    doc.core_properties.author = meta["student"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    doc.save(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "output", help="Завершённый полный опыт"
    )
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        data = load_results(output)
        metadata = tomllib.loads((ROOT.parent / "sfu.toml").read_text(encoding="utf-8"))
        filename = metadata["submit"].format(
            group_compact=metadata["meta"]["group"].replace("/", "_"), n=6
        )
        destination = ROOT / "report" / filename
        blocks = build_blocks(data, output)
        write_docx(blocks, metadata, destination)
        (ROOT / "REPORT.md").write_text(markdown(blocks), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, ImportError) as error:
        parser.exit(1, f"Отчёт не создан: {error}\n")
    print(f"Созданы {ROOT / 'REPORT.md'} и {destination}")


if __name__ == "__main__":
    main()
