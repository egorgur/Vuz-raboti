"""Build Russian Markdown/DOCX reports from a completed, non-smoke experiment."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import tomllib
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
TOPIC = "Методы ускорения нейросетевых моделей"
MAIN = (
    "teacher",
    "student_baseline",
    "student_kd",
    "single_pruned",
    "iterative_pruned",
    "ptq_int8",
    "qat_int8",
)
LABELS = {
    "teacher": "Учитель FP32",
    "student_baseline": "Студент CE",
    "student_kd": "Студент KD",
    "single_pruned": "Одноразовый прунинг",
    "iterative_pruned": "Итеративный прунинг",
    "ptq_int8": "PTQ INT8",
    "qat_int8": "QAT INT8",
}
FIGURES = {
    "training.png": "Кривые обучения: loss и accuracy",
    "pruning.png": "Доля удалённых фильтров и validation accuracy",
    "accuracy_size.png": "Тестовая точность и размер state_dict",
    "accuracy_latency.png": "Тестовая точность и медианная CPU-латентность",
}
NUMERIC_METRICS = (
    "parameters",
    "size_mib",
    "accuracy_pct",
    "latency_ms",
    "latency_iqr_ms",
    "batch_ms",
    "batch_iqr_ms",
    "throughput_images_s",
    "repeat_latency_ms",
    "latency_repeat_change_pct",
    "compression_x",
    "speedup_x",
    "delta_accuracy_pp",
)


def number(value) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Результаты содержат NaN или бесконечность")
    return result


def fmt(value, digits=2) -> str:
    return f"{number(value):.{digits}f}"


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError(f"Пустая таблица: {path.name}")
    return rows


def load_results(output: Path) -> dict:
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    config = summary["config"]
    if summary.get("complete") is not True:
        raise ValueError("Эксперимент ещё не завершён")
    if config.get("smoke") is not False or summary.get("smoke_not_for_conclusions") is not False:
        raise ValueError("Smoke-результаты не подходят для итогового отчёта")
    if config.get("verify_repeat") is not True:
        raise ValueError("Для отчёта нужен полный повтор baseline, без --no-repeat")
    if summary["data"] != {
        "train": 45000,
        "validation": 5000,
        "test": 10000,
        "calibration": config["calibration_samples"],
    }:
        raise ValueError("Нужны полные train/val/test 45000/5000/10000 и калибровка из train")
    for key in (
        "teacher_epochs",
        "student_epochs",
        "fine_epochs",
        "qat_epochs",
        "threads",
        "benchmark_repeats",
        "benchmark_warmup",
        "throughput_batch",
    ):
        if number(config[key]) <= 0:
            raise ValueError(f"Некорректная конфигурация: {key}")
    if not 0 < config["calibration_samples"] <= 45000:
        raise ValueError("Некорректный размер калибровки")
    env = summary["environment"]
    if env["inference_device"] != "cpu" or env["threads"] != config["threads"]:
        raise ValueError("Нарушены единые условия CPU-бенчмарка")
    histories = json.loads((output / "histories.json").read_text(encoding="utf-8"))
    reproducibility = json.loads((output / "reproducibility.json").read_text(encoding="utf-8"))
    if not isinstance(reproducibility["all_state_tensors_equal"], bool):
        raise ValueError("Отсутствует результат проверки полного состояния baseline")
    for key in ("baseline_val_pct", "repeated_val_pct"):
        number(reproducibility[key])
    trials, pruning, csv_metrics = (
        read_csv(output / name) for name in ("kd_search.csv", "pruning.csv", "metrics.csv")
    )
    rows = summary["rows"]
    by_name = {row["model"]: row for row in rows}
    steps = summary["iterative_steps"]
    if not isinstance(steps, int) or not 1 <= steps <= config["pruning_iterations"]:
        raise ValueError("Некорректное число итераций прунинга")
    expected = (
        set(MAIN)
        | {"single_pruned_raw"}
        | {f"iteration_{i}{suffix}" for i in range(1, steps + 1) for suffix in ("", "_raw")}
    )
    if len(by_name) != len(rows) or set(by_name) != expected:
        raise ValueError("Отсутствуют итоговые модели или raw/iteration-диагностика")
    if len(csv_metrics) != len(rows) or {r["model"] for r in csv_metrics} != expected:
        raise ValueError("metrics.csv и summary.json содержат разные модели")
    csv_by_name = {row["model"]: row for row in csv_metrics}
    for name, row in by_name.items():
        for key in NUMERIC_METRICS:
            value = number(row[key])
            if not math.isclose(value, number(csv_by_name[name][key]), rel_tol=1e-9, abs_tol=1e-9):
                raise ValueError(f"metrics.csv не совпадает с summary.json: {name}/{key}")
        if not 0 <= row["accuracy_pct"] <= 100:
            raise ValueError(f"Некорректная точность: {name}")
        if any(row[key] <= 0 for key in ("parameters", "size_mib", "latency_ms", "batch_ms")):
            raise ValueError(f"Некорректные измерения: {name}")
        if row["channels"] != csv_by_name[name]["channels"]:
            raise ValueError(f"Несогласованные каналы: {name}")
        teacher = by_name["teacher"]
        ratios = {
            "compression_x": teacher["size_mib"] / row["size_mib"],
            "speedup_x": teacher["latency_ms"] / row["latency_ms"],
            "delta_accuracy_pp": row["accuracy_pct"] - teacher["accuracy_pct"],
        }
        for key, value in ratios.items():
            if not math.isclose(value, row[key], rel_tol=1e-8, abs_tol=1e-8):
                raise ValueError(f"Неверное отношение к учителю: {name}/{key}")
    grid = {(2.0, 0.5), (2.0, 0.9), (4.0, 0.5), (4.0, 0.9)}
    if len(trials) != 4 or {(number(r["temperature"]), number(r["alpha"])) for r in trials} != grid:
        raise ValueError("Перебор KD не завершён")
    best = max(trials, key=lambda r: number(r["val_accuracy_pct"]))
    if best["name"] != summary["kd_best"]["name"]:
        raise ValueError("Выбор KD не соответствует максимуму validation accuracy")
    expected_histories = {
        "teacher": config["teacher_epochs"],
        "student_baseline": config["student_epochs"],
        "baseline_repeat": config["student_epochs"],
        "student_kd": config["student_epochs"],
        "single_pruned": config["fine_epochs"] * steps,
        "qat": config["qat_epochs"],
        **{r["name"]: config["student_epochs"] for r in trials},
        **{f"iteration_{i}": config["fine_epochs"] for i in range(1, steps + 1)},
    }
    for name, epochs in expected_histories.items():
        history = histories[name]
        if len(history) != epochs or [r["epoch"] for r in history] != list(range(1, epochs + 1)):
            raise ValueError(f"Незавершённая история: {name}")
        for entry in history:
            for key in (
                "train_loss",
                "val_loss",
                "train_accuracy_pct",
                "val_accuracy_pct",
                "seconds",
            ):
                number(entry[key])
    if len(pruning) != steps or summary["pruning_source"] != "student_kd":
        raise ValueError("Несогласованный журнал прунинга")
    reference = tuple(map(int, by_name["student_kd"]["channels"].split("-")))
    for i, row in enumerate(pruning, 1):
        target = tuple(max(1, int(c * (1 - config["pruning_step"]) ** i)) for c in reference)
        if int(row["iteration"]) != i or row["channels"] != "-".join(map(str, target)):
            raise ValueError("Журнал не соответствует накопительному расписанию прунинга")
        for key in (
            "removed_fraction",
            "reference_val_pct",
            "val_before_pct",
            "val_after_pct",
            "drop_pp",
        ):
            number(row[key])
        if by_name[f"iteration_{i}"]["channels"] != row["channels"]:
            raise ValueError("Каналы итерации расходятся с итоговыми метриками")
    if by_name["single_pruned"]["channels"] != by_name["iterative_pruned"]["channels"]:
        raise ValueError("Одноразовый и итеративный прунинг должны иметь одинаковые каналы")
    if summary["iterative_stop_reason"] not in (
        "target_iterations",
        "validation_drop_threshold_exceeded",
    ):
        raise ValueError("Неизвестная причина остановки прунинга")
    for filename in FIGURES:
        if not (output / filename).is_file() or (output / filename).stat().st_size == 0:
            raise ValueError(f"Не построен график {filename}; дождитесь завершения experiment.py")
    return {
        "summary": summary,
        "histories": histories,
        "trials": trials,
        "pruning": pruning,
        "repeat": reproducibility,
        "models": by_name,
    }


def build_blocks(data: dict, output: Path) -> list[tuple]:
    s, models = data["summary"], data["models"]
    c, env, splits = s["config"], s["environment"], s["data"]
    blocks = []

    def heading(text):
        blocks.append(("heading", text))

    def paragraph(text):
        blocks.append(("paragraph", text))

    def table(headers, rows):
        blocks.append(("table", headers, rows))

    heading("1 Цель и задачи")
    paragraph(
        "Цель — приобрести практические навыки уменьшения размера нейросетевой модели и "
        "ускорения инференса при контроле потери точности. Задачи: обучить учителя и студента, "
        "сравнить CE и KD, выполнить физический L1-прунинг (одноразовый и итеративный), "
        "PTQ и QAT, измерить точность, размер и скорость в единых условиях."
    )
    heading("2 Данные и протокол выбора моделей")
    paragraph(
        f"CIFAR-10: RGB-изображения 32×32, 10 классов. Train: {splits['train']}, "
        f"validation: {splits['validation']}, test: {splits['test']}. Seed: {c['seed']}. "
        "Validation выделена перестановкой исходных 50 000 обучающих изображений; test "
        "не участвует в подборе T, α, эпохи чекпойнта и остановке прунинга."
    )
    paragraph(
        f"Калибровка PTQ: первые {splits['calibration']} индексов train, без аугментации. "
        "Только train использует RandomCrop(32, padding=4) и RandomHorizontalFlip. "
        "Все выборки преобразованы ToTensor и нормированы: mean=(0.4914, 0.4822, 0.4465), "
        "std=(0.2470, 0.2435, 0.2616). Для val/test преобразования детерминированы."
    )
    heading("3 Архитектуры, обучение и теория")
    paragraph(
        f"Учитель: каналы {models['teacher']['channels']}; студент: "
        f"{models['student_kd']['channels']}. Три блока Conv2d(3×3, padding=1, bias=False) → "
        "BatchNorm2d → ReLU → MaxPool2d(2), затем AdaptiveAvgPool2d(1), Flatten, Linear(10). "
        "Это небольшие CNN, а не предварительно обученные высокоточные эталоны CIFAR-10."
    )
    table(
        ["Параметр", "Значение"],
        [
            [
                "Эпохи учителя / студента (каждый вариант)",
                f"{c['teacher_epochs']} / {c['student_epochs']}",
            ],
            ["Batch size / начальный learning rate", f"{c['batch_size']} / {c['learning_rate']}"],
            [
                "Оптимизатор / scheduler",
                "SGD, momentum=0.9, weight_decay=0.0005 / CosineAnnealingLR",
            ],
            ["Fine-tuning на итерацию / learning rate", f"{c['fine_epochs']} / 0.005"],
            ["QAT эпохи / learning rate / устройство", f"{c['qat_epochs']} / 0.001 / CPU"],
            ["Выбор чекпойнта", "Максимум validation accuracy, при равенстве — более ранний"],
        ],
    )
    paragraph(
        "Дистилляция: p_t=softmax(z_t/T), p_s=softmax(z_s/T); "
        "L=α·T²·KL(p_t || p_s)+(1−α)·CE(z_s,y). В PyTorch kl_div получает "
        "log_softmax студента как input и softmax учителя как target (batchmean). "
        "В исходном чеклисте направление KL было напечатано наоборот (исправлено); используется обычное "
        "KL(teacher || student), как в core.py. T смягчает распределение, T² компенсирует "
        "масштаб градиентов. Учитель eval(), заморожен, forward выполняется без градиентов. "
        "При α=0 остаётся обычная CE. Студенты стартуют из одинаковой инициализации."
    )
    heading("4 Дистилляция: выбор только по validation")
    table(
        ["Вариант", "T", "α", "Лучшая val, %"],
        [
            [r["name"], fmt(r["temperature"]), fmt(r["alpha"]), fmt(r["val_accuracy_pct"])]
            for r in data["trials"]
        ],
    )
    best = s["kd_best"]
    paragraph(
        f"Выбран {best['name']}: T={fmt(best['temperature'])}, α={fmt(best['alpha'])}, "
        f"val={fmt(best['val_accuracy_pct'])}%. На test разность KD−CE составляет "
        f"{models['student_kd']['accuracy_pct'] - models['student_baseline']['accuracy_pct']:+.2f} п. п. "
        "Знак разности показывает результат этого запуска, но не доказывает универсальную пользу KD."
    )
    blocks.append(("image", output / "training.png", FIGURES["training.png"]))
    paragraph(
        "На графике loss сплошная линия — train, пунктир — val CE; accuracy: сплошная "
        "— val, пунктир — train. Train loss KD включает KL и не сопоставим напрямую с чистой CE "
        "учителя/студента; train accuracy измеряется с аугментацией и в режиме train."
    )
    heading("5 Физический структурированный прунинг")
    paragraph(
        "Источник обоих вариантов — выбранный student_kd FP32. Для каждого выходного "
        "фильтра вычисляется сумма модулей всех весов; сохраняются фильтры с наибольшей L1-нормой. "
        "Пересобираются Conv2d, BatchNorm, входы следующей свёртки и столбцы Linear. "
        "При равных нормах приоритет у меньшего индекса. Это уменьшение тензоров, а не маска. "
        "Неструктурированный прунинг отдельных весов без специальных sparse-ядер обычно "
        "не ускоряет плотные CPU-операции; prune.remove сам по себе не меняет формы слоёв."
    )
    paragraph(
        f"Накопительное расписание: c_i=max(1, floor(c_0·(1−{c['pruning_step']})^i)), "
        f"предел {c['pruning_iterations']} итераций. Доля — 1−Σc_i/Σc_0 (по фильтрам, "
        "не по параметрам). После каждой итерации восстановление точности дообучением; "
        f"остановка при падении val относительно KD строго больше {c['max_drop_pp']} п. п. "
        "Последняя модель, даже пересёкшая порог, сохраняется: отката нет. Порог не применяется к test."
    )
    table(
        ["Итерация", "Каналы", "Удалено, %", "Val raw, %", "Val fine, %", "Падение, п. п."],
        [
            [
                r["iteration"],
                r["channels"],
                fmt(number(r["removed_fraction"]) * 100),
                fmt(r["val_before_pct"]),
                fmt(r["val_after_pct"]),
                fmt(r["drop_pp"]),
            ]
            for r in data["pruning"]
        ],
    )
    reason = (
        "достигнут предел итераций"
        if s["iterative_stop_reason"] == "target_iterations"
        else "превышен порог падения validation accuracy"
    )
    paragraph(
        f"Выполнено {s['iterative_steps']} итераций; причина остановки: {reason}. "
        f"Одноразовый вариант имеет те же конечные каналы {models['single_pruned']['channels']} "
        f"и тот же общий бюджет fine-tuning: {c['fine_epochs'] * s['iterative_steps']} эпох. "
        "Пути оптимизации и выбранные фильтры могут различаться, равенство бюджета не означает "
        "одинаковых весов или одинакового времени обучения."
    )
    blocks.append(("image", output / "pruning.png", FIGURES["pruning.png"]))
    heading("6 Статическое PTQ и QAT")
    paragraph(
        f"Оба метода применены отдельно к student_kd, не к pruned-модели. PTQ: CPU eval → "
        f"fusion Conv+BN+ReLU → qconfig backend={c['backend']} → prepare → калибровка "
        "без градиентов → convert. QuantStub/DeQuantStub задают границы FP32/INT8; "
        "наблюдатели оценивают диапазоны активаций. INT8 снижает точность представления "
        "и объём весов, но накладные расходы и CPU-ядра могут ограничить ускорение."
    )
    paragraph(
        f"QAT: fuse_modules_qat, prepare_qat, дообучение с fake-quant на CPU. "
        f"BN-статистики замораживаются с эпохи {max(1, c['qat_epochs'] // 2) + 1}; "
        + (
            f"наблюдатели отключаются на эпохе {c['qat_epochs']}. "
            if c["qat_epochs"] > 1
            else "при единственной эпохе наблюдатели не отключаются. "
        )
        + "После выбора лучшего val-чекпойнта выполняется eval и convert в реальный INT8. "
        "Fake-quant во время обучения не означает INT8-арифметику backward. Заморозка поздних "
        "эпох может не попасть в выбранный более ранний чекпойнт."
    )
    heading("7 Единый протокол итоговых измерений")
    paragraph(
        f"Все модели, включая FP32, оценены на одном test на CPU, torch threads={c['threads']}, "
        f"interop threads={env['interop_threads']}, eval + inference_mode. Прогрев: "
        f"{c['benchmark_warmup']}, затем {c['benchmark_repeats']} повторов на фиксированном "
        f"случайном входе. Batch=1: медиана latency и IQR (P75−P25); batch={c['throughput_batch']}: "
        "отдельная медиана и IQR, throughput=batch·1000/median_ms. Это время только forward, "
        "без DataLoader, передачи данных, обучения и загрузки файла. Синхронизация CUDA не нужна: "
        "итоговый forward выполняется на CPU. Полный benchmark повторён дважды для каждой модели."
    )
    paragraph(
        "Размер — фактический файл torch.save(state_dict) в МиБ (2²⁰ байт), не память процесса "
        "и не только полезные байты весов. Число параметров учитывает packed weight()/bias() "
        "квантованных Conv/Linear: model.parameters() их не перечисляет. BN fusion убирает "
        "два обучаемых вектора BN и добавляет bias свёртки; поэтому у INT8 и FP32 одной ширины "
        "счётчики могут различаться без прунинга. BN running statistics — буферы, не параметры; "
        "scale/zero_point и упаковка влияют на файл, но не на число скалярных весов."
    )
    table(
        ["Модель", "Каналы", "Параметры", "МиБ", "Test, %", "Δ к учителю, п. п."],
        [
            [
                LABELS[name],
                models[name]["channels"],
                str(models[name]["parameters"]),
                fmt(models[name]["size_mib"], 4),
                fmt(models[name]["accuracy_pct"]),
                f"{models[name]['delta_accuracy_pp']:+.2f}",
            ]
            for name in MAIN
        ],
    )
    table(
        [
            "Модель",
            "b1 медиана / IQR, мс",
            f"b{c['throughput_batch']} медиана / IQR, мс",
            "Изобр./с",
            "Сжатие ×",
            "Ускорение ×",
        ],
        [
            [
                LABELS[name],
                f"{fmt(models[name]['latency_ms'], 3)} / {fmt(models[name]['latency_iqr_ms'], 3)}",
                f"{fmt(models[name]['batch_ms'], 3)} / {fmt(models[name]['batch_iqr_ms'], 3)}",
                fmt(models[name]["throughput_images_s"]),
                fmt(models[name]["compression_x"]),
                fmt(models[name]["speedup_x"]),
            ]
            for name in MAIN
        ],
    )
    paragraph(
        "Сжатие=размер учителя/размер модели; ускорение=latency учителя/latency модели. "
        "Значение меньше 1 означает ухудшение соответствующего показателя. "
        "Δ accuracy=accuracy модели−accuracy учителя; это процентные пункты, а не проценты."
    )
    for filename in ("accuracy_size.png", "accuracy_latency.png"):
        blocks.append(("image", output / filename, FIGURES[filename]))
    heading("8 Диагностика raw-моделей и отдельных итераций")
    diagnostic = [r for r in s["rows"] if r["model"] not in MAIN]
    table(
        ["Модель", "Каналы", "Параметры", "МиБ", "Test, %", "b1, мс", "Изобр./с"],
        [
            [
                r["model"],
                r["channels"],
                str(r["parameters"]),
                fmt(r["size_mib"], 4),
                fmt(r["accuracy_pct"]),
                fmt(r["latency_ms"], 3),
                fmt(r["throughput_images_s"]),
            ]
            for r in diagnostic
        ],
    )
    paragraph(
        "raw — сразу после удаления фильтров, до восстановления; iteration_i — после "
        "дообучения. Все строки измерены после завершения выбора моделей. Эти test-метрики "
        "диагностические и не использованы для остановки. Полные IQR, повторные замеры и "
        "отношения для каждой диагностической строки сохранены в metrics.csv."
    )
    heading("9 Воспроизводимость и окружение")
    repeat = data["repeat"]
    paragraph(
        f"Полное повторное обучение baseline с тем же seed: val первого запуска "
        f"{fmt(repeat['baseline_val_pct'])}%, повтора {fmt(repeat['repeated_val_pct'])}%; "
        f"все тензоры state_dict побитово совпали: "
        f"{'да' if repeat['all_state_tensors_equal'] else 'нет'}. "
        "Это проверка полного состояния лучшего чекпойнта, включая BN-буферы, а не только "
        "одного числа accuracy. Она не означает побитовую переносимость на другой стек/железо."
    )
    table(
        ["Модель", "Первый b1, мс", "Повтор b1, мс", "Изменение, %"],
        [
            [
                r["model"],
                fmt(r["latency_ms"], 3),
                fmt(r["repeat_latency_ms"], 3),
                f"{r['latency_repeat_change_pct']:+.2f}",
            ]
            for r in s["rows"]
        ],
    )
    table(
        ["Компонент", "Зафиксированное значение"], [[key, str(value)] for key, value in env.items()]
    )
    paragraph(
        "Исключение INT8: в PyTorch 2.5 quantized.linear использует quantized_resize_cpu_, "
        "не поддерживающий строгий deterministic-режим. Контекст inference_settings временно "
        "отключает строгий режим только для INT8 evaluate/benchmark и затем восстанавливает "
        "исходную настройку обучения. Поэтому INT8-инференс не покрывается строгой гарантией "
        "детерминированности. Точная проверка повторного состояния baseline относится к FP32; "
        "исключение записано в environment.int8_determinism_exception."
    )
    paragraph(
        f"Seed={c['seed']}; фиксируются random, NumPy, torch и CUDA, генератор DataLoader "
        "и seed каждого worker; cuDNN benchmark отключён, включены детерминированные алгоритмы "
        "обучения с указанным исключением INT8-инференса. "
        "Python 3.11, torch 2.5.1, torchvision 0.20.1, NumPy 2.1.3 закреплены для "
        "совместимости с Pascal GTX 1070; используемый CUDA runtime указан в таблице "
        "(целевой стек CUDA 12.4). Сам факт наличия GPU не означает, что QAT/benchmark выполнялись на нём."
    )
    heading("10 Выводы по измеренным данным и ограничения")
    for name in MAIN[1:]:
        r = models[name]
        paragraph(
            f"{LABELS[name]} относительно учителя: Δ accuracy={r['delta_accuracy_pp']:+.2f} п. п., "
            f"размер={fmt(r['compression_x'])}×, CPU b1={fmt(r['speedup_x'])}×. "
            + ("Файл меньше; " if r["compression_x"] > 1 else "уменьшения файла нет; ")
            + ("медиана forward ниже." if r["speedup_x"] > 1 else "ускорения b1 не получено.")
        )
    comparisons = [
        ("KD−CE", "student_kd", "student_baseline"),
        ("Итеративный−одноразовый прунинг", "iterative_pruned", "single_pruned"),
        ("PTQ−KD FP32", "ptq_int8", "student_kd"),
        ("QAT−PTQ", "qat_int8", "ptq_int8"),
    ]
    for label, left, right in comparisons:
        paragraph(
            f"{label}: разность test accuracy "
            f"{models[left]['accuracy_pct'] - models[right]['accuracy_pct']:+.2f} п. п.; "
            f"отношение размеров правой к левой "
            f"{fmt(models[right]['size_mib'] / models[left]['size_mib'])}×; "
            f"отношение latency правой к левой "
            f"{fmt(models[right]['latency_ms'] / models[left]['latency_ms'])}×."
        )
    accurate = max((models[n] for n in MAIN), key=lambda r: r["accuracy_pct"])
    fast = min((models[n] for n in MAIN), key=lambda r: r["latency_ms"])
    small = min((models[n] for n in MAIN), key=lambda r: r["size_mib"])
    paragraph(
        f"Среди семи основных вариантов максимум test accuracy: {accurate['model']} "
        f"({fmt(accurate['accuracy_pct'])}%); минимум файла: {small['model']} "
        f"({fmt(small['size_mib'], 4)} МиБ); минимум медианы b1: {fast['model']} "
        f"({fmt(fast['latency_ms'], 3)} мс). Единственного победителя по всем критериям "
        "заранее нет; выбор зависит от допустимого падения качества и профиля нагрузки."
    )
    paragraph(
        "Ограничения: небольшая CNN и ограниченный бюджет обучения дают скромное качество "
        "по сравнению с сильными архитектурами CIFAR-10. KD и QAT не гарантируют улучшения, "
        "L1 — эвристика важности фильтров. Проверен один seed, а не распределение по seed; "
        "нет доверительных интервалов точности и статистической значимости разностей. "
        "Повтор baseline не заменяет независимые запуски. IQR описывает разброс времени "
        "внутри benchmark, не погрешность качества. CPU разделяется с другими процессами; "
        "нагрузка, частоты, backend и число потоков влияют на latency и повторные замеры. "
        "Результаты нельзя переносить на GPU, мобильное устройство или production без проверки. "
        "Порог прунинга контролирует val, а не гарантирует сохранение test accuracy. "
        "Дополнительные эпохи QAT и fine-tuning — отдельная вычислительная цена сжатия."
    )
    heading("11 Воспроизведение и артефакты")
    paragraph(
        "Команды выполняются из 5laba. Полный запуск скачивает CIFAR-10 при отсутствии "
        "локальных данных; CPU fallback доступен при отсутствии CUDA. Smoke — проверка "
        "интеграции на малых реальных выборках, не источник итоговых выводов."
    )
    blocks.append(
        (
            "code",
            "uv sync --locked\nuv run --locked python experiment.py\n"
            "uv run --locked python report.py --output ./output\n"
            "uv run --locked pytest -q\nuv run --locked ruff check core.py experiment.py report.py tests\n"
            "uv run --locked ruff format --check core.py experiment.py report.py tests",
        )
    )
    blocks.append(
        (
            "code",
            "uv run --locked python experiment.py --smoke\n"
            "uv run --locked python experiment.py --resume\n"
            "uv run --locked python experiment.py --smoke --resume",
        )
    )
    paragraph(
        "--resume требует той же конфигурации и SHA-256 исходников core.py/experiment.py; "
        "переиспользуются завершённые стадии, не промежуточная эпоха. Для новой конфигурации "
        "нужен новый --output; smoke хранится отдельно в output-smoke. Чекпойнты и data "
        "сохраняются локально и исключены из Git. Отчёт не запускает обучение, не меняет метрики "
        "и отказывается от smoke/неполных входов; числовые источники — summary.json, "
        "histories.json, kd_search.csv, pruning.csv, reproducibility.json, metrics.csv. "
        "Все четыре графика берутся из того же каталога --output."
    )
    heading("12 Источники")
    paragraph(
        "Задание task.md, локальный чеклист Чеклист.md; реализация core.py и experiment.py. "
        "Данные: CIFAR-10, A. Krizhevsky, https://www.cs.toronto.edu/~kriz/cifar.html. "
        "Дистилляция: Hinton, Vinyals, Dean, Distilling the Knowledge in a Neural Network (2015), "
        "https://arxiv.org/abs/1503.02531. PyTorch 2.5: "
        "https://pytorch.org/docs/2.5/quantization.html и "
        "https://pytorch.org/docs/2.5/generated/torch.nn.functional.kl_div.html."
    )
    return blocks


def markdown(blocks: list[tuple]) -> str:
    lines = [f"# Практическая работа №5. {TOPIC}", ""]
    for kind, *values in blocks:
        if kind == "heading":
            lines += [f"## {values[0]}", ""]
        elif kind == "paragraph":
            lines += [values[0], ""]
        elif kind == "code":
            lines += ["```bash", values[0], "```", ""]
        elif kind == "image":
            path, caption = values
            relative = os.path.relpath(path, ROOT)
            lines += [f"![{caption}]({quote(relative, safe='/.:')})", ""]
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
        return p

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
    title_line("Практическая работа №5", 14, after=14)
    title_line(TOPIC, 14, after=66)
    table = doc.add_table(rows=3, cols=3)
    for cells, texts in zip(
        table.rows,
        [
            ["Преподаватель", "________________", meta["teacher"]],
            ["Студент", "________________", meta["student"]],
            [f"{meta['group']}, {meta['record_book']}", "подпись, дата", "инициалы, фамилия"],
        ],
    ):
        for cell, text in zip(cells.cells, texts):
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
        elif kind in ("paragraph", "code"):
            p = doc.add_paragraph(values[0])
            if kind == "code":
                p.paragraph_format.first_line_indent = Cm(0)
                p.paragraph_format.line_spacing = 1.0
                for run in p.runs:
                    run.font.name, run.font.size = "Courier New", Pt(9)
        elif kind == "image":
            figure_number += 1
            p = doc.add_paragraph()
            p.paragraph_format.first_line_indent = Cm(0)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.add_run().add_picture(str(values[0]), width=Cm(16.5))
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
            for row_index, row_values in enumerate([headers, *rows]):
                cells = table.rows[0].cells if row_index == 0 else table.add_row().cells
                for cell, value in zip(cells, row_values):
                    cell.text = str(value)
                    for p in cell.paragraphs:
                        p.paragraph_format.first_line_indent = Cm(0)
                        p.paragraph_format.line_spacing = 1.0
                        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
                        for run in p.runs:
                            run.font.size = Pt(9 if len(headers) > 4 else 11)
                            run.bold = row_index == 0
            doc.add_paragraph()
    doc.core_properties.title = f"Практическая работа №5. {TOPIC}"
    doc.core_properties.author = meta["student"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    doc.save(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("./output"),
        help="Каталог завершённого полного эксперимента (по умолчанию ./output)",
    )
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        data = load_results(output)
        metadata = tomllib.loads((ROOT.parent / "sfu.toml").read_text(encoding="utf-8"))
        name = metadata["submit"].format(
            group_compact=metadata["meta"]["group"].replace("/", "_"), n=5
        )
        blocks = build_blocks(data, output)
        destination = ROOT / "report" / name
        write_docx(blocks, metadata, destination)
        (ROOT / "REPORT.md").write_text(markdown(blocks), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, ImportError) as error:
        parser.exit(1, f"Отчёт не создан: {error}\n")
    print(f"Созданы {ROOT / 'REPORT.md'} и {destination}")


if __name__ == "__main__":
    main()
