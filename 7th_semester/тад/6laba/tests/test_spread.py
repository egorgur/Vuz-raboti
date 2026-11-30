"""Focused protocol checks; no training or generated artifacts outside tmp_path."""

from types import SimpleNamespace

import imageio.v2 as imageio
import numpy as np
import pytest
import torch

import spread


torch.set_num_threads(1)


def set_positions(world, agents, landmarks):
    for agent, position in zip(world.agents, agents, strict=True):
        agent.state.p_pos = np.asarray(position, dtype=float)
        agent.state.p_vel = np.zeros(2)
    for landmark, position in zip(world.landmarks, landmarks, strict=True):
        landmark.state.p_pos = np.asarray(position, dtype=float)


@pytest.fixture
def env():
    environment = spread.make_env()
    environment.reset(seed=17)
    try:
        yield environment
    finally:
        environment.close()


def test_real_spaces_and_observation_layout(env):
    observations, _ = env.reset(seed=17)
    world = env.unwrapped.world
    assert env.unwrapped.max_cycles == 50
    assert env.unwrapped.local_ratio == 0.5
    for index, name in enumerate(env.agents):
        assert observations[name].shape == (18,)
        assert observations[name].dtype == np.float32
        assert env.action_space(name).n == 5
        agent = world.agents[index]
        expected = np.concatenate(
            [agent.state.p_vel, agent.state.p_pos]
            + [landmark.state.p_pos - agent.state.p_pos for landmark in world.landmarks]
            + [
                other.state.p_pos - agent.state.p_pos
                for other in world.agents
                if other is not agent
            ]
            + [other.state.c for other in world.agents if other is not agent]
        )
        np.testing.assert_allclose(observations[name], expected, rtol=1e-6)


def test_coverage_uses_nearest_agent_for_each_landmark(env):
    set_positions(
        env.unwrapped.world,
        [(0, 0), (3, 0), (0, 4)],
        [(0, 0), (3, 4), (0, 8)],
    )
    assert spread.world_metrics(env) == {"coverage_distance": 7.0, "collision_pairs": 0}


def test_collision_boundary_and_unordered_pairs(env):
    world = env.unwrapped.world
    for agent in world.agents:
        agent.size = 0.5
    landmarks = [(0, 0)] * 3
    set_positions(world, [(0, 0), (1, 0), (2, 0)], landmarks)
    assert spread.world_metrics(env)["collision_pairs"] == 0
    world.agents[1].state.p_pos = np.array([np.nextafter(1.0, 0.0), 0])
    assert spread.world_metrics(env)["collision_pairs"] == 1
    set_positions(world, [(0, 0)] * 3, landmarks)
    assert spread.world_metrics(env)["collision_pairs"] == 3


def test_real_reward_formula_after_joint_step(env):
    env.unwrapped.local_ratio = 0.5
    set_positions(env.unwrapped.world, [(0, 0), (0.1, 0), (3, 0)], [(0, 0), (3, 0), (0, 4)])
    _, rewards, _, _, _ = env.step({agent: 0 for agent in env.agents})
    world = env.unwrapped.world
    coverage = spread.world_metrics(env)["coverage_distance"]
    for agent in world.agents:
        local_collisions = sum(
            np.linalg.norm(other.state.p_pos - agent.state.p_pos) < other.size + agent.size
            for other in world.agents
            if other is not agent
        )
        assert rewards[agent.name] == pytest.approx(-0.5 * coverage - 0.5 * local_collisions)


def test_random_policy_is_local_and_uses_sorted_agent_ids():
    observations = {"agent_2": None, "agent_0": None, "agent_1": None}
    first = spread.random_controller(12)
    second = spread.random_controller(12)
    expected = np.random.default_rng(12)
    for _ in range(8):
        actions = first(observations)
        np.random.seed(999)
        assert actions == second(dict(reversed(list(observations.items()))))
        assert actions == {name: int(expected.integers(5)) for name in sorted(observations)}
        assert all(isinstance(action, int) and 0 <= action < 5 for action in actions.values())


def test_tiny_real_rollout_is_deterministic(monkeypatch):
    original = spread.make_env

    def tiny_env(**kwargs):
        environment = original(**kwargs)
        environment.unwrapped.max_cycles = 4
        return environment

    monkeypatch.setattr(spread, "make_env", tiny_env)
    first = spread.rollout(spread.random_controller(9), seed=9)
    assert first == spread.rollout(spread.random_controller(9), seed=9)
    assert first["steps"] == 4
    assert first["seed"] == 9
    assert first["local_ratio"] == 0.5
    assert set(first) == {
        "seed",
        "local_ratio",
        "steps",
        "team_return",
        "coverage_distance",
        "collision_pairs",
        "final_coverage_distance",
    }


class TwoStepEnv:
    """Known unequal rewards and moving landmarks distinguish each reduction."""

    def __init__(self):
        self.agents = [f"agent_{index}" for index in range(3)]
        self.closed = False
        self.index = 0
        self.unwrapped = self
        self.world = SimpleNamespace(
            agents=[SimpleNamespace(state=SimpleNamespace(p_pos=np.zeros(2)), size=0.1)] * 3,
            landmarks=[SimpleNamespace(state=SimpleNamespace(p_pos=np.array([100.0, 0])))],
        )

    def reset(self, seed):
        return dict.fromkeys(self.agents, np.zeros(18)), {}

    def step(self, actions):
        names = self.agents[:]
        self.index += 1
        values = [-3.0, 0.0, 6.0] if self.index == 1 else [1.0, 4.0, 7.0]
        self.world.landmarks[0].state.p_pos = np.array([2.0 * self.index, 0])
        if self.index == 2:
            self.agents = []
        return (
            dict.fromkeys(self.agents, np.zeros(18)),
            dict(zip(names, values, strict=True)),
            {},
            {},
            {},
        )

    def close(self):
        self.closed = True


def test_rollout_reward_math_post_step_metrics_and_close(monkeypatch):
    environment = TwoStepEnv()
    monkeypatch.setattr(spread, "make_env", lambda **kwargs: environment)
    row = spread.rollout(spread.random_controller(1), seed=42, local_ratio=0.0)
    assert row == {
        "seed": 42,
        "local_ratio": 0.0,
        "steps": 2,
        "team_return": 5.0,
        "coverage_distance": 3.0,
        "collision_pairs": 6,
        "final_coverage_distance": 4.0,
    }
    assert environment.closed


@pytest.mark.parametrize(
    "actions",
    [None, {}, {"agent_0": 0, "agent_1": 0, "wrong": 0}]
    + [
        dict.fromkeys(["agent_0", "agent_1", "agent_2"], value)
        for value in (-1, 5, 1.0, True, np.array([1]))
    ],
)
def test_invalid_actions_close_environment(monkeypatch, actions):
    environment = TwoStepEnv()
    monkeypatch.setattr(spread, "make_env", lambda **kwargs: environment)
    with pytest.raises(ValueError, match="action"):
        spread.rollout(lambda observations: actions, seed=0)
    assert environment.closed


@pytest.mark.parametrize("bad_reward", [np.nan, np.inf, True, "1", np.array([1])])
def test_invalid_reward_values_close_environment(monkeypatch, bad_reward):
    environment = TwoStepEnv()
    original = environment.step

    def bad_step(actions):
        observations, rewards, *rest = original(actions)
        rewards["agent_0"] = bad_reward
        return observations, rewards, *rest

    environment.step = bad_step
    monkeypatch.setattr(spread, "make_env", lambda **kwargs: environment)
    with pytest.raises(ValueError, match="reward"):
        spread.rollout(spread.random_controller(0), seed=0)
    assert environment.closed


def test_missing_reward_agent_is_rejected(monkeypatch):
    environment = TwoStepEnv()
    original = environment.step

    def bad_step(actions):
        observations, rewards, *rest = original(actions)
        del rewards["agent_1"]
        return observations, rewards, *rest

    environment.step = bad_step
    monkeypatch.setattr(spread, "make_env", lambda **kwargs: environment)
    with pytest.raises(ValueError, match="reward"):
        spread.rollout(spread.random_controller(0), seed=0)
    assert environment.closed


def test_controller_failure_closes_environment(monkeypatch):
    environment = TwoStepEnv()
    monkeypatch.setattr(spread, "make_env", lambda **kwargs: environment)

    def failed_controller(observations):
        raise RuntimeError("controller failure")

    with pytest.raises(RuntimeError, match="controller failure"):
        spread.rollout(failed_controller, seed=0)
    assert environment.closed


def test_gif_contains_initial_state_and_all_50_steps(tmp_path, monkeypatch):
    original = spread.make_env
    environments = []

    def recorded_env(**kwargs):
        environment = original(**kwargs)
        environments.append(environment)
        return environment

    monkeypatch.setattr(spread, "make_env", recorded_env)
    path = tmp_path / "random.gif"
    row = spread.rollout(spread.random_controller(23), seed=23, gif_path=path)
    frames = imageio.mimread(path)
    assert row["steps"] == 50
    assert 1 <= len(frames) <= row["steps"] + 1
    assert all(frame.shape == (700, 700, 3) and frame.dtype == np.uint8 for frame in frames)
    with imageio.get_reader(path) as reader:
        # GIF encoding can merge identical adjacent frames, retaining their duration.
        duration_ms = sum(
            reader.get_meta_data(index=index)["duration"] for index in range(len(frames))
        )
        assert duration_ms == (row["steps"] + 1) * 100
    assert environments[0].render_mode == "rgb_array"
    assert list(tmp_path.iterdir()) == [path]


def test_summarize_means_and_sample_standard_deviations():
    rows = [
        {"team_return": 1.0, "coverage_distance": 2.0, "collision_pairs": 0},
        {"team_return": 3.0, "coverage_distance": 6.0, "collision_pairs": 2},
    ]
    summary = spread.summarize(rows)
    assert summary == {
        "n_episodes": 2,
        "team_return_mean": 2.0,
        "team_return_std": pytest.approx(np.sqrt(2)),
        "coverage_distance_mean": 4.0,
        "coverage_distance_std": pytest.approx(np.sqrt(8)),
        "collision_pairs_mean": 1.0,
        "collision_pairs_std": pytest.approx(np.sqrt(2)),
    }
    assert spread.summarize(rows[:1])["team_return_std"] == 0
    with pytest.raises(ValueError, match="at least one"):
        spread.summarize([])
    with pytest.raises(ValueError, match="finite"):
        spread.summarize([{**rows[0], "team_return": np.nan}])


@pytest.mark.parametrize("ratio", [-0.1, 1.1, np.nan, np.inf, "0.5"])
def test_invalid_local_ratio(ratio):
    with pytest.raises(ValueError, match="local_ratio"):
        spread.make_env(local_ratio=ratio)
