import pytest

from critic_check import returns_to_go


def test_returns_to_go_discounts_future_rewards_without_bootstrap():
    assert returns_to_go([-1.0, -2.0, -3.0], 0.5) == pytest.approx([-2.75, -3.5, -3.0])
    assert returns_to_go([], 0.99) == []
