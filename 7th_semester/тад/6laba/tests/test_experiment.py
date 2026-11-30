import copy
import json
from pathlib import Path

import numpy as np
import pytest
import torch
from ray.rllib.policy.policy import Policy

from experiment import (
    build_config,
    paired_results,
    policy_controller,
    seed_everything,
    train_regime,
    weights_hash,
)
from spread import make_env, rollout


@pytest.fixture
def tiny_protocol():
    protocol = json.loads((Path(__file__).resolve().parents[1] / "protocol.json").read_text())
    protocol["training_budget"].update(
        environment_steps_per_regime=200,
        expected_agent_steps_per_regime=600,
        train_batch_size=200,
        minibatch_size=150,
        num_epochs=1,
    )
    return protocol


def test_only_training_reward_ratio_differs_between_configs(tiny_protocol):
    first = build_config(tiny_protocol, 0.0).to_dict()
    second = build_config(tiny_protocol, 0.5).to_dict()
    assert first.pop("env_config") == {"local_ratio": 0.0}
    assert second.pop("env_config") == {"local_ratio": 0.5}
    assert first == second


def test_training_checkpoint_reloads_and_resume_skips_training(tmp_path, tiny_protocol):
    torch.set_num_threads(1)
    metadata = train_regime("tiny", 0.0, tiny_protocol, tmp_path, resume=False)
    assert metadata["env_steps"] == 200
    assert metadata["agent_steps"] == 600
    assert metadata["checkpoint_reload_equal"]
    policy = Policy.from_checkpoint(str((tmp_path / "checkpoints" / "tiny").resolve()))["shared"]
    assert weights_hash(policy) == metadata["final_weights_sha256"]
    first = rollout(policy_controller(policy), seed=2001)
    repeated = rollout(policy_controller(policy), seed=2001)
    assert first == repeated
    assert first["steps"] == 50
    restored = train_regime("tiny", 0.0, tiny_protocol, tmp_path, resume=True)
    assert restored == metadata
    repeated_training = train_regime("tiny_repeat", 0.0, tiny_protocol, tmp_path, resume=False)
    assert repeated_training["initial_weights_sha256"] == metadata["initial_weights_sha256"]
    assert repeated_training["final_weights_sha256"] == metadata["final_weights_sha256"]


def test_paired_differences_match_by_seed_not_input_order():
    rows = [
        {
            "policy": "ppo_global",
            "seed": 2,
            "team_return": -10,
            "coverage_distance": 2,
            "collision_pairs": 4,
        },
        {
            "policy": "ppo_mixed",
            "seed": 1,
            "team_return": -6,
            "coverage_distance": 3,
            "collision_pairs": 0,
        },
        {
            "policy": "ppo_global",
            "seed": 1,
            "team_return": -8,
            "coverage_distance": 2,
            "collision_pairs": 2,
        },
        {
            "policy": "ppo_mixed",
            "seed": 2,
            "team_return": -12,
            "coverage_distance": 1,
            "collision_pairs": 0,
        },
    ]
    paired, aggregate = paired_results(rows)
    assert [entry["seed"] for entry in paired] == [1, 2]
    assert paired[0]["delta_collision_pairs"] == -2
    assert aggregate["team_return"]["mean_difference"] == 0
    assert aggregate["collision_pairs"]["mixed_better_episodes"] == 2
    with pytest.raises(ValueError, match="matching"):
        paired_results(rows[:-1])


def test_fixed_seed_gives_identical_initial_policy_weights(tiny_protocol):
    # No learning or Ray process is needed to check identical parameter initialization.
    torch.set_num_threads(1)
    from ray.rllib.algorithms.ppo.ppo_torch_policy import PPOTorchPolicy

    hashes = []
    for ratio in (0.0, 0.5):
        seed_everything(tiny_protocol["training_seed"])
        env = make_env(ratio)
        try:
            config = copy.deepcopy(build_config(tiny_protocol, ratio).to_dict())
            policy = PPOTorchPolicy(
                env.observation_space("agent_0"), env.action_space("agent_0"), config
            )
            hashes.append(weights_hash(policy))
            action = policy_controller(policy)({"agent_0": np.zeros(18, dtype=np.float32)})
            assert env.action_space("agent_0").contains(action["agent_0"])
        finally:
            env.close()
    assert hashes[0] == hashes[1]
