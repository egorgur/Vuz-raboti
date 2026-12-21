"""Side-by-side visual demo of Random, PPO global and PPO mixed on one test seed.

Plays one episode per strategy with the saved checkpoints (no training) and
draws the real world state after every joint step: each agent has its own
colour and trail, targets are crosses, contacts are highlighted. Writes

  demo/seed<seed>_animation.gif  — 51 frames, three panels side by side;
  demo/seed<seed>_paths.png      — full paths of all agents on one picture.

The per-episode numbers are checked against output/evaluation.csv, so the
demo shows exactly the episodes that were evaluated in the report.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.patches import Circle
from ray.rllib.policy.policy import Policy

from experiment import policy_controller
from spread import make_env, random_controller, world_metrics

ROOT = Path(__file__).resolve().parent
STRATEGIES = (
    ("random", "Random"),
    ("ppo_global", "PPO global (без штрафа)"),
    ("ppo_mixed", "PPO mixed (со штрафом)"),
)
COLOURS = ("tab:blue", "tab:orange", "tab:green")


def load_policies(output: Path) -> dict:
    """Load each learned policy once from its saved checkpoint."""
    return {
        name: Policy.from_checkpoint(str((output / "checkpoints" / name).resolve()))["shared"]
        for name, _ in STRATEGIES
        if name != "random"
    }


def play(name: str, seed: int, policies: dict) -> dict:
    """Run one test episode (local_ratio=0.5) and record the world after each step."""
    if name == "random":
        controller = random_controller(seed)
    else:
        controller = policy_controller(policies[name])
    env = make_env(local_ratio=0.5)
    try:
        observations, _ = env.reset(seed=seed)
        world = env.unwrapped.world
        targets = np.array([landmark.state.p_pos.copy() for landmark in world.landmarks])
        positions = [np.array([agent.state.p_pos.copy() for agent in world.agents])]
        distances, contacts, rewards = [None], [None], [0.0]
        while env.agents:
            observations, step_rewards, _, _, _ = env.step(controller(observations))
            metrics = world_metrics(env)
            positions.append(np.array([agent.state.p_pos.copy() for agent in world.agents]))
            distances.append(metrics["coverage_distance"])
            contacts.append(metrics["collision_pairs"])
            rewards.append(rewards[-1] + sum(map(float, step_rewards.values())) / 3)
        radius = world.agents[0].size
    finally:
        env.close()
    return {
        "targets": targets,
        "positions": np.stack(positions),
        "distances": distances,
        "contacts": contacts,
        "rewards": rewards,
        "radius": radius,
        "team_return": rewards[-1],
        "coverage_distance": float(np.mean(distances[1:])),
        "collision_pairs": int(sum(contacts[1:])),
    }


def check_against_evaluation(episodes: dict, seed: int, output: Path) -> None:
    with (output / "evaluation.csv").open(encoding="utf-8", newline="") as stream:
        saved = {row["policy"]: row for row in csv.DictReader(stream) if int(row["seed"]) == seed}
    for name, episode in episodes.items():
        if name not in saved:
            print(f"{name}: seed {seed} не входит в итоговую оценку — сверка пропущена")
            continue
        for metric in ("team_return", "coverage_distance", "collision_pairs"):
            if not math.isclose(episode[metric], float(saved[name][metric]), abs_tol=1e-6):
                raise RuntimeError(f"{name}: {metric} не совпадает с evaluation.csv")
    print(f"seed {seed}: показатели совпадают с output/evaluation.csv")


def setup_axis(axis, title: str, episode: dict, limit: float) -> None:
    axis.set(xlim=(-limit, limit), ylim=(-limit, limit), aspect="equal", title=title)
    axis.set_xticks([])
    axis.set_yticks([])
    axis.add_patch(plt.Rectangle((-1, -1), 2, 2, fill=False, ls=":", color="grey"))
    axis.scatter(*episode["targets"].T, marker="X", s=140, color="black", zorder=3)


def contact_mask(points: np.ndarray, radius: float) -> list[bool]:
    touching = [False] * len(points)
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            if np.linalg.norm(points[i] - points[j]) < 2 * radius:
                touching[i] = touching[j] = True
    return touching


def view_limit(episode: dict) -> float:
    """Half-width of a square view that keeps the episode's agents and targets in frame."""
    extent = max(np.abs(episode["positions"]).max(), np.abs(episode["targets"]).max())
    return max(1.2, float(extent + episode["radius"]) + 0.1)


def animate(episodes: dict, seed: int, path: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15, 5.6))
    artists = []
    for axis, (name, title) in zip(axes, STRATEGIES, strict=True):
        episode = episodes[name]
        setup_axis(axis, title, episode, view_limit(episode))
        trails = [axis.plot([], [], color=c, lw=1.5, alpha=0.6)[0] for c in COLOURS]
        circles = []
        for colour in COLOURS:
            circle = Circle((0, 0), episode["radius"], color=colour, alpha=0.85, zorder=4)
            axis.add_patch(circle)
            circles.append(circle)
        text = axis.text(
            0.02,
            0.02,
            "",
            transform=axis.transAxes,
            fontsize=10,
            va="bottom",
            family="monospace",
            bbox={"facecolor": "white", "alpha": 0.8, "lw": 0},
        )
        artists.append((episode, trails, circles, text))
    fig.suptitle(f"Simple Spread, seed {seed}: крестики — цели, круги — агенты, линии — их путь")
    fig.tight_layout()

    def update(step: int):
        changed = []
        for episode, trails, circles, text in artists:
            points = episode["positions"][step]
            touching = contact_mask(points, episode["radius"])
            for agent, (trail, circle) in enumerate(zip(trails, circles, strict=True)):
                trail.set_data(*episode["positions"][: step + 1, agent].T)
                circle.center = points[agent]
                circle.set_edgecolor("red" if touching[agent] else "none")
                circle.set_linewidth(3 if touching[agent] else 0)
            if step == 0:
                status = "шаг  0 / 50 (старт)"
            else:
                status = (
                    f"шаг {step:2d} / 50\n"
                    f"D_t = {episode['distances'][step]:.2f}\n"
                    f"столкновений: {sum(c for c in episode['contacts'][1 : step + 1])}\n"
                    f"награда R = {episode['rewards'][step]:.1f}"
                )
            text.set_text(status)
            changed += [*trails, *circles, text]
        return changed

    animation = FuncAnimation(fig, update, frames=51, blit=True)
    animation.save(path, writer=PillowWriter(fps=8))
    plt.close(fig)


def paths_picture(episodes: dict, seed: int, path: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15, 5.6))
    for axis, (name, title) in zip(axes, STRATEGIES, strict=True):
        episode = episodes[name]
        setup_axis(axis, title, episode, view_limit(episode))
        for agent, colour in enumerate(COLOURS):
            track = episode["positions"][:, agent]
            axis.plot(*track.T, color=colour, lw=1.8, alpha=0.8)
            axis.scatter(*track[0], color=colour, s=50, marker="o", edgecolor="black", zorder=4)
            axis.add_patch(Circle(track[-1], episode["radius"], color=colour, alpha=0.7, zorder=4))
        axis.text(
            0.02,
            0.02,
            f"D̄ = {episode['coverage_distance']:.3f}\n"
            f"столкновений C = {episode['collision_pairs']}\n"
            f"награда R = {episode['team_return']:.2f}",
            transform=axis.transAxes,
            fontsize=10,
            va="bottom",
            bbox={"facecolor": "white", "alpha": 0.8, "lw": 0},
        )
    fig.suptitle(
        f"Пути агентов за 50 шагов, seed {seed}: точка — старт, круг — конец, крестик — цель "
        "(масштаб панелей разный, пунктир — квадрат стартовых позиций)"
    )
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def evaluation_seeds() -> list[int]:
    protocol = json.loads((ROOT / "protocol.json").read_text(encoding="utf-8"))
    return [int(seed) for seed in protocol["evaluation_seeds"]]


def comma(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",").replace("-", "\u2212")


def write_index(results: dict, destination: Path) -> None:
    """demo/index.md: per-seed numbers and links to all pictures."""
    lines = [
        "# Демонстрационные эпизоды на всех тестовых seed",
        "",
        "Создано `demo.py --all` по сохранённым чекпойнтам; показатели совпадают с "
        "`output/evaluation.csv`. Тестовая награда при `local_ratio = 0,5`.",
        "",
        "| Seed | D̄ Random | D̄ global | D̄ mixed | C Random | C global | C mixed "
        "| R global | R mixed | Файлы |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for seed, episodes in results.items():
        cells = [str(seed)]
        cells += [comma(episodes[n]["coverage_distance"], 3) for n, _ in STRATEGIES]
        cells += [str(episodes[n]["collision_pairs"]) for n, _ in STRATEGIES]
        cells += [comma(episodes[n]["team_return"], 2) for n in ("ppo_global", "ppo_mixed")]
        cells.append(f"[GIF](seed{seed}_animation.gif), [PNG](seed{seed}_paths.png)")
        lines.append("| " + " | ".join(cells) + " |")
    (destination / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--seed", type=int, default=2001, help="Начальная расстановка")
    group.add_argument("--all", action="store_true", help="Все 20 тестовых seed из protocol.json")
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    args = parser.parse_args()
    output = args.output.resolve()
    policies = load_policies(output)
    destination = ROOT / "demo"
    destination.mkdir(exist_ok=True)
    results = {}
    for seed in evaluation_seeds() if args.all else [args.seed]:
        episodes = {name: play(name, seed, policies) for name, _ in STRATEGIES}
        check_against_evaluation(episodes, seed, output)
        animate(episodes, seed, destination / f"seed{seed}_animation.gif")
        paths_picture(episodes, seed, destination / f"seed{seed}_paths.png")
        summary = "; ".join(
            f"{label.split(' (')[0]}: R = {e['team_return']:.2f}, "
            f"D̄ = {e['coverage_distance']:.3f}, C = {e['collision_pairs']}"
            for (name, label), e in ((s, episodes[s[0]]) for s in STRATEGIES)
        )
        print(f"seed {seed} — {summary}", flush=True)
        results[seed] = episodes
    if args.all:
        write_index(results, destination)
        print(f"Созданы GIF и PNG для {len(results)} seed и {destination / 'index.md'}")
    else:
        print(f"Созданы {destination}/seed{args.seed}_animation.gif и seed{args.seed}_paths.png")


if __name__ == "__main__":
    main()
