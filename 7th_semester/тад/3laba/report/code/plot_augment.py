"""Рисунок для отчета: исходные изображения и их аугментированные версии."""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

PROJECT = Path(__file__).resolve().parents[2] / "fashion-mlops"
OUT = Path(__file__).resolve().parents[1] / "images" / "augment_examples.png"
CLASSES = ["T-shirt/top", "Trouser", "Pullover", "Dress", "Coat",
           "Sandal", "Shirt", "Sneaker", "Bag", "Ankle boot"]

data = np.load(PROJECT / "data/augmented/train.npz")
x, y = data["x"], data["y"]
n = len(x) // 2  # первая половина — исходные, вторая — аугментированные копии

idx = [int(np.flatnonzero(y[:n] == c)[0]) for c in range(10)]
fig, axes = plt.subplots(2, 10, figsize=(13, 3.2))
for col, i in enumerate(idx):
    for row, img in enumerate((x[i], x[n + i])):
        ax = axes[row, col]
        ax.imshow(img, cmap="gray_r", vmin=0, vmax=1)
        ax.set_xticks([]), ax.set_yticks([])
    axes[0, col].set_title(CLASSES[y[i]], fontsize=9)
axes[0, 0].set_ylabel("исходное", fontsize=10)
axes[1, 0].set_ylabel("аугмент.", fontsize=10)
fig.tight_layout()
fig.savefig(OUT, dpi=200)
print(OUT)
