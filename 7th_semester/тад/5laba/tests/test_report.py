import json

import pytest

from report import load_results


@pytest.mark.parametrize(
    ("summary", "message"),
    [
        ({"config": {}, "complete": False}, "не завершён"),
        (
            {"config": {"smoke": True}, "complete": True, "smoke_not_for_conclusions": True},
            "Smoke",
        ),
        (
            {
                "config": {"smoke": False, "verify_repeat": False},
                "complete": True,
                "smoke_not_for_conclusions": False,
            },
            "повтор baseline",
        ),
    ],
)
def test_report_rejects_unfinished_or_nonresearch_runs(tmp_path, summary, message):
    (tmp_path / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_results(tmp_path)
