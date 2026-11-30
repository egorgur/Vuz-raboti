"""Small CNN and reusable distillation, structured pruning, and INT8 helpers."""

from __future__ import annotations

import copy
import math
from numbers import Integral
from typing import Iterable, Sequence

import torch
from torch import Tensor, nn
from torch.nn import functional as F
from torch.ao import quantization as tq


def _channel_tuple(channels: Sequence[int]) -> tuple[int, ...]:
    result = tuple(channels)
    if not result or any(
        isinstance(width, bool) or not isinstance(width, Integral) or width < 1 for width in result
    ):
        raise ValueError("channels must be a nonempty sequence of positive integers")
    return tuple(int(width) for width in result)


class SmallCNN(nn.Module):
    """CIFAR-sized CNN with eager static quantization boundaries."""

    def __init__(self, channels=(32, 64, 128), num_classes=10):
        super().__init__()
        self.channels = _channel_tuple(channels)
        if (
            isinstance(num_classes, bool)
            or not isinstance(num_classes, Integral)
            or num_classes < 1
        ):
            raise ValueError("num_classes must be a positive integer")
        self.quant = tq.QuantStub()
        self.blocks = nn.ModuleList()
        in_channels = 3
        for out_channels in self.channels:
            self.blocks.append(
                nn.Sequential(
                    nn.Conv2d(in_channels, out_channels, 3, padding=1, bias=False),
                    nn.BatchNorm2d(out_channels),
                    nn.ReLU(),
                    nn.MaxPool2d(2),
                )
            )
            in_channels = out_channels
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.classifier = nn.Linear(self.channels[-1], num_classes)
        self.dequant = tq.DeQuantStub()

    def forward(self, images: Tensor) -> Tensor:
        features = self.quant(images)
        for block in self.blocks:
            features = block(features)
        features = self.pool(features).flatten(1)
        return self.dequant(self.classifier(features))


def kd_loss(
    student_logits: Tensor,
    teacher_logits: Tensor,
    labels: Tensor,
    temperature: float = 4.0,
    alpha: float = 0.5,
) -> Tensor:
    """Return alpha*T²*KL(teacher || student) + (1-alpha)*CE.

    PyTorch's kl_div takes student log probabilities as its input and teacher
    probabilities as its target. This conventional distillation direction is
    the reverse of the KL direction printed in the lab checklist. The teacher
    is detached; callers must additionally use teacher.eval() for inference.
    """
    if not math.isfinite(temperature) or temperature <= 0:
        raise ValueError("temperature must be finite and positive")
    if not math.isfinite(alpha) or not 0 <= alpha <= 1:
        raise ValueError("alpha must be finite and in [0, 1]")
    cross_entropy = F.cross_entropy(student_logits, labels)
    if alpha == 0:
        return cross_entropy
    divergence = F.kl_div(
        F.log_softmax(student_logits / temperature, dim=1),
        F.softmax(teacher_logits.detach() / temperature, dim=1),
        reduction="batchmean",
    )
    return alpha * temperature**2 * divergence + (1 - alpha) * cross_entropy


def prune_l1(
    model: SmallCNN,
    fraction: float = 0.3,
    target_channels: Sequence[int] | None = None,
) -> SmallCNN:
    """Physically remove low-L1 output filters and propagate channel indices.

    Without an absolute target, each layer retains max(1, floor(width*(1-f))).
    fraction is in [0, 1]; even 1 retains one channel per layer. Absolute
    target_channels overrides these counts and cannot grow any layer. Scores
    use each original, complete filter before its input channels are sliced.
    Ties prefer the lower index; surviving channels retain their original order.
    The source model is untouched; prune only an unfused floating-point CNN.
    """
    if not math.isfinite(fraction) or not 0 <= fraction <= 1:
        raise ValueError("fraction must be finite and in [0, 1]")
    widths = model.channels
    targets = (
        tuple(max(1, int(width * (1 - fraction))) for width in widths)
        if target_channels is None
        else _channel_tuple(target_channels)
    )
    if len(targets) != len(widths) or any(target > width for target, width in zip(targets, widths)):
        raise ValueError("target_channels must match the layer count and cannot grow layers")
    if any(type(block[0]) is not nn.Conv2d for block in model.blocks):
        raise ValueError("pruning requires unfused floating-point Conv2d blocks")

    reference = model.classifier.weight
    result = SmallCNN(targets, num_classes=model.classifier.out_features).to(
        device=reference.device, dtype=reference.dtype
    )
    previous = torch.arange(3, device=reference.device)
    with torch.no_grad():
        for source, destination, count in zip(model.blocks, result.blocks, targets):
            conv, bn = source[0], source[1]
            scores = conv.weight.abs().sum(dim=(1, 2, 3))
            kept = torch.argsort(scores, descending=True, stable=True)[:count].sort().values
            destination[0].weight.copy_(conv.weight[kept][:, previous])
            destination[0].weight.requires_grad_(conv.weight.requires_grad)
            for name in ("weight", "bias", "running_mean", "running_var"):
                source_value = getattr(bn, name)
                destination_value = getattr(destination[1], name)
                destination_value.copy_(source_value[kept])
                if isinstance(source_value, nn.Parameter):
                    destination_value.requires_grad_(source_value.requires_grad)
            destination[1].num_batches_tracked.copy_(bn.num_batches_tracked)
            destination[1].eps = bn.eps
            destination[1].momentum = bn.momentum
            previous = kept
        result.classifier.weight.copy_(model.classifier.weight[:, previous])
        result.classifier.bias.copy_(model.classifier.bias)
        result.classifier.weight.requires_grad_(model.classifier.weight.requires_grad)
        result.classifier.bias.requires_grad_(model.classifier.bias.requires_grad)
    return result.train(model.training)


def _set_backend(backend: str) -> None:
    if backend == "none" or backend not in torch.backends.quantized.supported_engines:
        raise ValueError(f"unsupported quantization backend: {backend!r}")
    # Eager quantized operators use this process-wide engine, not a model setting.
    torch.backends.quantized.engine = backend


def _fuse_blocks(model: SmallCNN, qat: bool) -> None:
    fuse = tq.fuse_modules_qat if qat else tq.fuse_modules
    for block in model.blocks:
        fuse(block, [["0", "1", "2"]], inplace=True)


def quantize_ptq(
    model: SmallCNN,
    calibration_loader: Iterable[tuple[Tensor, Tensor]],
    backend: str = "x86",
) -> SmallCNN:
    """Copy to CPU float32, fuse, calibrate on (images, labels), and convert.

    Calibration must be nonempty and use train/validation data, never test data.
    INT8 inference is CPU-only. Selecting backend changes PyTorch's global
    quantized engine; the input model and its training mode remain unchanged.
    """
    _set_backend(backend)
    result = copy.deepcopy(model).cpu().float().eval()
    _fuse_blocks(result, qat=False)
    result.qconfig = tq.get_default_qconfig(backend)
    result._quantization_backend = backend
    tq.prepare(result, inplace=True)
    batches = 0
    with torch.inference_mode():
        for images, _labels in calibration_loader:
            if images.shape[0] == 0:
                continue
            result(images.detach().cpu().float())
            batches += 1
    if batches == 0:
        raise ValueError("calibration_loader must contain at least one nonempty batch")
    tq.convert(result, inplace=True)
    return result


def prepare_qat_model(model: SmallCNN, backend: str = "x86") -> SmallCNN:
    """Return a CPU float32 training copy with fused blocks and fake quantization."""
    _set_backend(backend)
    result = copy.deepcopy(model).cpu().float().train()
    _fuse_blocks(result, qat=True)
    result.qconfig = tq.get_default_qat_qconfig(backend)
    result._quantization_backend = backend
    tq.prepare_qat(result, inplace=True)
    return result


def convert_qat(model: SmallCNN) -> SmallCNN:
    """Convert a trained/prepared QAT copy to CPU INT8 without modifying it."""
    _set_backend(getattr(model, "_quantization_backend", "x86"))
    result = copy.deepcopy(model).cpu().eval()
    tq.convert(result, inplace=True)
    return result
