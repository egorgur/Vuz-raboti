"""Diagnose the trained value networks (critics) of the saved PPO checkpoints.

For every learned policy the script replays its own deterministic test episodes
(the protocol's evaluation seeds) and records, for each agent state:
the critic output V(s), the share of saturated tanh units (|h| > 0.99) in the
critic's last hidden layer, and the actual discounted return-to-go under the
reward the policy was trained with. A useful critic varies with the state and
follows the return-to-go; a collapsed one outputs nearly the same number.

Writes output/critic_diagnostics.json; report.py includes it in the report.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from ray.rllib.policy.policy import Policy

from experiment import REGIMES, build_config, policy_controller, write_json
from spread import make_env

ROOT = Path(__file__).resolve().parent
SATURATION = 0.99


def returns_to_go(rewards: list[float], gamma: float) -> list[float]:
    result, running = [], 0.0
    for reward in reversed(rewards):
        running = reward + gamma * running
        result.append(running)
    return result[::-1]


def critic_outputs(policy, observations: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    model = policy.model
    batch = torch.as_tensor(observations, dtype=torch.float32)
    with torch.inference_mode():
        model({"obs": batch})
        values = model.value_function().numpy()
        hidden = model._value_branch_separate(batch).numpy()
    return values, (np.abs(hidden) > SATURATION).mean(axis=1)


def diagnose(name: str, ratio: float, protocol: dict, output: Path) -> dict:
    checkpoint = (output / "checkpoints" / name).resolve()
    policy = Policy.from_checkpoint(str(checkpoint))["shared"]
    controller = policy_controller(policy)
    gamma = protocol["training_budget"]["gamma"]
    observations, targets = [], []
    for seed in protocol["evaluation_seeds"]:
        env = make_env(local_ratio=ratio)
        try:
            current, _ = env.reset(seed=seed)
            trajectory = {agent: ([], []) for agent in current}
            while env.agents:
                actions = controller(current)
                for agent, observation in current.items():
                    trajectory[agent][0].append(observation)
                current, rewards, _, _, _ = env.step(actions)
                for agent, reward in rewards.items():
                    trajectory[agent][1].append(float(reward))
        finally:
            env.close()
        for agent_observations, agent_rewards in trajectory.values():
            observations.extend(agent_observations)
            targets.extend(returns_to_go(agent_rewards, gamma))
    values, saturated = critic_outputs(policy, np.stack(observations))
    targets = np.asarray(targets)
    return {
        "policy": name,
        "training_local_ratio": ratio,
        "n_states": int(len(values)),
        "value_min": float(values.min()),
        "value_max": float(values.max()),
        "value_std": float(values.std(ddof=1)),
        "return_to_go_min": float(targets.min()),
        "return_to_go_max": float(targets.max()),
        "return_to_go_std": float(targets.std(ddof=1)),
        "saturated_share": float(saturated.mean()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    args = parser.parse_args()
    output = args.output.resolve()
    protocol = json.loads((output / "config.json").read_text(encoding="utf-8"))["protocol"]
    torch.set_num_threads(protocol["training_budget"]["torch_threads"])
    rows = [diagnose(name, ratio, protocol, output) for name, ratio in REGIMES]
    write_json(
        output / "critic_diagnostics.json",
        {
            "scope": "Critic V(s) on each policy's own deterministic test episodes; "
            "return-to-go uses the policy's training local_ratio, gamma from the protocol, "
            "no bootstrap after step 50",
            "evaluation_seeds": protocol["evaluation_seeds"],
            "gamma": protocol["training_budget"]["gamma"],
            "saturation_threshold": SATURATION,
            "vf_clip_param": build_config(protocol, 0.0).to_dict()["vf_clip_param"],
            "policies": rows,
        },
    )
    for row in rows:
        print(
            f"{row['policy']}: V {row['value_min']:.3f}..{row['value_max']:.3f}, "
            f"return-to-go {row['return_to_go_min']:.1f}..{row['return_to_go_max']:.1f}, "
            f"saturated {row['saturated_share']:.3f}"
        )


if __name__ == "__main__":
    main()
