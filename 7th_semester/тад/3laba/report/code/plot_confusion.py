"""Рисунок для отчета: матрица ошибок модели из текущей рабочей копии проекта.

Перед запуском нужная модель выбирается командой `dvc exp apply <эксперимент>`.
"""
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

PROJECT = Path(__file__).resolve().parents[2] / "fashion-mlops"
OUT = Path(__file__).resolve().parents[1] / "images" / sys.argv[1]
CLASSES = ["T-shirt/top", "Trouser", "Pullover", "Dress", "Coat",
           "Sandal", "Shirt", "Sneaker", "Bag", "Ankle boot"]

rows = json.load(open(PROJECT / "reports/predictions.json"))
idx = {c: i for i, c in enumerate(CLASSES)}
cm = np.zeros((10, 10), int)
for r in rows:
    cm[idx[r["actual"]], idx[r["predicted"]]] += 1

fig, ax = plt.subplots(figsize=(7.5, 6.5))
ax.imshow(cm, cmap="Blues")
for i in range(10):
    for j in range(10):
        ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=8,
                color="white" if cm[i, j] > cm.max() / 2 else "black")
ax.set_xticks(range(10), CLASSES, rotation=45, ha="right")
ax.set_yticks(range(10), CLASSES)
ax.set_xlabel("Предсказанный класс")
ax.set_ylabel("Истинный класс")
fig.tight_layout()
fig.savefig(OUT, dpi=200)
print(OUT, "accuracy =", np.trace(cm) / cm.sum())
