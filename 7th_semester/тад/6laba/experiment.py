"""PPO parameter-sharing experiment B1; test seeds never select a checkpoint."""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import importlib.metadata
import json
import os
import platform
import random
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("RAY_USAGE_STATS_ENABLED", "0")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from ray.rllib.algorithms.ppo import PPOConfig
from ray.rllib.env.wrappers.pettingzoo_env import ParallelPettingZooEnv
from ray.rllib.policy.policy import Policy, PolicySpec
from ray.tune.logger import NoopLogger
from ray.tune.registry import register_env

from spread import make_env, random_controller, rollout, summarize

ROOT = Path(__file__).resolve().parent
REGIMES = (("ppo_global", 0.0), ("ppo_mixed", 0.5))
METRICS = ("team_return", "coverage_distance", "collision_pairs")


def write_json(path: Path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )


def write_csv(path: Path, rows: list[dict]):
    if not rows:
        raise ValueError("Cannot save an empty table")
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def seed_everything(seed: int):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)


def shared_mapping(agent_id, episode=None, worker=None, **kwargs):
    return "shared"


def weights_hash(policy) -> str:
    digest = hashlib.sha256()
    for key, value in sorted(policy.get_weights().items()):
        array = np.ascontiguousarray(value)
        digest.update(key.encode())
        digest.update(str(array.shape).encode())
        digest.update(str(array.dtype).encode())
        digest.update(array.tobytes())
    return digest.hexdigest()


def policy_controller(policy):
    def actions(observations):
        agents = sorted(observations)
        batch = np.stack([observations[agent] for agent in agents])
        with torch.inference_mode():
            selected, _, _ = policy.compute_actions(batch, explore=False)
        return {agent: int(action) for agent, action in zip(agents, selected, strict=True)}

    return actions


def build_config(protocol: dict, local_ratio: float) -> PPOConfig:
    budget = protocol["training_budget"]
    register_env(
        "lab6_spread",
        lambda config: ParallelPettingZooEnv(make_env(local_ratio=config["local_ratio"])),
    )
    env = make_env(local_ratio=local_ratio)
    try:
        observation_space = env.observation_space("agent_0")
        action_space = env.action_space("agent_0")
    finally:
        env.close()
    return (
        PPOConfig()
        .api_stack(enable_rl_module_and_learner=False, enable_env_runner_and_connector_v2=False)
        .environment("lab6_spread", env_config={"local_ratio": local_ratio})
        .framework("torch")
        .env_runners(
            num_env_runners=budget["num_env_runners"],
            rollout_fragment_length=budget["rollout_fragment_length"],
            batch_mode="complete_episodes",
            observation_filter="NoFilter",
        )
        .training(
            train_batch_size=budget["train_batch_size"],
            minibatch_size=budget["minibatch_size"],
            num_epochs=budget["num_epochs"],
            lr=budget["learning_rate"],
            gamma=budget["gamma"],
            lambda_=budget["lambda"],
            entropy_coeff=budget["entropy_coeff"],
            clip_param=budget["clip_param"],
            model={
                "fcnet_hiddens": budget["hidden_layers"],
                "fcnet_activation": budget["activation"],
                "vf_share_layers": False,
            },
        )
        .multi_agent(
            policies={
                "shared": PolicySpec(observation_space=observation_space, action_space=action_space)
            },
            policy_mapping_fn=shared_mapping,
            policies_to_train=["shared"],
            count_steps_by=budget["count_steps_by"],
        )
        .resources(num_gpus=0, num_cpus_for_main_process=1)
        .debugging(seed=protocol["training_seed"], log_level="ERROR")
        .reporting(metrics_num_episodes_for_smoothing=40)
    )


def train_regime(name: str, ratio: float, protocol: dict, output: Path, resume: bool):
    stage_dir = output / "checkpoints" / name
    marker = stage_dir / "completed.json"
    if resume and marker.exists():
        saved = json.loads(marker.read_text(encoding="utf-8"))
        if not (stage_dir / "algorithm_state.pkl").exists():
            raise FileNotFoundError(f"Missing RLlib checkpoint: {stage_dir}")
        print(f"Restored completed {name}: {saved['env_steps']} environment steps", flush=True)
        return saved
    seed_everything(protocol["training_seed"])
    logdir = output / "ray" / name
    logdir.mkdir(parents=True, exist_ok=True)
    config = build_config(protocol, ratio)
    # No remote runners: RLlib can operate locally without starting a Ray cluster.
    algorithm = config.build(logger_creator=lambda cfg: NoopLogger(cfg, str(logdir)))
    started = time.perf_counter()
    history = []
    try:
        initial_hash = weights_hash(algorithm.get_policy("shared"))
        parameters = sum(
            parameter.numel() for parameter in algorithm.get_policy("shared").model.parameters()
        )
        target = protocol["training_budget"]["environment_steps_per_regime"]
        while True:
            result = algorithm.train()
            env_steps = int(result["num_env_steps_sampled_lifetime"])
            agent_steps = int(result["num_agent_steps_sampled_lifetime"])
            if agent_steps != 3 * env_steps:
                raise RuntimeError(
                    "Unexpected sample counts: Simple Spread must have 3 agent transitions per env step"
                )
            history.append(
                {
                    "iteration": int(result["training_iteration"]),
                    "env_steps": env_steps,
                    "agent_steps": agent_steps,
                    "train_team_return": float(result["env_runners"]["episode_reward_mean"]) / 3.0,
                    "episode_len_mean": float(result["env_runners"]["episode_len_mean"]),
                    "seconds": time.perf_counter() - started,
                }
            )
            write_csv(output / f"training_{name}.csv", history)
            if len(history) == 1 or len(history) % 10 == 0 or env_steps >= target:
                print(
                    f"{name} iter={len(history)} env={env_steps} agent={agent_steps} reward={history[-1]['train_team_return']:.3f}",
                    flush=True,
                )
            if env_steps >= target:
                break
        if env_steps != target:
            raise RuntimeError(f"Actual budget {env_steps} differs from target {target}")
        stage_dir.mkdir(parents=True, exist_ok=True)
        saved = algorithm.save(str(stage_dir.resolve()))
        restored = Policy.from_checkpoint(saved.checkpoint.path)["shared"]
        final_hash = weights_hash(algorithm.get_policy("shared"))
        restored_hash = weights_hash(restored)
        if final_hash != restored_hash:
            raise RuntimeError("Saved policy weights differ after restoring checkpoint")
        metadata = {
            "regime": name,
            "training_local_ratio": ratio,
            "training_seed": protocol["training_seed"],
            "env_steps": env_steps,
            "agent_steps": agent_steps,
            "iterations": len(history),
            "seconds": time.perf_counter() - started,
            "parameters": parameters,
            "initial_weights_sha256": initial_hash,
            "final_weights_sha256": final_hash,
            "restored_weights_sha256": restored_hash,
            "checkpoint": str(stage_dir.relative_to(output)),
            "checkpoint_reload_equal": True,
        }
        write_json(marker, metadata)
        write_json(output / f"training_{name}.json", metadata)
        return metadata
    finally:
        algorithm.stop()


def environment_metadata():
    packages = ("mpe2", "pettingzoo", "ray", "torch", "gymnasium", "numpy", "pyarrow", "pygame-ce")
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
        "packages": {package: importlib.metadata.version(package) for package in packages},
        "platform": platform.platform(),
        "cpu": cpu,
        "torch_threads": torch.get_num_threads(),
        "device": "cpu",
        "remote_env_runners": 0,
        "rllib_api_stack": "old API, explicitly disabled RLModule/Learner and ConnectorV2",
        "deterministic_algorithms": torch.are_deterministic_algorithms_enabled(),
        "observation_shape": [18],
        "action_space": "Discrete(5)",
        "observation": "own velocity(2), own position(2), relative landmark positions(6), relative other-agent positions(4), other-agent communication(4)",
        "actions": {"0": "no-op", "1": "left", "2": "right", "3": "down", "4": "up"},
        "reward_formula": "r_i=-(1-local_ratio)*sum_landmarks min_agents distance - local_ratio*collisions_i; collisions_i excludes self and counts every other overlapping agent",
    }


def paired_results(rows: list[dict]) -> tuple[list[dict], dict]:
    groups = {
        name: {row["seed"]: row for row in rows if row["policy"] == name} for name, _ in REGIMES
    }
    if not groups["ppo_global"] or groups["ppo_global"].keys() != groups["ppo_mixed"].keys():
        raise ValueError("Paired comparisons require matching nonempty seed sets")
    paired = [
        {
            "seed": seed,
            **{
                f"delta_{metric}": groups["ppo_mixed"][seed][metric]
                - groups["ppo_global"][seed][metric]
                for metric in METRICS
            },
        }
        for seed in sorted(groups["ppo_global"])
    ]
    aggregate = {}
    for metric in METRICS:
        values = np.array([row[f"delta_{metric}"] for row in paired])
        aggregate[metric] = {
            "mean_difference": float(values.mean()),
            "sample_std": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
            "mixed_better_episodes": int(
                np.sum(values > 0 if metric == "team_return" else values < 0)
            ),
            "n_episodes": len(values),
        }
    return paired, aggregate


def plot_results(rows, output: Path):
    names = ("random", "ppo_global", "ppo_mixed")
    labels = ("Random", "PPO train ratio=0", "PPO train ratio=0.5")
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.5))
    for axis, metric, title in zip(
        axes,
        METRICS,
        (
            "Награда при test ratio=0.5 ↑",
            "Средняя сумма расстояний ↓",
            "Парные столкновения / эпизод ↓",
        ),
        strict=True,
    ):
        values = [[row[metric] for row in rows if row["policy"] == name] for name in names]
        axis.bar(
            np.arange(3),
            [np.mean(group) for group in values],
            yerr=[np.std(group, ddof=1) for group in values],
            capsize=4,
            alpha=0.75,
        )
        for index, group in enumerate(values):
            axis.scatter(np.full(len(group), index), group, color="black", s=10, alpha=0.45)
        axis.set(xticks=np.arange(3), xticklabels=labels, title=title)
        axis.tick_params(axis="x", labelrotation=15)
        axis.grid(axis="y", alpha=0.3)
    fig.suptitle("20 общих тестовых seed; столбцы — среднее, усы — SD по эпизодам")
    fig.tight_layout()
    fig.savefig(output / "comparison.png", dpi=160)
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for axis, (name, ratio) in zip(axes, REGIMES, strict=True):
        with (output / f"training_{name}.csv").open(encoding="utf-8") as stream:
            history = list(csv.DictReader(stream))
        axis.plot(
            [int(row["env_steps"]) for row in history],
            [float(row["train_team_return"]) for row in history],
        )
        axis.set(
            xlabel="Совместные шаги среды",
            ylabel="Обучающая командная награда",
            title=f"PPO: local_ratio={ratio}",
        )
        axis.grid(alpha=0.3)
    fig.suptitle("Разные функции награды: уровни кривых между режимами несопоставимы")
    fig.tight_layout()
    fig.savefig(output / "training.png", dpi=160)
    plt.close(fig)


def run(output: Path, smoke: bool, resume: bool):
    protocol = json.loads((ROOT / "protocol.json").read_text(encoding="utf-8"))
    if smoke:
        protocol = copy.deepcopy(protocol)
        protocol["training_seed"] = 7
        protocol["training_budget"].update(
            environment_steps_per_regime=200,
            expected_agent_steps_per_regime=600,
            train_batch_size=200,
            minibatch_size=150,
            num_epochs=1,
        )
        protocol["evaluation_seeds"] = protocol["evaluation_seeds"][:2]
        protocol["random_baseline_seeds"] = protocol["random_baseline_seeds"][:2]
    if set(protocol["evaluation_seeds"]) & {protocol["training_seed"]}:
        raise ValueError("Training and evaluation seeds must be separate")
    output.mkdir(parents=True, exist_ok=True)
    identity = {
        "protocol": protocol,
        "smoke": smoke,
        "source_sha256": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in ("experiment.py", "spread.py", "protocol.json", "pyproject.toml", "uv.lock")
        },
    }
    identity_path = output / "config.json"
    if identity_path.exists():
        if not resume:
            raise ValueError(f"Run already exists in {output}; use --resume or a new --output")
        if json.loads(identity_path.read_text(encoding="utf-8")) != identity:
            raise ValueError("Resume requires identical source, dependencies and protocol")
    write_json(identity_path, identity)
    torch.set_num_threads(protocol["training_budget"]["torch_threads"])
    seed_everything(protocol["training_seed"])
    write_json(output / "environment.json", environment_metadata())
    baseline_rows = [
        rollout(random_controller(seed), seed) for seed in protocol["random_baseline_seeds"]
    ]
    write_csv(output / "random_baseline.csv", baseline_rows)
    write_json(output / "random_baseline_summary.json", summarize(baseline_rows))
    training = [train_regime(name, ratio, protocol, output, resume) for name, ratio in REGIMES]
    if training[0]["initial_weights_sha256"] != training[1]["initial_weights_sha256"]:
        raise RuntimeError("The two PPO modes did not start from identical model weights")
    if training[0]["env_steps"] != training[1]["env_steps"]:
        raise RuntimeError("Training budgets do not match")

    # All training and fixed-budget checkpoint selection finish before any test episode.
    rows, reproducibility, visual_analysis = [], [], []
    gifs = output / "replays"
    gifs.mkdir(exist_ok=True)
    for name in ("random", "ppo_global", "ppo_mixed"):
        policy = None
        if name != "random":
            policy = Policy.from_checkpoint(str((output / "checkpoints" / name).resolve()))[
                "shared"
            ]
        for index, seed in enumerate(protocol["evaluation_seeds"]):
            controller = random_controller(seed) if policy is None else policy_controller(policy)
            gif_path = gifs / f"{name}_seed{seed}.gif" if index == 0 else None
            result = rollout(
                controller, seed, local_ratio=protocol["evaluation_local_ratio"], gif_path=gif_path
            )
            rows.append({"policy": name, **result})
        repeated = []
        for seed in protocol["evaluation_seeds"]:
            controller = random_controller(seed) if policy is None else policy_controller(policy)
            repeated.append(
                {
                    "policy": name,
                    **rollout(controller, seed, local_ratio=protocol["evaluation_local_ratio"]),
                }
            )
        originals = [row for row in rows if row["policy"] == name]
        reproducibility.append(
            {
                "policy": name,
                "n_episodes": len(repeated),
                "all_metrics_equal": originals == repeated,
            }
        )
        if originals != repeated:
            raise RuntimeError(f"Repeated deterministic evaluation differs for {name}")
        first = originals[0]
        visual_analysis.append(
            {
                "policy": name,
                "seed": first["seed"],
                "gif": str((gifs / f"{name}_seed{first['seed']}.gif").relative_to(output)),
                "coverage_distance": first["coverage_distance"],
                "final_coverage_distance": first["final_coverage_distance"],
                "collision_pairs": first["collision_pairs"],
            }
        )
        print(f"EVAL {name}: {summarize(originals)}", flush=True)
    write_csv(output / "evaluation.csv", rows)
    aggregates = [
        {"policy": name, **summarize([row for row in rows if row["policy"] == name])}
        for name in ("random", "ppo_global", "ppo_mixed")
    ]
    write_json(output / "metrics.json", aggregates)
    write_csv(output / "metrics.csv", aggregates)
    paired, paired_summary = paired_results(rows)
    write_csv(output / "paired_differences.csv", paired)
    write_json(output / "paired_summary.json", paired_summary)
    write_json(
        output / "reproducibility.json",
        {
            "scope": "Repeated evaluation of same fixed checkpoints and same episode seeds, NOT independent training repeats",
            "policies": reproducibility,
        },
    )
    write_json(output / "visual_analysis.json", visual_analysis)
    plot_results(rows, output)
    write_json(
        output / "summary.json",
        {
            "complete": True,
            "smoke": smoke,
            "protocol": protocol,
            "environment": environment_metadata(),
            "training": training,
            "baseline_episodes": len(baseline_rows),
            "evaluation_episodes_per_policy": len(protocol["evaluation_seeds"]),
            "evaluation_local_ratio": protocol["evaluation_local_ratio"],
            "metrics": aggregates,
            "paired_differences": paired_summary,
            "identical_initial_weights": True,
            "visual_analysis": visual_analysis,
        },
    )
    print(f"Complete: {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    output = (args.output or ROOT / ("output-smoke" if args.smoke else "output")).resolve()
    try:
        run(output, args.smoke, args.resume)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        parser.exit(1, f"Experiment failed: {error}\n")


if __name__ == "__main__":
    main()
