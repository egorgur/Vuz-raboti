import copy
from pathlib import Path

import pytest

import report


OUTPUT = Path(__file__).resolve().parents[1] / "output"
pytestmark = pytest.mark.skipif(
    not all(
        (OUTPUT / "checkpoints" / policy / "algorithm_state.pkl").is_file()
        for policy in report.LEARNED
    ),
    reason="Проверка целостности отчёта требует сохранённых результатов полного опыта",
)


def test_completed_results_are_consistent():
    data = report.load_results(OUTPUT)
    assert set(data["metrics"]) == set(report.POLICIES)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"smoke": True}, "Smoke"),
        ({"complete": False}, "не завершён"),
    ],
)
def test_report_rejects_nonfinal_runs(monkeypatch, change, message):
    read_json = report.read_json

    def changed(path):
        value = read_json(path)
        if path.name == "summary.json":
            value.update(change)
        return value

    monkeypatch.setattr(report, "read_json", changed)
    with pytest.raises(ValueError, match=message):
        report.load_results(OUTPUT)


@pytest.mark.parametrize("damage", ["reward", "missing_episode", "aggregate"])
def test_report_rejects_inconsistent_evaluation(monkeypatch, damage):
    read_csv = report.read_csv

    def changed(path):
        rows = copy.deepcopy(read_csv(path))
        if path.name == "evaluation.csv":
            if damage == "reward":
                rows[0]["team_return"] = str(float(rows[0]["team_return"]) + 1)
            elif damage == "missing_episode":
                rows.pop()
        elif path.name == "metrics.csv" and damage == "aggregate":
            rows[0]["team_return_mean"] = "0"
        return rows

    monkeypatch.setattr(report, "read_csv", changed)
    with pytest.raises(ValueError, match="Несогласованные данные|Неполная итоговая оценка"):
        report.load_results(OUTPUT)


def test_report_rejects_unequal_training_budgets(monkeypatch):
    read_json = report.read_json

    def changed(path):
        value = read_json(path)
        if path.name == "summary.json":
            value["training"][0]["env_steps"] = 98000
        elif path.name == "training_ppo_global.json":
            value["env_steps"] = 98000
        return value

    monkeypatch.setattr(report, "read_json", changed)
    with pytest.raises(ValueError, match="ppo_global/env_steps"):
        report.load_results(OUTPUT)


def test_report_rejects_inconsistent_critic_diagnostics(monkeypatch):
    read_json = report.read_json

    def changed(path):
        value = read_json(path)
        if path.name == "critic_diagnostics.json":
            value["policies"][0]["n_states"] = 10
        return value

    monkeypatch.setattr(report, "read_json", changed)
    with pytest.raises(ValueError, match="диагностика критика"):
        report.load_results(OUTPUT)
