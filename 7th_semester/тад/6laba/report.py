"""Generate an evidence-checked Russian report; never train or accept smoke results."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import statistics
import tomllib
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
TOPIC = "Мультиагентное обучение: Б1 — командная награда"
POLICIES = ("random", "ppo_global", "ppo_mixed")
LEARNED = POLICIES[1:]
METRICS = ("team_return", "coverage_distance", "collision_pairs")
LABELS = {
    "random": "Random",
    "ppo_global": "PPO, train ratio=0",
    "ppo_mixed": "PPO, train ratio=0.5",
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


def fmt(value, digits=3) -> str:
    return f"{number(value):.{digits}f}"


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
    return {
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


def build_blocks(data: dict, output: Path) -> list[tuple]:
    summary, metrics = data["summary"], data["metrics"]
    protocol, environment = summary["protocol"], summary["environment"]
    blocks = []

    def heading(text):
        blocks.append(("heading", text))

    def paragraph(text):
        blocks.append(("paragraph", text))

    def table(headers, rows):
        blocks.append(("table", headers, rows))

    heading("1 Цель и постановка задачи")
    paragraph(
        "Цель — исследовать влияние функции вознаграждения на кооперацию трёх агентов в "
        "Simple Spread. Выполняется только вариант Б1: PPO с local_ratio=0.0 и 0.5; "
        "контроль — равномерные случайные дискретные действия. FlySwarm и протокол R/A/P/C "
        "к этой работе не относятся. Требуется распределение агентов по трём целям с "
        "контролем столкновений, а не победа над командой соперников."
    )
    heading("2 Гипотеза и заранее зафиксированный протокол")
    paragraph(protocol["hypothesis"])
    paragraph(
        "Гипотеза сохранена в protocol.json до обучения. Меняется только local_ratio обучения. "
        "Начальные веса идентичны (SHA-256 проверен), seed обучения 42, одинаковы архитектура, "
        "бюджет и настройки PPO. Выбран финальный чекпойнт после фиксированного бюджета, "
        "не лучший по тестовой награде; тестовые seed не участвуют в подборе модели."
    )
    table(
        ["Параметр", "Значение"],
        [
            ["Среда", "mpe2.simple_spread_v3; PettingZoo Parallel API"],
            ["Эпизод", "N=3; 3 цели; 50 совместных шагов; continuous_actions=False"],
            ["Награда обучения", "PPO global: ratio=0.0; PPO mixed: ratio=0.5"],
            ["Бюджет на режим", "100 000 env steps = 300 000 agent steps; 50 итераций"],
            ["Обучающий batch / fragment", "2000 env steps / 50 env steps"],
            ["SGD", "10 эпох; minibatch=300 агентских переходов"],
            ["PPO", "lr=0.0003; gamma=0.99; GAE lambda=0.95; clip=0.2; entropy=0.01"],
            ["Сети", "общая policy MLP 64–64 tanh; отдельная value MLP 64–64"],
            ["Вычисления", "CPU, 2 потока Torch, 0 удалённых env runners"],
            ["Random baseline", "5 seed 1001–1005, отдельно от итогового теста"],
            ["Итоговая оценка", "20 общих seed 2001–2020; ratio=0.5 у всех трёх стратегий"],
            [
                "Выбор действий при оценке",
                "PPO explore=False (argmax); Random — uniform Discrete(5)",
            ],
        ],
    )
    heading("3 Наблюдения, действия и организация обучения")
    paragraph(
        "Вектор наблюдения агента содержит 18 чисел: собственная скорость (2), позиция (2), "
        "относительные позиции трёх целей (6), двух других агентов (4) и их коммуникации (4). "
        "Действия Discrete(5): 0 — без действия, 1 — влево, 2 — вправо, 3 — вниз, 4 — вверх. "
        "Parallel API принимает словарь действий всех активных агентов за один совместный шаг. "
        "Счётчик env_steps отражает такие шаги, agent_steps — три отдельных перехода на шаг."
    )
    paragraph(protocol["policy_mapping"])
    paragraph(
        "Parameter sharing экономит параметры и использует опыт всех трёх агентов, но не "
        "означает централизованный critic или передачу действий соседей на вход. PPO обновляет "
        "общую политику по clipped surrogate objective; GAE оценивает преимущество с помощью "
        "value-сети. Энтропийная добавка поддерживает исследование при обучении. Выключение "
        "explore при тесте делает проверку фиксированного чекпойнта детерминированной."
    )
    heading("4 Награда и независимые показатели поведения")
    paragraph(
        "Обозначим D_t = sum_l min_i ||p_i(t)−q_l||, c_i(t) — число других агентов, "
        "перекрывающихся с i, C_t = sum_{i<j} I(||p_i−p_j|| < r_i+r_j). "
        "Среда возвращает r_i(t)=−(1−a)D_t−a c_i(t), где a=local_ratio. "
        "Самостолкновения исключены. Глобальная составляющая поощряет уменьшение расстояний "
        "до целей; локальная штрафует контакт с соседями."
    )
    paragraph(
        "Командный return R = sum_t mean_i r_i(t): среднее по трём агентам, затем сумма "
        "по 50 шагам. Логи RLlib episode_reward_mean суммируют награды агентов; "
        "experiment.py делит их на 3 перед сохранением train_team_return. Coverage distance "
        "D̄ = mean_t D_t измеряется после каждого совместного шага; меньше — лучше, это не "
        "процент покрытия и не число занятых целей. Collision pairs C = sum_t C_t — "
        "неупорядоченные пары за эпизод, каждая пара учитывается один раз на шаге. "
        "Длительный контакт считается повторно по шагам; это не число уникальных аварий "
        "и не число столкнувшихся агентов. При a=0.5 и 50 шагах R=−25D̄−C/3. "
        "Генератор проверяет эту связь для каждого эпизода."
    )
    paragraph(
        "Для всех итоговых стратегий используется одна награда при ratio=0.5, поэтому "
        "разности отражают поведение, а не замену формулы оценки. Среднее и выборочное SD "
        "(ddof=1) далее рассчитываются по эпизодам, а не по агентам. Обучающие награды "
        "при разных ratio имеют разные масштабы и не сравниваются напрямую."
    )
    heading("5 Среда исполнения и сохранение моделей")
    table(
        ["Компонент", "Фактическое значение"],
        [
            ["Python", environment["python"]],
            *[[name, version] for name, version in environment["packages"].items()],
            ["ОС", environment["platform"]],
            ["CPU", environment["cpu"]],
            ["RLlib API", environment["rllib_api_stack"]],
        ],
    )
    paragraph(
        "MPE2 1.1.0 закреплён намеренно: эта версия предоставляет simple_spread_v3, "
        "а 1.2.0 не предоставляет этот модуль. Переход на v4 изменил бы задание и протокол. "
        "Для Ray 2.40.0 явно отключены RLModule/Learner и ConnectorV2 (старый API). "
        "Algorithm работает локально, без ray.init, кластера Ray и удалённых акторов, "
        "с NoopLogger. Детерминированные алгоритмы Torch включены. Полный чекпойнт RLlib "
        "сохраняется вместе с метаданными; Policy.from_checkpoint загружает policy shared. "
        "SHA-256 весов до сохранения и после загрузки совпадает."
    )
    table(
        ["Режим", "env / agent steps", "Итерации", "Параметры", "Время, с"],
        [
            [
                LABELS[name],
                f"{row['env_steps']} / {row['agent_steps']}",
                row["iterations"],
                row["parameters"],
                fmt(row["seconds"], 1),
            ]
            for name, row in data["training"].items()
        ],
    )
    heading("6 Контроль случайных действий и обучение")
    baseline = data["baseline"]
    paragraph(
        f"Предварительный Random baseline на пяти seed: R={fmt(baseline['team_return_mean'])} "
        f"± {fmt(baseline['team_return_std'])}; D̄={fmt(baseline['coverage_distance_mean'])} "
        f"± {fmt(baseline['coverage_distance_std'])}; C={fmt(baseline['collision_pairs_mean'])} "
        f"± {fmt(baseline['collision_pairs_std'])}. Это отдельная контрольная серия, "
        "не подмена Random на общих тестовых seed."
    )
    blocks.append(
        (
            "image",
            output / "training.png",
            "Кривые обучения; разные функции награды, уровни между режимами несопоставимы",
        )
    )
    paragraph(
        "Кривые показывают train_team_return по накопленным совместным шагам, а не "
        "независимое тестовое качество. Сглаженный RLlib показатель обучения и тестовая "
        "средняя — разные оценки. Сам по себе рост кривой не доказывает улучшения покрытия "
        "или превосходства над другим режимом; решение принимается по независимому тесту."
    )
    heading("7 Итоговая независимая оценка")
    table(
        ["Стратегия", "n", "Return ↑, mean ± SD", "D̄ ↓, mean ± SD", "C ↓, mean ± SD"],
        [
            [
                LABELS[name],
                metrics[name]["n_episodes"],
                *[
                    f"{fmt(metrics[name][f'{metric}_mean'])} ± {fmt(metrics[name][f'{metric}_std'])}"
                    for metric in METRICS
                ],
            ]
            for name in POLICIES
        ],
    )
    blocks.append(
        (
            "image",
            output / "comparison.png",
            "Общие 20 тестовых seed: средние, выборочные SD и отдельные эпизоды",
        )
    )
    for name in LEARNED:
        delta = {
            metric: metrics[name][f"{metric}_mean"] - metrics["random"][f"{metric}_mean"]
            for metric in METRICS
        }
        paragraph(
            f"{LABELS[name]} минус Random на тех же seed: ΔR={delta['team_return']:+.3f}, "
            f"ΔD̄={delta['coverage_distance']:+.3f}, ΔC={delta['collision_pairs']:+.3f}. "
            "Положительное ΔR лучше; для расстояний и столкновений лучше отрицательная разность."
        )
    heading("8 Парное сравнение и проверка гипотезы")
    table(
        ["Метрика (mixed − global)", "Средняя Δ", "SD разностей", "Mixed лучше, seed / 20"],
        [
            [
                metric,
                fmt(row["mean_difference"]),
                fmt(row["sample_std"]),
                f"{row['mixed_better_episodes']} / {row['n_episodes']}",
            ]
            for metric, row in data["paired"].items()
        ],
    )
    dc = data["paired"]["collision_pairs"]["mean_difference"]
    dd = data["paired"]["coverage_distance"]["mean_difference"]
    collision_result = "меньше" if dc < 0 else "больше" if dc > 0 else "столько же"
    coverage_result = "хуже" if dd > 0 else "лучше" if dd < 0 else "одинаково"
    hypothesis = "наблюдается" if dc < 0 and dd > 0 else "не наблюдается полностью"
    paragraph(
        f"По средним значениям у mixed столкновений {collision_result} (ΔC={dc:+.3f}), "
        f"покрытие {coverage_result} (ΔD̄={dd:+.3f}). Предсказанный компромисс «меньше "
        f"столкновений, но хуже покрытие» {hypothesis} в этой серии. Это описание полученных "
        "разностей, а не доказательство причинного механизма или статистической значимости. "
        "Число seed с улучшением учитывает только строгие различия; равенства не являются победой."
    )
    paragraph(
        "Парность устраняет различие начальных условий между сравниваемыми стратегиями. "
        "SD разностей описывает неоднородность эффекта по начальным условиям. Двадцать "
        "тестовых seed — не двадцать независимых обучений: каждую PPO-политику обучали "
        "один раз с seed 42. Проверка значимости не выполнялась; устойчивость к другим "
        "инициализациям обучения неизвестна."
    )
    heading("9 Визуальные эпизоды")
    paragraph(
        "Для каждой стратегии сохранён один и тот же seed 2001: начальное состояние и "
        "50 шагов. Ниже — непосредственно извлечённые из GIF кадры шагов 0, 25 и 50. "
        "Это не подбор красивого эпизода и не визуализация усреднённой траектории. "
        "Численные характеристики взяты из того же эпизода; по отдельным кадрам нельзя "
        "установить число контактов за весь эпизод или устойчивую специализацию агентов."
    )
    for name in POLICIES:
        visual = data["visuals"][name]
        image_path = ROOT / "report" / "figures" / f"{name}_seed2001.png"
        contact_sheet(output / visual["gif"], image_path)
        blocks.append(("image", image_path, f"{LABELS[name]}, seed 2001: шаги 0, 25, 50"))
        blocks.append(("link", output / visual["gif"], f"Полный GIF: {LABELS[name]}, seed 2001"))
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
            f"{LABELS[name]}, seed 2001: D̄={fmt(average)}, D_50={fmt(final)}, "
            f"C={collisions}. Конечная сумма расстояний {trend}; это сравнение конечного "
            "состояния со средним, не доказательство монотонного сближения с целями. "
            + (
                "Пересечения агентов не зарегистрированы на измеренных шагах."
                if collisions == 0
                else "На измеренных шагах зарегистрированы перекрытия пар; метрика не различает длительный контакт и повторные сближения."
            )
        )
        if visual.get("qualitative_observation"):
            paragraph(f"Наблюдение при просмотре повтора: {visual['qualitative_observation']}")
    global_first, mixed_first = (data["visuals"][name] for name in LEARNED)
    paragraph(
        f"В визуальном seed mixed − global: ΔD̄={number(mixed_first['coverage_distance']) - number(global_first['coverage_distance']):+.3f}, "
        f"ΔC={number(mixed_first['collision_pairs']) - number(global_first['collision_pairs']):+.0f}. "
        "Этот локальный результат следует сопоставлять с 20 эпизодами из таблицы, а не "
        "использовать вместо неё. Кадры и GIF позволяют непосредственно проверить "
        "расположение агентов; автоматический отчёт не приписывает им не измеренные "
        "намерения, роли или успешность захвата целей."
    )
    heading("10 Воспроизводимость, ограничения и вывод")
    paragraph(
        "Повторная оценка тех же сохранённых чекпойнтов на тех же 20 seed дала полное "
        "совпадение метрик для Random и обоих PPO (reproducibility.json). Это проверка "
        "детерминированности оценки и загрузки, НЕ независимый повтор обучения. "
        "Одинаковые начальные веса и равные бюджеты проверены отдельно. Resume использует "
        "только завершённые стадии при совпадении SHA-256 кода, lock-файла и протокола; "
        "прерванная итерация не восстанавливается."
    )
    paragraph(
        "Вывод ограничен Simple Spread v3, общей политикой, одним seed обучения и бюджетом "
        "100 000 совместных шагов на режим. Малый MLP и ограниченное исследование могут "
        "не найти согласованное распределение целей. Улучшение после обучения не "
        "гарантировано и не является условием корректности опыта. Контакты и расстояния "
        "не исчерпывают качество кооперации. Время обучения зависит от загрузки CPU и "
        "не является сравнением производительности алгоритмов. Для обобщения нужны "
        "несколько независимых seed обучения, больший бюджет и отдельная проверка гипотез. "
        "Полученные таблицы фиксируют наблюдаемый результат, даже если гипотеза не подтвердилась."
    )
    heading("11 Воспроизведение и артефакты")
    blocks.append(
        (
            "code",
            "uv sync --locked\nuv run --locked python experiment.py\nuv run --locked python experiment.py --resume\nuv run --locked python report.py --output ./output\nuv run --locked pytest -q\nuv run --locked ruff check spread.py experiment.py report.py tests\nuv run --locked ruff format --check spread.py experiment.py report.py tests",
        )
    )
    paragraph(
        "Smoke: uv run --locked python experiment.py --smoke; результаты в output-smoke, "
        "не для отчёта. Для отдельного опыта задаётся --output. Отчёт не запускает "
        "среду/обучение, не меняет исходные данные и отказывается от неполных, "
        "несогласованных или smoke-результатов. Источники: summary.json, config.json, "
        "environment.json, evaluation.csv, metrics.csv/json, random_baseline.csv, "
        "random_baseline_summary.json, training_*.csv/json, paired_differences.csv, "
        "paired_summary.json, reproducibility.json, visual_analysis.json, полные "
        "checkpoints, comparison.png, training.png и replays/*.gif. Производные "
        "статические кадры находятся в report/figures; REPORT.md и DOCX строятся из одних блоков."
    )
    heading("12 Источники")
    paragraph(
        "Локальные task.md, «6 практическая.pdf», Чеклист.md, protocol.json; реализации "
        "spread.py и experiment.py. MPE2: https://github.com/Farama-Foundation/MPE2; "
        "PettingZoo Parallel API: https://pettingzoo.farama.org/api/parallel/; "
        "RLlib: https://docs.ray.io/en/releases-2.40.0/rllib/; "
        "Schulman et al., Proximal Policy Optimization Algorithms (2017): "
        "https://arxiv.org/abs/1707.06347."
    )
    return blocks


def markdown(blocks: list[tuple]) -> str:
    lines = [f"# Практическая работа №6. {TOPIC}", ""]
    for kind, *values in blocks:
        if kind == "heading":
            lines += [f"## {values[0]}", ""]
        elif kind == "paragraph":
            lines += [values[0], ""]
        elif kind == "code":
            lines += ["```bash", values[0], "```", ""]
        elif kind in ("image", "link"):
            path, caption = values
            relative = quote(os.path.relpath(path, ROOT), safe="/ .:").replace(" ", "%20")
            lines += [f"{'!' if kind == 'image' else ''}[{caption}]({relative})", ""]
        elif kind == "table":
            headers, rows = values
            for row in [headers, ["---"] * len(headers), *rows]:
                lines.append(
                    "| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |"
                )
            lines.append("")
    return "\n".join(lines)


def write_docx(blocks: list[tuple], metadata: dict, destination: Path) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2)
    section.left_margin, section.right_margin = Cm(3), Cm(1)
    section.different_first_page_header_footer = True
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Times New Roman", Pt(14)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.first_line_indent = Cm(1.25)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    for level in (1, 2):
        style = doc.styles[f"Heading {level}"]
        style.font.name, style.font.size, style.font.bold = "Times New Roman", Pt(14), True
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.first_line_indent = Cm(0)
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(6)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.paragraph_format.first_line_indent = Cm(0)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    meta = metadata["meta"]

    def title_line(text, size=14, bold=False, after=0):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_after = Pt(after)
        run = p.add_run(text)
        run.font.size, run.bold = Pt(size), bold

    title_line("Министерство науки и высшего образования РФ", 12)
    title_line(
        "Федеральное государственное автономное\nобразовательное учреждение высшего образования", 12
    )
    title_line("«СИБИРСКИЙ ФЕДЕРАЛЬНЫЙ УНИВЕРСИТЕТ»", 14, True, 14)
    title_line("Институт космических и информационных технологий", 14)
    title_line("институт", 10, after=12)
    title_line("Программная инженерия", 14)
    title_line("кафедра", 10, after=72)
    title_line(metadata["kinds"]["практическая"]["meta"]["document_type"], 16, True, 14)
    title_line("Практическая работа №6", 14, after=14)
    title_line(TOPIC, 14, after=54)
    table = doc.add_table(rows=3, cols=3)
    for row, texts in zip(
        table.rows,
        [
            ["Преподаватель", "________________", meta["teacher"]],
            ["Студент", "________________", meta["student"]],
            [f"{meta['group']}, {meta['record_book']}", "подпись, дата", "инициалы, фамилия"],
        ],
        strict=True,
    ):
        for cell, text in zip(row.cells, texts, strict=True):
            cell.text = text
            for p in cell.paragraphs:
                p.paragraph_format.first_line_indent = Cm(0)
                p.paragraph_format.line_spacing = 1.0
                for run in p.runs:
                    run.font.size = Pt(11)
    title_line("", after=48)
    title_line(f"{meta['city']} {meta['year']}")
    doc.add_page_break()
    figure_number = table_number = 0
    for kind, *values in blocks:
        if kind == "heading":
            doc.add_heading(values[0], level=1)
        elif kind in ("paragraph", "code", "link"):
            text = (
                f"{values[1]}: {os.path.relpath(values[0], ROOT)}" if kind == "link" else values[0]
            )
            p = doc.add_paragraph(text)
            if kind in ("code", "link"):
                p.paragraph_format.first_line_indent = Cm(0)
                p.paragraph_format.line_spacing = 1.0
                for run in p.runs:
                    run.font.name, run.font.size = "Courier New", Pt(9)
        elif kind == "image":
            figure_number += 1
            p = doc.add_paragraph()
            p.paragraph_format.first_line_indent = Cm(0)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.add_run().add_picture(str(values[0]), width=Cm(16))
            p = doc.add_paragraph(f"Рисунок {figure_number} — {values[1]}")
            p.paragraph_format.first_line_indent = Cm(0)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif kind == "table":
            table_number += 1
            p = doc.add_paragraph(f"Таблица {table_number}")
            p.paragraph_format.first_line_indent = Cm(0)
            headers, rows = values
            table = doc.add_table(rows=1, cols=len(headers))
            table.style = "Table Grid"
            repeat = OxmlElement("w:tblHeader")
            table.rows[0]._tr.get_or_add_trPr().append(repeat)
            for index, row_values in enumerate([headers, *rows]):
                cells = table.rows[0].cells if index == 0 else table.add_row().cells
                for cell, value in zip(cells, row_values, strict=True):
                    cell.text = str(value)
                    for p in cell.paragraphs:
                        p.paragraph_format.first_line_indent = Cm(0)
                        p.paragraph_format.line_spacing = 1.0
                        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
                        for run in p.runs:
                            run.font.size = Pt(9 if len(headers) > 4 else 11)
                            run.bold = index == 0
            doc.add_paragraph()
    doc.core_properties.title = f"Практическая работа №6. {TOPIC}"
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
