"""Offline regression tests for the compression primitives."""

from io import BytesIO

import pytest
import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.data import DataLoader, TensorDataset

from core import (
    SmallCNN,
    convert_qat,
    kd_loss,
    prepare_qat_model,
    prune_l1,
    quantize_ptq,
)


@pytest.fixture(autouse=True)
def deterministic_cpu():
    threads = torch.get_num_threads()
    engine = torch.backends.quantized.engine
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(17)
        torch.set_num_threads(1)
        yield
    torch.set_num_threads(threads)
    torch.backends.quantized.engine = engine


def test_smallcnn_layout_and_output():
    model = SmallCNN(channels=(4, 6, 8), num_classes=7)
    assert model.channels == (4, 6, 8)
    for block, inputs, outputs in zip(model.blocks, (3, 4, 6), (4, 6, 8)):
        assert isinstance(block, nn.Sequential)
        assert [type(layer) for layer in block] == [
            nn.Conv2d,
            nn.BatchNorm2d,
            nn.ReLU,
            nn.MaxPool2d,
        ]
        assert (block[0].in_channels, block[0].out_channels) == (inputs, outputs)
        assert block[0].bias is None
    assert model(torch.randn(2, 3, 32, 32)).shape == (2, 7)


@pytest.mark.parametrize("channels", [(), (0,), (-1, 4), (2.5,), (True,)])
def test_invalid_channels(channels):
    with pytest.raises(ValueError, match="channels"):
        SmallCNN(channels)


def test_pruning_selects_filters_and_copies_all_dependent_values():
    model = SmallCNN((4, 4, 4), num_classes=7).double().eval()
    model.blocks[0][0].weight.requires_grad_(False)
    # Layers 0/2 keep indices [1, 3], layer 1 keeps [0, 2].
    magnitudes = ((1, 4, 2, 3), (4, 1, 3, 2), (1, 4, 2, 3))
    expected = (torch.tensor([1, 3]), torch.tensor([0, 2]), torch.tensor([1, 3]))
    with torch.no_grad():
        for layer, values in zip(model.blocks, magnitudes):
            for channel, value in enumerate(values):
                layer[0].weight[channel].fill_(value)
            for offset, name in enumerate(("weight", "bias", "running_mean", "running_var")):
                getattr(layer[1], name).copy_(torch.arange(4) + 1 + offset * 10)
            layer[1].num_batches_tracked.fill_(12)
            layer[1].eps = 0.002
            layer[1].momentum = 0.2
        model.classifier.weight.copy_(torch.arange(28).reshape(7, 4))
        model.classifier.bias.copy_(torch.arange(7))
    original = {name: value.clone() for name, value in model.state_dict().items()}
    pruned = prune_l1(model, fraction=0.5)
    assert pruned.channels == (2, 2, 2)
    assert not pruned.training
    assert pruned.classifier.weight.dtype == torch.float64
    assert pruned.classifier.weight.device == model.classifier.weight.device
    assert not pruned.blocks[0][0].weight.requires_grad
    previous = torch.arange(3)
    for source, destination, kept in zip(model.blocks, pruned.blocks, expected):
        torch.testing.assert_close(destination[0].weight, source[0].weight[kept][:, previous])
        assert destination[0].in_channels == len(previous)
        assert destination[0].out_channels == len(kept)
        assert destination[1].num_features == len(kept)
        for name in ("weight", "bias", "running_mean", "running_var"):
            torch.testing.assert_close(
                getattr(destination[1], name), getattr(source[1], name)[kept]
            )
        assert destination[1].num_batches_tracked.item() == 12
        assert destination[1].eps == source[1].eps
        assert destination[1].momentum == source[1].momentum
        previous = kept
    torch.testing.assert_close(pruned.classifier.weight, model.classifier.weight[:, previous])
    torch.testing.assert_close(pruned.classifier.bias, model.classifier.bias)
    assert pruned(torch.randn(2, 3, 32, 32, dtype=torch.float64)).shape == (2, 7)
    for name, value in model.state_dict().items():
        torch.testing.assert_close(value, original[name])


def test_pruning_ties_prefer_lower_indices():
    model = SmallCNN((4,)).eval()
    with torch.no_grad():
        model.blocks[0][0].weight.fill_(1)
        model.blocks[0][1].bias.copy_(torch.arange(4))
    pruned = prune_l1(model, target_channels=(2,))
    torch.testing.assert_close(pruned.blocks[0][1].bias, torch.tensor([0.0, 1.0]))


def test_zero_pruning_is_independent_equivalent_copy():
    model = SmallCNN((3, 5)).eval()
    pruned = prune_l1(model, fraction=0)
    images = torch.randn(2, 3, 16, 16)
    torch.testing.assert_close(pruned(images), model(images))
    assert pruned.blocks[0][0].weight.data_ptr() != model.blocks[0][0].weight.data_ptr()


def test_pruning_fraction_edges_and_absolute_cumulative_budget():
    model = SmallCNN((5, 7, 9)).train()
    assert prune_l1(model, 0.3).channels == (3, 4, 6)
    assert prune_l1(model, 1).channels == (1, 1, 1)
    intermediate = prune_l1(model, target_channels=(4, 6, 8))
    iterative = prune_l1(intermediate, target_channels=(2, 3, 4))
    single = prune_l1(model, target_channels=(2, 3, 4))
    assert iterative.channels == single.channels == (2, 3, 4)
    assert iterative.training
    assert sum(p.numel() for p in iterative.parameters()) == sum(
        p.numel() for p in single.parameters()
    )
    assert iterative(torch.randn(2, 3, 32, 32)).shape == (2, 10)


@pytest.mark.parametrize("fraction", [-0.1, 1.1, float("nan"), float("inf")])
def test_invalid_pruning_fraction(fraction):
    with pytest.raises(ValueError, match="fraction"):
        prune_l1(SmallCNN((2, 4)), fraction)


@pytest.mark.parametrize("target", [(3, 4), (2,), (0, 4), (2, 4, 1), (1.5, 2)])
def test_invalid_pruning_targets(target):
    with pytest.raises(ValueError, match="channels"):
        prune_l1(SmallCNN((2, 4)), target_channels=target)


def test_kd_zero_alpha_is_cross_entropy():
    student = torch.randn(3, 5, requires_grad=True)
    teacher = torch.randn(3, 5, requires_grad=True)
    labels = torch.tensor([1, 2, 3])
    loss = kd_loss(student, teacher, labels, temperature=1, alpha=0)
    torch.testing.assert_close(loss, F.cross_entropy(student, labels))
    loss.backward()
    assert student.grad is not None
    assert teacher.grad is None


def test_kd_direction_temperature_scaling_and_detached_teacher():
    student = torch.tensor([[3.0, -1.0, 0.0], [0.0, 2.0, 1.0]], requires_grad=True)
    teacher = torch.tensor([[0.0, 2.0, 1.0], [-2.0, 0.0, 4.0]], requires_grad=True)
    labels = torch.tensor([2, 1])
    temperature, alpha = 2.0, 0.7
    teacher_probabilities = F.softmax(teacher.detach() / temperature, dim=1)
    expected_kl = (
        teacher_probabilities
        * (teacher_probabilities.log() - F.log_softmax(student / temperature, dim=1))
    ).sum() / student.shape[0]
    loss = kd_loss(student, teacher, labels, temperature, alpha)
    expected = alpha * temperature**2 * expected_kl + (1 - alpha) * F.cross_entropy(student, labels)
    torch.testing.assert_close(loss, expected)
    loss.backward()
    assert student.grad is not None and torch.isfinite(student.grad).all()
    assert student.grad.abs().sum() > 0
    assert teacher.grad is None


@pytest.mark.parametrize(
    "temperature,alpha",
    [
        (0, 0.5),
        (-1, 0.5),
        (float("nan"), 0.5),
        (float("inf"), 0.5),
        (1, -0.1),
        (1, 1.1),
        (1, float("nan")),
    ],
)
def test_invalid_kd_arguments(temperature, alpha):
    with pytest.raises(ValueError):
        kd_loss(torch.randn(2, 3), torch.randn(2, 3), torch.tensor([0, 1]), temperature, alpha)


def _serialized_size(model):
    buffer = BytesIO()
    torch.save(model.state_dict(), buffer)
    return buffer.getbuffer().nbytes


@pytest.fixture
def quantization_case():
    if "x86" not in torch.backends.quantized.supported_engines:
        pytest.skip("x86 INT8 backend is unavailable on this platform")
    model = SmallCNN((16, 24, 32))
    images = torch.randn(8, 3, 32, 32)
    labels = torch.arange(8) % 10
    return model, images, labels, DataLoader(TensorDataset(images, labels), batch_size=4)


def test_ptq_int8_forward_smaller_serialization_and_source_unchanged(quantization_case):
    model, images, _labels, loader = quantization_case
    original = {name: value.clone() for name, value in model.state_dict().items()}
    quantized = quantize_ptq(model, loader)
    assert model.training and not quantized.training
    assert isinstance(model.blocks[0][0], nn.Conv2d)
    assert isinstance(quantized.blocks[0][0], torch.ao.nn.intrinsic.quantized.ConvReLU2d)
    assert quantized.blocks[0][0].weight().dtype == torch.qint8
    with torch.inference_mode():
        output = quantized(images)
    assert output.shape == (8, 10)
    assert output.dtype == torch.float32 and torch.isfinite(output).all()
    assert _serialized_size(quantized) < _serialized_size(model)
    for name, value in model.state_dict().items():
        torch.testing.assert_close(value, original[name])


def test_ptq_rejects_empty_calibration(quantization_case):
    model, images, labels, _loader = quantization_case
    with pytest.raises(ValueError, match="nonempty"):
        quantize_ptq(model, [])
    with pytest.raises(ValueError, match="nonempty"):
        quantize_ptq(model, [(images[:0], labels[:0])])


def test_qat_train_convert_and_smaller_serialization(quantization_case):
    model, images, labels, _loader = quantization_case
    model.eval()
    original = {name: value.clone() for name, value in model.state_dict().items()}
    prepared = prepare_qat_model(model)
    assert prepared.training and not model.training
    assert isinstance(prepared.blocks[0][0], torch.ao.nn.intrinsic.qat.ConvBnReLU2d)
    optimizer = torch.optim.SGD(prepared.parameters(), lr=0.001)
    optimizer.zero_grad()
    loss = F.cross_entropy(prepared(images), labels)
    loss.backward()
    optimizer.step()
    assert prepared.blocks[0][0].weight.grad is not None
    quantized = convert_qat(prepared)
    assert prepared.training and not quantized.training
    assert isinstance(prepared.blocks[0][0], torch.ao.nn.intrinsic.qat.ConvBnReLU2d)
    assert quantized.blocks[0][0].weight().dtype == torch.qint8
    with torch.inference_mode():
        output = quantized(images)
    assert output.shape == (8, 10) and torch.isfinite(output).all()
    assert _serialized_size(quantized) < _serialized_size(model)
    for name, value in model.state_dict().items():
        torch.testing.assert_close(value, original[name])


def test_invalid_quantization_backend():
    model = SmallCNN((2,))
    with pytest.raises(ValueError, match="backend"):
        quantize_ptq(model, [], backend="not-an-engine")
    with pytest.raises(ValueError, match="backend"):
        prepare_qat_model(model, backend="none")
