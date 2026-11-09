import json
import shutil
from xml.etree import ElementTree

import pandas as pd
import pytest

import analyze
from analyze import ACTIVITY, CASE, TIME, analyze_events, ensure_dataset, prepare_events


def make_events(traces):
    rows = []
    start = pd.Timestamp("2024-01-01", tz="UTC")
    for case, trace in traces.items():
        for activity, hours in trace:
            rows.append({CASE: case, ACTIVITY: activity, TIME: start + pd.Timedelta(hours=hours)})
    return prepare_events(pd.DataFrame(rows))[0]


def test_cleaning_keeps_duplicates_and_tied_order():
    raw = pd.DataFrame(
        {
            CASE: ["a", "a", "a", "a", "", "b"],
            ACTIVITY: ["B", "A", "A", "C", "A", "A"],
            TIME: ["2024-01-02", "2024-01-01", "2024-01-01", "2024-01-01", "2024-01-01", "bad"],
        }
    )
    events, quality = prepare_events(raw)
    assert list(events[ACTIVITY]) == ["A", "A", "C", "B"]
    assert quality["removed_invalid_events"] == 2
    assert quality["identical_rows_preserved"] == 1
    assert quality["backward_timestamps_in_source"] == 1
    assert quality["cases_before_cleaning"] == 3
    assert quality["cases_after_cleaning"] == 1


def test_missing_columns_and_empty_data_are_rejected():
    with pytest.raises(ValueError, match="обязательные поля"):
        prepare_events(pd.DataFrame({CASE: ["a"]}))
    with pytest.raises(ValueError, match="не осталось событий"):
        prepare_events(pd.DataFrame(columns=[CASE, ACTIVITY, TIME]))


def test_transitions_do_not_cross_cases_and_have_correct_times():
    events = make_events(
        {
            "a": [("A", 0), ("B", 2), ("Release A", 4)],
            "b": [("A", 0), ("B", 4), ("Release A", 8)],
        }
    )
    tables, summary = analyze_events(events)
    transitions = tables["transitions"].set_index(["source", "target"])
    assert len(transitions) == 2
    assert transitions["count"].sum() == len(events) - 2
    assert transitions.loc[("A", "B"), "median_hours"] == 3
    assert transitions.loc[("A", "B"), "mean_hours"] == 3
    assert transitions.loc[("A", "B"), "case_count"] == 2
    assert summary["duration_median_days"] == pytest.approx(6 / 24)


def test_repeats_self_loops_and_short_returns_are_distinct():
    events = make_events(
        {
            "a": [("A", 0), ("B", 1), ("B", 2), ("A", 3), ("C", 4), ("A", 5)],
            "b": [("A", 0)],
        }
    )
    tables, summary = analyze_events(events)
    cases = tables["cases"].set_index(CASE)
    assert summary["repeated_events"] == 3
    assert summary["cases_with_repeats"] == 1
    assert summary["self_loop_occurrences"] == 1
    assert summary["short_return_occurrences"] == 1
    assert cases.loc["a", "repeated_events"] == 3
    assert cases.loc["b", "duration_days"] == 0
    assert tables["activities"]["repeated_events"].sum() == 3
    assert summary["median_days_to_first_release"] is None
    json.dumps(summary, allow_nan=False)


def test_long_case_cutoff_is_strict_and_deterministic():
    events = make_events(
        {
            str(index): [("A", 0), ("Release A", hours)]
            for index, hours in enumerate([24, 48, 72, 2400])
        }
    )
    tables, summary = analyze_events(events)
    assert summary["duration_p95_days"] == pytest.approx(85.45)
    assert tables["long_cases"][CASE].tolist() == ["3"]
    equal = make_events({str(i): [("A", 0), ("Release A", 24)] for i in range(10)})
    equal_tables, equal_summary = analyze_events(equal)
    assert equal_summary["long_cases"] == 0
    assert equal_tables["long_cases"].empty


def test_discharge_duration_is_separate_from_followup():
    events = make_events(
        {
            "a": [("A", 0), ("Release A", 24), ("Return ER", 240)],
            "b": [("A", 0), ("Release A", 48)],
            "c": [("A", 0)],
        }
    )
    tables, summary = analyze_events(events)
    cases = tables["cases"].set_index(CASE)
    assert cases.loc["a", "duration_days"] == 10
    assert cases.loc["a", "days_to_first_release"] == 1
    assert cases.loc["a", "days_after_first_release"] == 9
    assert not cases.loc["a", "ends_with_release"]
    assert summary["cases_with_release"] == 2
    assert summary["cases_ending_with_release"] == 1
    assert summary["cases_ending_with_return_er"] == 1
    assert pd.isna(cases.loc["c", "first_release"])


def test_only_frequent_routes_ending_in_discharge_are_compared():
    traces = {f"a{i}": [("A", 0), ("Release A", 24 + i)] for i in range(5)}
    traces.update({f"b{i}": [("B", 0), ("Release B", 48 + i)] for i in range(6)})
    traces.update({f"c{i}": [("A", 0), ("Return ER", 1)] for i in range(6)})
    traces["rare"] = [("D", 0), ("Release A", 0.5)]
    traces.update({f"d{i}": [("D", 0), ("Release B", 1)] for i in range(2)})
    tables, summary = analyze_events(make_events(traces))
    routes = tables["release_routes"]
    assert routes["case_count"].tolist() == [5, 6]
    assert routes["median_days"].tolist() == pytest.approx([26 / 24, 50.5 / 24])
    assert summary["singleton_variants"] == 1
    assert summary["frequent_release_routes"] == 2


def test_zero_intervals_preserve_original_order():
    events = make_events({"a": [("A", 0), ("B", 0), ("Release A", 1)]})
    tables, summary = analyze_events(events)
    assert summary["zero_time_transitions"] == 1
    assert tables["variants"].iloc[0]["variant"] == "A → B → Release A"


def test_dataset_checksum_is_checked_without_network(tmp_path, monkeypatch):
    path = tmp_path / "data.xes.gz"
    path.write_bytes(b"fixture")
    monkeypatch.setattr(analyze, "DATA_SHA256", analyze.sha256(path))
    ensure_dataset(path)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Контрольная сумма"):
        ensure_dataset(path)


@pytest.mark.skipif(shutil.which("dot") is None, reason="Нужен системный Graphviz")
def test_graphs_show_true_activity_counts_and_valid_artifacts(tmp_path):
    events = make_events(
        {
            "a": [("A", 0), ("B", 1), ("Release A", 2)],
            "b": [("A", 0), ("B", 1), ("Release A", 3)],
            "c": [("A", 0), ("Release B", 5)],
        }
    )
    tables, _ = analyze_events(events)
    result = analyze.save_figures(events, tables, tmp_path)
    assert result["simplified_graph_transition_coverage_percent"] == 100
    svg = tmp_path / "dfg_frequency_full.svg"
    texts = [node.text for node in ElementTree.parse(svg).iter("{http://www.w3.org/2000/svg}text")]
    assert "3 events" in texts
    assert "Release B" in texts
    for name in ("dfg_frequency_top25.png", "dfg_median_top25.png", "durations.png"):
        assert (tmp_path / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert (tmp_path / "dfg_median_full.svg").stat().st_size > 0
