"""Regression tests for heuristic uncertainty and display-limit independence."""

from datetime import date, timedelta

import pytest

from tempolocus import detect
from tempolocus.cli import main
from tempolocus.core import (
    DetectionError,
    _percentiles,
    _probable_countries_from_timezones,
    _top_fraction,
)


def weekly_counts(hourly):
    return [
        {"day": day, "hour": hour, "count": count}
        for day in range(7)
        for hour, count in enumerate(hourly)
    ]


def test_flat_daily_cycle_does_not_infer_a_location():
    for profile in ("daytime", "evening", "balanced"):
        result = detect(weekly_counts([10] * 24), top=1000, weekly_profile=profile)
        assert result["confidence"] == 0
        assert result["analysis"]["timezone_offset"] is None
        assert result["probable_countries"] == []
        assert result["signals"]["tied_quiet_windows"] == 24
        assert len({candidate["probability"] for candidate in result["results"]}) == 1


def test_weak_daily_cycle_reduces_confidence():
    strong = [1] * 6 + [20] * 18
    weak = [value + 1000 for value in strong]
    strong_result = detect(weekly_counts(strong))
    weak_result = detect(weekly_counts(weak))
    assert 0 < weak_result["confidence"] < strong_result["confidence"]


def test_alternative_profiles_are_exposed_and_change_weights():
    rows = weekly_counts([1] * 6 + [3] * 10 + [15] * 6 + [3] * 2)
    result = detect(rows, top=1000)
    evening = detect(rows, top=1000, weekly_profile="evening")
    balanced = detect(rows, top=1000, weekly_profile="balanced")
    assert result["signals"]["weekly_profile"] == "daytime"
    assert evening["signals"]["weekly_profile"] == "evening"
    assert balanced["signals"]["weekly_profile"] == "balanced"
    assert result["results"] != evening["results"]
    assert balanced["results"] != result["results"]
    with pytest.raises(DetectionError, match="weekly_profile"):
        detect(rows, weekly_profile="unknown")


def test_timestamp_profile_and_cli_forwarding(tmp_path, capsys):
    timestamps = ["2026-01-05T19:00:00Z", "2026-01-06T20:00:00Z"]
    result = detect(timestamps, weekly_profile="evening")
    assert result["signals"]["weekly_profile"] == "evening"
    path = tmp_path / "events.txt"
    path.write_text("\n".join(timestamps), encoding="utf-8")
    assert main([str(path), "--weekly-profile", "balanced"]) == 0
    import json
    assert json.loads(capsys.readouterr().out)["signals"]["weekly_profile"] == "balanced"


def test_country_score_does_not_reward_more_offsets(monkeypatch):
    from tempolocus import core

    monkeypatch.setattr(core, "COUNTRY_TIMEZONE_OFFSETS", {
        "AA": ("One offset", {0}),
        "BB": ("Two offsets", {0, 1}),
        "CC": ("Weaker second offset", {0, 2}),
    })
    candidates = [
        {"id": "UTC+00:00", "probability": 0.4},
        {"id": "UTC+01:00", "probability": 0.4},
        {"id": "UTC+02:00", "probability": 0.2},
    ]
    countries = {item["id"]: item for item in _probable_countries_from_timezones(candidates)}
    assert countries["AA"]["score"] == countries["BB"]["score"] == 0.4
    assert countries["CC"]["score"] == 0.3
    assert sum(item["probability"] for item in countries.values()) == pytest.approx(1, abs=1e-6)


def test_tied_daily_counts_are_not_order_dependent():
    first = date(2026, 1, 1)
    series = {first + timedelta(days=i): 5 for i in range(10)}
    series[first] = 20
    ranks = _percentiles(series)
    assert ranks[first] == 1
    assert len(set(ranks.values())) == 2
    assert ranks == _percentiles(dict(reversed(list(series.items()))))
    assert _top_fraction(ranks, 0.1, high=True) == {first}
    assert _top_fraction(ranks, 0.1, high=False) == set()


@pytest.mark.parametrize("signal", ["lack", "peak"])
def test_flat_yearly_activity_has_no_holiday_signal(signal):
    first = date(2026, 1, 1)
    rows = [[(first + timedelta(days=i)).isoformat(), 5] for i in range(365)]
    result = detect({"nb": rows}, activity_signal=signal, top=1000)
    assert result["confidence"] == 0
    assert len({item["probability"] for item in result["results"]}) == 1
    assert all(not item["evidence"]["matched_holidays"] for item in result["results"])
