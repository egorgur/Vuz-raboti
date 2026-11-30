import copy

import torch
from torch.utils.data import TensorDataset

from core import SmallCNN, quantize_ptq
from experiment import Config, fit, make_loader, measure, parameter_count, seed_everything


def test_training_is_repeatable_and_checkpoint_restores_best(tmp_path):
    torch.set_num_threads(1)
    config = Config(batch_size=4, workers=0, threads=1)
    data = TensorDataset(torch.randn(12, 3, 32, 32), torch.arange(12) % 10)
    validation = make_loader(data, config)
    trained = []
    for name in ("first", "repeat"):
        seed_everything(config.seed)
        model = SmallCNN((4, 8, 12))
        trained.append(
            fit(model, name, data, validation, config, tmp_path, torch.device("cpu"), 2, 0.01)
        )
    first, history, accuracy = trained[0]
    repeated, repeated_history, repeated_accuracy = trained[1]
    assert accuracy == repeated_accuracy
    assert [r["val_loss"] for r in history] == [r["val_loss"] for r in repeated_history]
    assert all(
        torch.equal(value, repeated.state_dict()[key]) for key, value in first.state_dict().items()
    )
    restored, _, restored_accuracy = fit(
        SmallCNN((4, 8, 12)),
        "first",
        data,
        validation,
        config,
        tmp_path,
        torch.device("cpu"),
        2,
        0.01,
        resume=True,
    )
    assert restored_accuracy == accuracy
    assert all(
        torch.equal(value, restored.state_dict()[key]) for key, value in first.state_dict().items()
    )


def test_distillation_training_does_not_update_teacher(tmp_path):
    torch.set_num_threads(1)
    config = Config(batch_size=4, workers=0)
    data = TensorDataset(torch.randn(8, 3, 32, 32), torch.arange(8))
    teacher = SmallCNN((4, 8, 12))
    initial = copy.deepcopy(teacher.state_dict())
    fit(
        SmallCNN((2, 4, 6)),
        "kd",
        data,
        make_loader(data, config),
        config,
        tmp_path,
        torch.device("cpu"),
        1,
        0.01,
        teacher=teacher,
    )
    assert all(torch.equal(value, teacher.state_dict()[key]) for key, value in initial.items())
    assert all(parameter.grad is None for parameter in teacher.parameters())


def test_int8_measurements_include_packed_parameters(tmp_path):
    torch.set_num_threads(1)
    config = Config(batch_size=4, workers=0, benchmark_repeats=3, benchmark_warmup=1)
    data = TensorDataset(torch.randn(8, 3, 32, 32), torch.arange(8))
    model = SmallCNN()
    quantized = quantize_ptq(model, make_loader(data, config))
    # Fusion removes trainable BN and folds its bias into each convolution.
    expected = parameter_count(model) - sum(model.channels)
    assert parameter_count(quantized) == expected
    torch.use_deterministic_algorithms(True)
    row = measure(quantized, "quantized", make_loader(data, config), config, tmp_path)
    assert torch.are_deterministic_algorithms_enabled()
    assert row["parameters"] == expected
    assert row["size_mib"] > 0
    assert row["latency_ms"] > 0
    assert row["throughput_images_s"] > 0
