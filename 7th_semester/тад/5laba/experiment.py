"""Reproducible CIFAR-10 compression experiment; all selection uses validation only."""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import os
import platform
import random
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
import torchvision
from torch import nn
from torch.utils.data import DataLoader, Subset
from torchvision import datasets, transforms

from core import SmallCNN, convert_qat, kd_loss, prepare_qat_model, prune_l1, quantize_ptq

ROOT = Path(__file__).resolve().parent


@dataclass
class Config:
    seed: int = 42
    teacher_epochs: int = 25
    student_epochs: int = 15
    fine_epochs: int = 3
    qat_epochs: int = 3
    batch_size: int = 256
    threads: int = 2
    workers: int = 2
    learning_rate: float = 0.05
    calibration_samples: int = 1024
    pruning_step: float = 0.15
    pruning_iterations: int = 3
    max_drop_pp: float = 2.0
    benchmark_repeats: int = 80
    benchmark_warmup: int = 15
    throughput_batch: int = 64
    backend: str = "x86"
    smoke: bool = False
    verify_repeat: bool = True


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    torch.use_deterministic_algorithms(True)


def worker_seed(_worker_id: int) -> None:
    seed = torch.initial_seed() % (2**32)
    random.seed(seed)
    np.random.seed(seed)


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def make_loader(dataset, config: Config, shuffle: bool = False, seed: int | None = None):
    generator = torch.Generator().manual_seed(config.seed if seed is None else seed)
    return DataLoader(
        dataset,
        batch_size=config.batch_size,
        shuffle=shuffle,
        num_workers=config.workers,
        worker_init_fn=worker_seed,
        generator=generator,
        persistent_workers=False,
    )


def prepare_data(data_dir: Path, config: Config, output: Path):
    normalize = transforms.Normalize((0.4914, 0.4822, 0.4465), (0.2470, 0.2435, 0.2616))
    plain = transforms.Compose([transforms.ToTensor(), normalize])
    augment = transforms.Compose(
        [transforms.RandomCrop(32, padding=4), transforms.RandomHorizontalFlip(), *plain.transforms]
    )
    train_aug = datasets.CIFAR10(data_dir, train=True, download=True, transform=augment)
    train_plain = datasets.CIFAR10(data_dir, train=True, download=False, transform=plain)
    test = datasets.CIFAR10(data_dir, train=False, download=True, transform=plain)
    permutation = torch.randperm(
        50000, generator=torch.Generator().manual_seed(config.seed)
    ).tolist()
    train_indices, val_indices = permutation[5000:], permutation[:5000]
    if config.smoke:
        train_indices, val_indices = train_indices[:512], val_indices[:128]
        test = Subset(test, list(range(128)))
    write_json(output / "split.json", {"train": train_indices, "validation": val_indices})
    calibration_indices = train_indices[: min(config.calibration_samples, len(train_indices))]
    return (
        Subset(train_aug, train_indices),
        Subset(train_plain, val_indices),
        test,
        Subset(train_plain, calibration_indices),
    )


@contextmanager
def inference_settings(model):
    deterministic = torch.are_deterministic_algorithms_enabled()
    warn_only = torch.is_deterministic_algorithms_warn_only_enabled()
    quantized = any(isinstance(layer, torch.ao.nn.quantized.Linear) for layer in model.modules())
    # PyTorch 2.5 quantized.linear uses quantized_resize_cpu_, excluded from strict determinism.
    if quantized and deterministic:
        torch.use_deterministic_algorithms(False)
    try:
        yield
    finally:
        torch.use_deterministic_algorithms(deterministic, warn_only=warn_only)


@torch.inference_mode()
def evaluate(model, loader, device: torch.device) -> dict:
    model.eval()
    total_loss, correct, count = 0.0, 0, 0
    with inference_settings(model):
        for images, labels in loader:
            images, labels = images.to(device), labels.to(device)
            logits = model(images)
            total_loss += nn.functional.cross_entropy(logits, labels, reduction="sum").item()
            correct += (logits.argmax(1) == labels).sum().item()
            count += len(labels)
    if not count:
        raise ValueError("Cannot evaluate an empty dataset")
    return {"loss": total_loss / count, "accuracy_pct": 100.0 * correct / count}


def fit(
    model,
    name: str,
    train_data,
    val_loader,
    config: Config,
    output: Path,
    device: torch.device,
    epochs: int,
    lr: float,
    teacher=None,
    temperature: float = 4.0,
    alpha: float = 0.5,
    qat: bool = False,
    resume: bool = False,
):
    checkpoint = output / "checkpoints" / f"{name}.pt"
    if resume and checkpoint.exists():
        saved = torch.load(checkpoint, map_location="cpu", weights_only=True)
        model.load_state_dict(saved["state_dict"])
        print(f"Restored {name}: val={saved['best_val_pct']:.2f}%", flush=True)
        return model.to(device), saved["history"], saved["best_val_pct"]
    seed_everything(config.seed)
    loader = make_loader(train_data, config, shuffle=True)
    model.to(device)
    if teacher is not None:
        teacher.to(device).eval()
        teacher.requires_grad_(False)
    optimizer = torch.optim.SGD(model.parameters(), lr=lr, momentum=0.9, weight_decay=5e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    best_accuracy = -1.0
    best_state = None
    history = []
    for epoch in range(epochs):
        started = time.perf_counter()
        model.train()
        if qat and epoch >= max(1, epochs // 2):
            model.apply(torch.ao.nn.intrinsic.qat.freeze_bn_stats)
        if qat and epoch == epochs - 1 and epochs > 1:
            model.apply(torch.ao.quantization.disable_observer)
        loss_sum, correct, count = 0.0, 0, 0
        for images, labels in loader:
            images, labels = images.to(device), labels.to(device)
            optimizer.zero_grad(set_to_none=True)
            logits = model(images)
            if teacher is None:
                loss = nn.functional.cross_entropy(logits, labels)
            else:
                with torch.no_grad():
                    teacher_logits = teacher(images)
                loss = kd_loss(logits, teacher_logits, labels, temperature, alpha)
            loss.backward()
            optimizer.step()
            loss_sum += loss.item() * len(labels)
            correct += (logits.argmax(1) == labels).sum().item()
            count += len(labels)
        validation = evaluate(model, val_loader, device)
        history.append(
            {
                "epoch": epoch + 1,
                "train_loss": loss_sum / count,
                "train_accuracy_pct": 100.0 * correct / count,
                "val_loss": validation["loss"],
                "val_accuracy_pct": validation["accuracy_pct"],
                "seconds": time.perf_counter() - started,
            }
        )
        print(
            f"{name} {epoch + 1}/{epochs}: loss={loss_sum / count:.4f} "
            f"val={validation['accuracy_pct']:.2f}% ({history[-1]['seconds']:.1f}s)",
            flush=True,
        )
        if validation["accuracy_pct"] > best_accuracy:
            best_accuracy = validation["accuracy_pct"]
            best_state = copy.deepcopy(model.cpu().state_dict())
            model.to(device)
        scheduler.step()
    model.load_state_dict(best_state)
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"state_dict": best_state, "history": history, "best_val_pct": best_accuracy}, checkpoint
    )
    return model.to(device), history, best_accuracy


@torch.inference_mode()
def benchmark(model, config: Config) -> dict:
    model.cpu().eval()
    results = {}
    generator = torch.Generator().manual_seed(config.seed)
    with inference_settings(model):
        for batch, prefix in ((1, "latency"), (config.throughput_batch, "batch")):
            images = torch.randn(batch, 3, 32, 32, generator=generator)
            for _ in range(config.benchmark_warmup):
                model(images)
            durations = []
            for _ in range(config.benchmark_repeats):
                start = time.perf_counter_ns()
                model(images)
                durations.append((time.perf_counter_ns() - start) / 1e6)
            median = float(np.median(durations))
            results[f"{prefix}_ms"] = median
            results[f"{prefix}_iqr_ms"] = float(
                np.percentile(durations, 75) - np.percentile(durations, 25)
            )
            if batch != 1:
                results["throughput_images_s"] = batch * 1000.0 / median
    return results


def parameter_count(model) -> int:
    # Quantized Linear packs its parameters, so model.parameters() alone is insufficient.
    total = 0
    for module in model.modules():
        if isinstance(module, (nn.Conv2d, nn.Linear, nn.BatchNorm2d)):
            total += sum(parameter.numel() for parameter in module.parameters(recurse=False))
        elif isinstance(module, (torch.ao.nn.quantized.Conv2d, torch.ao.nn.quantized.Linear)):
            total += module.weight().numel()
            if module.bias() is not None:
                total += module.bias().numel()
    return total


def measure(model, name: str, test_loader, config: Config, output: Path) -> dict:
    model.cpu().eval()
    checkpoint = output / "checkpoints" / f"{name}_inference.pt"
    checkpoint.parent.mkdir(exist_ok=True, parents=True)
    torch.save(model.state_dict(), checkpoint)
    accuracy = evaluate(model, test_loader, torch.device("cpu"))["accuracy_pct"]
    first, repeat = benchmark(model, config), benchmark(model, config)
    return {
        "model": name,
        "channels": "-".join(map(str, model.channels)),
        "parameters": parameter_count(model),
        "size_mib": checkpoint.stat().st_size / (1024**2),
        "accuracy_pct": accuracy,
        **first,
        "repeat_latency_ms": repeat["latency_ms"],
        "latency_repeat_change_pct": 100 * (repeat["latency_ms"] / first["latency_ms"] - 1),
    }


def plot_results(rows, histories, pruning_rows, output: Path):
    for metric, xlabel, filename in (
        ("size_mib", "Размер state_dict, МиБ", "accuracy_size.png"),
        ("latency_ms", "Медиана CPU batch=1, мс", "accuracy_latency.png"),
    ):
        fig, ax = plt.subplots(figsize=(10, 6))
        for row in rows:
            if "raw" in row["model"] or row["model"].startswith("iteration_"):
                continue
            ax.scatter(row[metric], row["accuracy_pct"])
            ax.annotate(
                row["model"],
                (row[metric], row["accuracy_pct"]),
                fontsize=8,
                xytext=(4, 4),
                textcoords="offset points",
            )
        ax.set(xlabel=xlabel, ylabel="Test accuracy, %")
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(output / filename, dpi=160)
        plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for name, history in histories.items():
        if name not in ("teacher", "student_baseline", "student_kd"):
            continue
        epochs = [entry["epoch"] for entry in history]
        axes[0].plot(epochs, [entry["train_loss"] for entry in history], label=name)
        axes[0].plot(epochs, [entry["val_loss"] for entry in history], linestyle="--", alpha=0.7)
        axes[1].plot(
            epochs, [entry["train_accuracy_pct"] for entry in history], linestyle="--", alpha=0.7
        )
        axes[1].plot(epochs, [entry["val_accuracy_pct"] for entry in history], label=name)
    axes[0].set(xlabel="Эпоха", ylabel="Loss: train (сплошная), val CE (пунктир)")
    axes[1].set(xlabel="Эпоха", ylabel="Accuracy: val (сплошная), train (пунктир), %")
    for ax in axes:
        ax.legend()
        ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(output / "training.png", dpi=160)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(
        [0] + [r["removed_fraction"] * 100 for r in pruning_rows],
        [pruning_rows[0]["reference_val_pct"]] + [r["val_after_pct"] for r in pruning_rows],
        marker="o",
        label="После дообучения",
    )
    ax.plot(
        [r["removed_fraction"] * 100 for r in pruning_rows],
        [r["val_before_pct"] for r in pruning_rows],
        marker="x",
        label="Сразу после удаления",
    )
    ax.set(xlabel="Удалено фильтров, %", ylabel="Validation accuracy, %")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(output / "pruning.png", dpi=160)
    plt.close(fig)


def environment(device, config: Config) -> dict:
    cpu = platform.processor()
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        cpu = next(
            (
                line.split(":", 1)[1].strip()
                for line in cpuinfo.read_text().splitlines()
                if line.startswith("model name")
            ),
            cpu,
        )
    return {
        "python": platform.python_version(),
        "torch": torch.__version__,
        "torchvision": torchvision.__version__,
        "numpy": np.__version__,
        "platform": platform.platform(),
        "cpu": cpu,
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "training_device": str(device),
        "inference_device": "cpu",
        "threads": torch.get_num_threads(),
        "interop_threads": torch.get_num_interop_threads(),
        "quantization_backend": config.backend,
        "deterministic_algorithms": torch.are_deterministic_algorithms_enabled(),
        "int8_determinism_exception": "Strict deterministic mode temporarily disabled only for INT8 inference: quantized_resize_cpu_ is unsupported in PyTorch 2.5",
        "cuda": torch.version.cuda,
        "cudnn": torch.backends.cudnn.version(),
    }


def run(config: Config, data_dir: Path, output: Path, requested_device: str, resume: bool):
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    torch.set_num_threads(config.threads)
    torch.set_num_interop_threads(1)
    seed_everything(config.seed)
    if config.backend not in torch.backends.quantized.supported_engines:
        raise ValueError(f"Unsupported INT8 backend: {config.backend}")
    torch.backends.quantized.engine = config.backend
    use_cuda = requested_device != "cpu" and torch.cuda.is_available()
    device = torch.device("cuda" if use_cuda else "cpu")
    if requested_device == "cuda" and not use_cuda:
        print("CUDA unavailable: falling back to CPU", flush=True)
    output.mkdir(parents=True, exist_ok=True)
    config_path = output / "config.json"
    source_hashes = {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in ("core.py", "experiment.py")
    }
    identity = {"config": asdict(config), "source_sha256": source_hashes}
    if config_path.exists():
        previous = json.loads(config_path.read_text())
        if not resume:
            raise ValueError(
                f"Output already contains a run: {output}. Use --resume or a new --output"
            )
        if previous != identity:
            raise ValueError(
                "Resume requires the same configuration and source code; choose a new output"
            )
    write_json(config_path, identity)
    write_json(output / "environment.json", environment(device, config))
    train_data, val_data, test_data, calibration_data = prepare_data(data_dir, config, output)
    val_loader = make_loader(val_data, config)
    calibration_loader = make_loader(calibration_data, config)
    histories, models, kd_trials = {}, {}, []

    def train(model, name, epochs, lr, **kwargs):
        trained, history, accuracy = fit(
            model,
            name,
            train_data,
            val_loader,
            config,
            output,
            kwargs.pop("device", device),
            epochs,
            lr,
            resume=resume,
            **kwargs,
        )
        histories[name] = history
        write_json(output / "histories.json", histories)
        return trained, accuracy

    seed_everything(config.seed)
    teacher, _ = train(
        SmallCNN((64, 128, 256)), "teacher", config.teacher_epochs, config.learning_rate
    )
    models["teacher"] = copy.deepcopy(teacher).cpu()
    seed_everything(config.seed)
    baseline, baseline_val = train(
        SmallCNN(), "student_baseline", config.student_epochs, config.learning_rate
    )
    models["student_baseline"] = copy.deepcopy(baseline).cpu()
    if config.verify_repeat:
        seed_everything(config.seed)
        repeated, repeated_val = train(
            SmallCNN(), "baseline_repeat", config.student_epochs, config.learning_rate
        )
        states_equal = all(
            torch.equal(value.cpu(), repeated.state_dict()[name].cpu())
            for name, value in baseline.state_dict().items()
        )
        write_json(
            output / "reproducibility.json",
            {
                "baseline_val_pct": baseline_val,
                "repeated_val_pct": repeated_val,
                "all_state_tensors_equal": states_equal,
                "note": "Full baseline training repeated with identical initialization, augmentation and batch order; timing is measured separately twice for each model.",
            },
        )
        del repeated
    del baseline
    best_val, best_student, best_trial = -1.0, None, None
    grid = [(2.0, 0.5), (2.0, 0.9), (4.0, 0.5), (4.0, 0.9)]
    if config.smoke:
        grid = [(2.0, 0.5), (4.0, 0.9)]
    for temperature, alpha in grid:
        name = f"kd_t{temperature:g}_a{alpha:g}"
        seed_everything(config.seed)
        student, validation = train(
            SmallCNN(),
            name,
            config.student_epochs,
            config.learning_rate,
            teacher=teacher,
            temperature=temperature,
            alpha=alpha,
        )
        trial = {
            "name": name,
            "temperature": temperature,
            "alpha": alpha,
            "val_accuracy_pct": validation,
        }
        kd_trials.append(trial)
        write_csv(output / "kd_search.csv", kd_trials)
        if validation > best_val:
            best_val, best_student, best_trial = validation, copy.deepcopy(student).cpu(), trial
            histories["student_kd"] = histories[name]
        del student
    models["student_kd"] = copy.deepcopy(best_student)
    del teacher
    if device.type == "cuda":
        torch.cuda.empty_cache()
    reference_channels = best_student.channels
    current = copy.deepcopy(best_student)
    pruning_rows = []
    stop_reason = "target_iterations"
    for iteration in range(1, config.pruning_iterations + 1):
        target = tuple(
            max(1, int(width * (1 - config.pruning_step) ** iteration))
            for width in reference_channels
        )
        current = prune_l1(current, target_channels=target).to(device)
        before = evaluate(current, val_loader, device)["accuracy_pct"]
        raw_name = f"iteration_{iteration}_raw"
        models[raw_name] = copy.deepcopy(current).cpu()
        current, after = train(current, f"iteration_{iteration}", config.fine_epochs, 0.005)
        name = f"iteration_{iteration}"
        models[name] = copy.deepcopy(current).cpu()
        pruning_rows.append(
            {
                "iteration": iteration,
                "channels": "-".join(map(str, target)),
                "removed_fraction": 1 - sum(target) / sum(reference_channels),
                "reference_val_pct": best_val,
                "val_before_pct": before,
                "val_after_pct": after,
                "drop_pp": best_val - after,
            }
        )
        write_csv(output / "pruning.csv", pruning_rows)
        if best_val - after > config.max_drop_pp:
            stop_reason = "validation_drop_threshold_exceeded"
            break
    models["iterative_pruned"] = copy.deepcopy(current).cpu()
    single = prune_l1(best_student, target_channels=current.channels).to(device)
    models["single_pruned_raw"] = copy.deepcopy(single).cpu()
    single, _ = train(single, "single_pruned", config.fine_epochs * len(pruning_rows), 0.005)
    models["single_pruned"] = copy.deepcopy(single).cpu()
    del single, current
    models["ptq_int8"] = quantize_ptq(best_student, calibration_loader, config.backend)
    qat_model = prepare_qat_model(best_student, config.backend)
    qat_model, _ = train(
        qat_model, "qat", config.qat_epochs, 0.001, device=torch.device("cpu"), qat=True
    )
    models["qat_int8"] = convert_qat(qat_model)
    write_json(output / "histories.json", histories)

    # No test-loader use above this point: all tuning and early stopping are complete.
    test_loader = make_loader(test_data, config)
    rows = []
    for name, model in models.items():
        row = measure(model, name, test_loader, config, output)
        rows.append(row)
        print(
            f"TEST {name}: {row['accuracy_pct']:.2f}%, {row['size_mib']:.3f} MiB, {row['latency_ms']:.3f} ms",
            flush=True,
        )
    teacher_row = rows[0]
    for row in rows:
        row.update(
            compression_x=teacher_row["size_mib"] / row["size_mib"],
            speedup_x=teacher_row["latency_ms"] / row["latency_ms"],
            delta_accuracy_pp=row["accuracy_pct"] - teacher_row["accuracy_pct"],
        )
    write_csv(output / "metrics.csv", rows)
    summary = {
        "config": asdict(config),
        "environment": environment(device, config),
        "data": {
            "train": len(train_data),
            "validation": len(val_data),
            "test": len(test_data),
            "calibration": len(calibration_data),
        },
        "kd_best": best_trial,
        "iterative_stop_reason": stop_reason,
        "iterative_steps": len(pruning_rows),
        "pruning_source": "student_kd",
        "rows": rows,
        "complete": True,
        "smoke_not_for_conclusions": config.smoke,
    }
    write_json(output / "summary.json", summary)
    plot_results(rows, histories, pruning_rows, output)
    print(f"Completed. Results: {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--smoke", action="store_true", help="Tiny real-data integration check, not final results"
    )
    parser.add_argument(
        "--no-repeat", action="store_true", help="Skip full baseline reproducibility repeat"
    )
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if args.threads < 1 or args.workers < 0:
        parser.error("threads must be positive; workers must be non-negative")
    config = Config(
        threads=args.threads,
        workers=args.workers,
        smoke=args.smoke,
        verify_repeat=not args.no_repeat,
    )
    if args.smoke:
        config.teacher_epochs = config.student_epochs = config.fine_epochs = config.qat_epochs = 1
        config.batch_size = 64
        config.benchmark_repeats = 10
        config.benchmark_warmup = 3
        config.pruning_iterations = 2
    output = args.output or ROOT / ("output-smoke" if args.smoke else "output")
    try:
        run(config, args.data, output, args.device, args.resume)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        parser.exit(1, f"Experiment failed: {error}\n")


if __name__ == "__main__":
    main()
