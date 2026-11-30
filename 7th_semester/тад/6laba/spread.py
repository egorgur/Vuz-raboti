"""Fixed Simple Spread evaluation protocol (three agents, 50 joint steps).

Observations are 18 float32 values: own velocity/position, three relative
landmark positions, two relative agent positions, and two communication vectors.
Actions are Discrete(5): idle, left, right, down, up.

The environment mixes reward as -(1-local_ratio)*coverage_distance plus
local_ratio times its per-agent collision penalty. Metrics below independently
count unordered, distinct-agent collision pairs, never self-collisions. They do
not attempt to repair or reconstruct a package version's reward implementation.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from itertools import combinations
from numbers import Integral, Real
from pathlib import Path
from typing import Any

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import imageio.v2 as imageio
import numpy as np
from mpe2 import simple_spread_v3

Observations = Mapping[str, np.ndarray]
Controller = Callable[[Observations], Mapping[str, int]]


def make_env(local_ratio: float = 0.5, render_mode: str | None = None) -> Any:
    """Create the genuine v3 Parallel environment; never substitute v4."""
    if not isinstance(local_ratio, Real) or not np.isfinite(local_ratio):
        raise ValueError("local_ratio must be a finite proportion")
    if not 0 <= local_ratio <= 1:
        raise ValueError("local_ratio must be between 0 and 1")
    return simple_spread_v3.parallel_env(
        N=3,
        max_cycles=50,
        continuous_actions=False,
        local_ratio=local_ratio,
        render_mode=render_mode,
    )


def world_metrics(env: Any) -> dict[str, float | int]:
    """Measure the current physical world, normally immediately after a step."""
    world = env.unwrapped.world
    coverage = sum(
        min(np.linalg.norm(agent.state.p_pos - landmark.state.p_pos) for agent in world.agents)
        for landmark in world.landmarks
    )
    collisions = sum(
        np.linalg.norm(first.state.p_pos - second.state.p_pos) < first.size + second.size
        for first, second in combinations(world.agents, 2)
    )
    return {"coverage_distance": float(coverage), "collision_pairs": int(collisions)}


def random_controller(seed: int) -> Controller:
    """Return an episode-local uniform policy, independent of global RNG state."""
    rng = np.random.default_rng(seed)

    def actions(observations: Observations) -> dict[str, int]:
        return {agent: int(rng.integers(5)) for agent in sorted(observations)}

    return actions


def rollout(
    actions_fn: Controller,
    seed: int,
    local_ratio: float = 0.5,
    gif_path: str | Path | None = None,
) -> dict[str, int | float]:
    """Evaluate once; GIFs contain initial state followed by every joint step.

    Team return sums the mean of the three actual environment rewards per step.
    Coverage is averaged over post-step worlds; collision pairs sum pair events.
    """
    env = make_env(local_ratio=local_ratio, render_mode="rgb_array" if gif_path else None)
    try:
        observations, _ = env.reset(seed=seed)
        agents = set(observations)
        if len(agents) != 3:
            raise ValueError("Simple Spread evaluation requires exactly three agents")
        frames = [env.render().copy()] if gif_path else []
        steps = 0
        team_return = 0.0
        coverage_sum = 0.0
        collision_pairs = 0
        final_coverage = 0.0
        while env.agents:
            actions = actions_fn(observations)
            if not isinstance(actions, Mapping) or set(actions) != set(env.agents):
                raise ValueError("actions must contain exactly the active agent IDs")
            if any(
                isinstance(value, (bool, np.bool_))
                or not isinstance(value, Integral)
                or not 0 <= value < 5
                for value in actions.values()
            ):
                raise ValueError("each action must be an integer in 0..4")
            observations, rewards, _, _, _ = env.step(dict(actions))
            if not isinstance(rewards, Mapping) or set(rewards) != agents:
                raise ValueError("rewards must contain exactly the three agent IDs")
            if any(
                isinstance(value, (bool, np.bool_))
                or not isinstance(value, Real)
                or not np.isfinite(value)
                for value in rewards.values()
            ):
                raise ValueError("each reward must be a finite real scalar")
            team_return += sum(float(value) for value in rewards.values()) / 3
            metrics = world_metrics(env)
            final_coverage = float(metrics["coverage_distance"])
            coverage_sum += final_coverage
            collision_pairs += int(metrics["collision_pairs"])
            steps += 1
            if gif_path:
                frames.append(env.render().copy())
        if not steps:
            raise ValueError("the environment produced no joint steps")
        if gif_path:
            path = Path(gif_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            imageio.mimsave(path, frames, format="GIF", duration=100, loop=0)
        return {
            "seed": seed,
            "local_ratio": local_ratio,
            "steps": steps,
            "team_return": team_return,
            "coverage_distance": coverage_sum / steps,
            "collision_pairs": collision_pairs,
            "final_coverage_distance": final_coverage,
        }
    finally:
        env.close()


def summarize(rows: Sequence[Mapping[str, Real]]) -> dict[str, int | float]:
    """Return episode means and sample standard deviations (zero for n=1)."""
    if not rows:
        raise ValueError("at least one episode is required")
    summary: dict[str, int | float] = {"n_episodes": len(rows)}
    for metric in ("team_return", "coverage_distance", "collision_pairs"):
        values = np.asarray([row[metric] for row in rows], dtype=np.float64)
        if not np.all(np.isfinite(values)):
            raise ValueError(f"{metric} must contain finite values")
        summary[f"{metric}_mean"] = float(values.mean())
        summary[f"{metric}_std"] = float(values.std(ddof=1)) if len(rows) > 1 else 0.0
    return summary
