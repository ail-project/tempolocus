"""Core inference logic for tempolocus.

The first implementation is deliberately dependency-free and heuristic-based.
It does not try to identify a precise home address or city. It ranks timezone
offsets from weekly hourly patterns and broad regions from yearly calendar
activity.
"""

from __future__ import annotations

import calendar
import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from statistics import mean, median
from typing import Any, Iterable

from .country_references import fixed_date_references


class DetectionError(ValueError):
    """Raised when an input file cannot be interpreted."""


@dataclass(frozen=True)
class Holiday:
    day: date
    name: str


# Representative modern offsets, including fractional offsets from IANA tzdb.
OFFSET_LABELS: dict[float, tuple[str, list[str]]] = {
    -12: ("UTC-12 Baker / Howland Islands", ["Etc/GMT+12"]),
    -11: ("UTC-11 American Samoa / Niue", ["Pacific/Pago_Pago", "Pacific/Niue"]),
    -10: ("UTC-10 Hawaii / Tahiti", ["Pacific/Honolulu", "Pacific/Tahiti"]),
    -9.5: ("UTC-09:30 Marquesas Islands", ["Pacific/Marquesas"]),
    -9: ("UTC-09 Alaska", ["America/Anchorage"]),
    -8: ("UTC-08 Pacific North America", ["America/Los_Angeles", "America/Vancouver"]),
    -7: ("UTC-07 Mountain North America", ["America/Denver", "America/Phoenix"]),
    -6: ("UTC-06 Central North America", ["America/Chicago", "America/Mexico_City"]),
    -5: (
        "UTC-05 Eastern North America / Andean",
        ["America/New_York", "America/Toronto", "America/Bogota", "America/Jamaica"],
    ),
    -4: (
        "UTC-04 Atlantic / Western South America",
        ["America/Halifax", "America/Santiago", "America/Caracas"],
    ),
    -3.5: ("UTC-03:30 Newfoundland Standard Time", ["America/St_Johns"]),
    -3: (
        "UTC-03 Argentina / Eastern Brazil",
        ["America/Argentina/Buenos_Aires", "America/Sao_Paulo"],
    ),
    -2.5: ("UTC-02:30 Newfoundland Daylight Time", ["America/St_Johns"]),
    -2: ("UTC-02 Mid-Atlantic", ["Atlantic/South_Georgia"]),
    -1: ("UTC-01 Azores / Cape Verde", ["Atlantic/Azores", "Atlantic/Cape_Verde"]),
    0: (
        "UTC+00 Western Europe / West Africa",
        ["Europe/London", "Europe/Dublin", "Africa/Accra"],
    ),
    1: (
        "UTC+01 Central Europe / West Africa",
        ["Europe/Paris", "Europe/Berlin", "Africa/Lagos", "Europe/Malta"],
    ),
    2: (
        "UTC+02 Eastern Europe / Southern Africa",
        ["Europe/Athens", "Europe/Helsinki", "Africa/Johannesburg", "Africa/Windhoek", "Asia/Nicosia"],
    ),
    3: (
        "UTC+03 East Africa / Arabia / Moscow",
        ["Europe/Moscow", "Asia/Riyadh", "Africa/Nairobi", "Europe/Istanbul"],
    ),
    3.5: ("UTC+03:30 Iran", ["Asia/Tehran"]),
    4: ("UTC+04 Gulf / Caucasus", ["Asia/Dubai", "Asia/Baku", "Indian/Mauritius"]),
    4.5: ("UTC+04:30 Afghanistan", ["Asia/Kabul"]),
    5: (
        "UTC+05 Pakistan / Central Asia",
        ["Asia/Karachi", "Asia/Tashkent", "Asia/Almaty"],
    ),
    5.5: ("UTC+05:30 India / Sri Lanka", ["Asia/Kolkata", "Asia/Colombo"]),
    5.75: ("UTC+05:45 Nepal", ["Asia/Kathmandu"]),
    6: ("UTC+06 Bangladesh / Bhutan", ["Asia/Dhaka", "Asia/Thimphu"]),
    6.5: ("UTC+06:30 Myanmar", ["Asia/Yangon"]),
    7: (
        "UTC+07 Mainland Southeast Asia",
        ["Asia/Bangkok", "Asia/Jakarta", "Asia/Ho_Chi_Minh"],
    ),
    8: (
        "UTC+08 China / Singapore / Western Australia",
        ["Asia/Shanghai", "Asia/Singapore", "Australia/Perth", "Asia/Taipei"],
    ),
    8.75: ("UTC+08:45 Eucla", ["Australia/Eucla"]),
    9: ("UTC+09 Japan / Korea", ["Asia/Tokyo", "Asia/Seoul"]),
    9.5: ("UTC+09:30 Central Australia", ["Australia/Adelaide", "Australia/Darwin"]),
    10: (
        "UTC+10 Eastern Australia / Western Pacific",
        ["Australia/Sydney", "Pacific/Guam", "Pacific/Port_Moresby"],
    ),
    10.5: (
        "UTC+10:30 Lord Howe / Adelaide Daylight Time",
        ["Australia/Lord_Howe", "Australia/Adelaide"],
    ),
    11: ("UTC+11 Western Pacific", ["Pacific/Noumea", "Asia/Magadan", "Pacific/Bougainville"]),
    12: ("UTC+12 New Zealand / Fiji", ["Pacific/Auckland", "Pacific/Fiji"]),
    12.75: ("UTC+12:45 Chatham Islands Standard Time", ["Pacific/Chatham"]),
    13: ("UTC+13 Samoa / Tonga", ["Pacific/Apia", "Pacific/Tongatapu"]),
    13.75: ("UTC+13:45 Chatham Islands Daylight Time", ["Pacific/Chatham"]),
    14: ("UTC+14 Line Islands", ["Pacific/Kiritimati"]),
}


COUNTRY_TIMEZONE_OFFSETS: dict[str, tuple[str, set[float]]] = {
    "US": ("United States", {-10, -9, -8, -7, -6, -5}),
    "CA": ("Canada", {-8, -7, -6, -5, -4, -3.5, -2.5}),
    "MX": ("Mexico", {-8, -7, -6}),
    "AR": ("Argentina", {-3}),
    "BR": ("Brazil", {-5, -4, -3, -2}),
    "CL": ("Chile", {-6, -4, -3}),
    "CO": ("Colombia", {-5}),
    "EC": ("Ecuador", {-6, -5}),
    "PE": ("Peru", {-5}),
    "UY": ("Uruguay", {-3}),

    "IE": ("Ireland", {0}),
    "DE": ("Germany", {1}),
    "IT": ("Italy", {1}),
    "BE": ("Belgium", {1}),
    "NL": ("Netherlands", {1}),
    "CH": ("Switzerland", {1}),
    "AT": ("Austria", {1}),
    "PL": ("Poland", {1}),
    "CZ": ("Czechia", {1}),
    "SK": ("Slovakia", {1}),
    "HU": ("Hungary", {1}),
    "RO": ("Romania", {2}),
    "GR": ("Greece", {2}),
    "BG": ("Bulgaria", {2}),
    "RS": ("Serbia", {1}),
    "UA": ("Ukraine", {2}),
    "DK": ("Denmark", {1}),
    "NO": ("Norway", {1}),
    "SE": ("Sweden", {1}),
    "FI": ("Finland", {2}),
    "IS": ("Iceland", {0}),
    "LU": ("Luxembourg", {1}),
    "EE": ("Estonia", {2}),
    "LV": ("Latvia", {2}),
    "LT": ("Lithuania", {2}),
    "HR": ("Croatia", {1}),
    "SI": ("Slovenia", {1}),
    "BA": ("Bosnia and Herzegovina", {1}),
    "CR": ("Costa Rica", {-6}),
    "GT": ("Guatemala", {-6}),
    "PA": ("Panama", {-5}),
    "CU": ("Cuba", {-5}),
    "DO": ("Dominican Republic", {-4}),
    "JM": ("Jamaica", {-5}),
    "CY": ("Cyprus", {2}),
    "MT": ("Malta", {1}),
    "TR": ("Türkiye", {3}),
    "PT": ("Portugal", {-1, 0}),
    "ES": ("Spain", {0, 1}),
    "FR": ("France", {-10, -9.5, -4, -3, 1, 3, 4, 11, 12}),
    "GB": ("United Kingdom", {-8, -4, -3, -2, 0, 6}),
    "RU": ("Russia", {2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}),
    "KZ": ("Kazakhstan", {5}),
    "MN": ("Mongolia", {7, 8}),
    "ID": ("Indonesia", {7, 8, 9}),
    "JP": ("Japan", {9}),
    "KR": ("South Korea", {9}),
    "KP": ("North Korea", {9}),
    "CN": ("China", {8}),
    "VN": ("Vietnam", {7}),
    "TH": ("Thailand", {7}),
    "SG": ("Singapore", {8}),
    "MY": ("Malaysia", {8}),
    "PH": ("Philippines", {8}),
    "AF": ("Afghanistan", {4.5}),
    "BD": ("Bangladesh", {6}),
    "BT": ("Bhutan", {6}),
    "IN": ("India", {5.5}),
    "LK": ("Sri Lanka", {5.5}),
    "MM": ("Myanmar", {6.5}),
    "NP": ("Nepal", {5.75}),
    "PK": ("Pakistan", {5}),
    "TL": ("Timor-Leste", {9}),
    "TW": ("Taiwan", {8}),
    "AU": ("Australia", {8, 8.75, 9.5, 10, 10.5}),
    "FM": ("Micronesia", {10, 11}),
    "KI": ("Kiribati", {12, 13, 14}),
    "NZ": ("New Zealand", {-10, 12, 12.75, 13, 13.75}),
    "PG": ("Papua New Guinea", {10, 11}),
    "AE": ("United Arab Emirates", {4}),
    "SA": ("Saudi Arabia", {3}),
    "EG": ("Egypt", {2, 3}),
    "IL": ("Israel", {2, 3}),
    "IR": ("Iran", {3.5}),
    "QA": ("Qatar", {3}),
    "KW": ("Kuwait", {3}),
    "BH": ("Bahrain", {3}),
    "OM": ("Oman", {4}),
    "JO": ("Jordan", {3}),
    "LB": ("Lebanon", {2, 3}),
    "MA": ("Morocco", {0, 1}),
    "TN": ("Tunisia", {1}),
    "DZ": ("Algeria", {1}),
    "NG": ("Nigeria", {1}),
    "GH": ("Ghana", {0}),
    "CI": ("Côte d'Ivoire", {0}),
    "SN": ("Senegal", {0}),
    "KE": ("Kenya", {3}),
    "ET": ("Ethiopia", {3}),
    "NA": ("Namibia", {2}),
    "TZ": ("Tanzania", {3}),
    "ZA": ("South Africa", {2}),
}


LOCAL_ACTIVITY_PROFILE = {
    0: 0.04,
    1: 0.02,
    2: 0.01,
    3: 0.01,
    4: 0.03,
    5: 0.08,
    6: 0.22,
    7: 0.50,
    8: 0.78,
    9: 0.95,
    10: 1.00,
    11: 0.98,
    12: 0.82,
    13: 0.88,
    14: 0.98,
    15: 1.00,
    16: 0.93,
    17: 0.78,
    18: 0.58,
    19: 0.42,
    20: 0.30,
    21: 0.21,
    22: 0.13,
    23: 0.07,
}


# Illustrative behavioural assumptions, not empirically fitted distributions.
# The evening profile is deliberately separate from the work-oriented default.
EVENING_ACTIVITY_PROFILE = dict(enumerate((
    0.16, 0.08, 0.04, 0.02, 0.02, 0.03, 0.06, 0.12,
    0.25, 0.38, 0.45, 0.48, 0.55, 0.56, 0.60, 0.65,
    0.72, 0.80, 0.90, 0.98, 1.00, 0.92, 0.70, 0.40,
)))
WEEKLY_ACTIVITY_PROFILES = {
    "daytime": ((LOCAL_ACTIVITY_PROFILE, 2.5),),
    "evening": ((EVENING_ACTIVITY_PROFILE, 4.5),),
    "balanced": ((LOCAL_ACTIVITY_PROFILE, 2.5), (EVENING_ACTIVITY_PROFILE, 4.5)),
}


def load_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_input(path: str | Path) -> Any:
    """Load JSON inputs or a plain text timestamp list.

    JSON remains the primary import format. If the file is not valid JSON, each
    non-empty, non-comment line is interpreted as one UTC timestamp.
    """
    text = Path(path).read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        timestamps = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        if not timestamps:
            raise
        return timestamps


def detect(
    data: Any,
    kind: str = "auto",
    top: int = 5,
    holiday_profile: str = "standard",
    activity_signal: str = "lack",
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    weekly_profile: str = "daytime",
) -> dict[str, Any]:
    if top < 1:
        raise DetectionError("top must be >= 1")

    period = _parse_period(start_date, end_date)
    detected = _detect_kind(data) if kind == "auto" else kind
    if detected == "weekly":
        if period != (None, None):
            raise DetectionError(
                "date filtering is not available for weekly input because it has no dates"
            )
        return infer_weekly(data, top=top, weekly_profile=weekly_profile)
    if detected == "timestamps":
        return infer_timestamps(
            data, top=top, start_date=period[0], end_date=period[1],
            weekly_profile=weekly_profile,
        )
    if detected == "yearly":
        return infer_yearly(
            data,
            top=top,
            holiday_profile=holiday_profile,
            activity_signal=activity_signal,
            start_date=period[0],
            end_date=period[1],
        )
    raise DetectionError(f"unsupported input kind: {detected}")


def _detect_kind(data: Any) -> str:
    if isinstance(data, list) and data:
        if all(
            isinstance(item, dict) and {"day", "hour", "count"} <= set(item)
            for item in data
        ):
            return "weekly"
        if all(isinstance(item, (str, int, float)) for item in data):
            return "timestamps"
    if isinstance(data, dict) and isinstance(data.get("nb"), list):
        return "yearly"
    raise DetectionError("could not auto-detect input kind")


def infer_weekly(
    data: Any, top: int = 5, weekly_profile: str = "daytime"
) -> dict[str, Any]:
    if weekly_profile not in WEEKLY_ACTIVITY_PROFILES:
        raise DetectionError("weekly_profile must be daytime, evening, or balanced")
    rows = _parse_weekly_rows(data)
    hourly = [0.0] * 24
    daily = [0.0] * 7
    for day, hour, count in rows:
        hourly[hour] += count
        daily[day] += count

    total = sum(hourly)
    if total <= 0:
        raise DetectionError("weekly input has no activity")

    quiet_start, quiet_sum = _lowest_window(hourly, window=6)
    # Average the sleep score over tied windows instead of selecting midnight
    # (or the earliest hour) simply because it occurs first in the input.
    quiet_starts = [
        start for start in range(24)
        if math.isclose(
            sum(hourly[(start + step) % 24] for step in range(6)),
            quiet_sum, rel_tol=1e-12, abs_tol=0.0,
        )
    ]
    quiet_centers = [(start + 2.5) % 24 for start in quiet_starts]
    quiet_center = (quiet_start + 2.5) % 24
    quiet_ratio = quiet_sum / (total * 6 / 24)
    contrast = max(0.0, min(1.0, 1.0 - quiet_ratio))
    if math.isclose(quiet_ratio, 1.0, rel_tol=1e-12):
        contrast = 0.0
    profiles = WEEKLY_ACTIVITY_PROFILES[weekly_profile]

    candidates = []
    for offset, (label, zones) in OFFSET_LABELS.items():
        whole_hours = math.floor(offset)
        fraction = offset - whole_hours
        profile_scores = []
        for activity_profile, sleep_center in profiles:
            profile = (
                sum(
                    count * (
                        (1 - fraction) * activity_profile[(hour + whole_hours) % 24]
                        + fraction * activity_profile[(hour + whole_hours + 1) % 24]
                    )
                    for hour, count in enumerate(hourly)
                )
                / total
            )
            sleep_score = mean(
                math.exp(-((_circular_distance(
                    (center + offset) % 24, sleep_center, 24
                ) / 3.8) ** 2))
                for center in quiet_centers
            )
            profile_scores.append(0.63 * profile + 0.37 * sleep_score)

        local_quiet_center = (quiet_center + offset) % 24
        # A flat daily cycle provides no evidence about the UTC offset.
        # Shrink all scores towards zero as the quiet-window contrast vanishes.
        raw_score = mean(profile_scores) * contrast
        candidates.append(
            {
                "kind": "timezone",
                "id": _format_offset(offset),
                "label": label,
                "timezone_candidates": zones,
                "score": raw_score,
                "evidence": {
                    "utc_quiet_window": _format_hour_window(quiet_start, 6),
                    "local_quiet_window": _format_hour_window(
                        (quiet_start + offset) % 24, 6
                    ),
                    "quiet_activity_ratio": round(quiet_ratio, 3),
                    "local_quiet_center": round(local_quiet_center, 2),
                    "tied_quiet_windows": len(quiet_starts),
                },
            }
        )

    _attach_probabilities(candidates, temperature=10.0)
    candidates.sort(key=lambda item: item["probability"], reverse=True)

    weekday_total = sum(daily[:5])
    weekend_total = sum(daily[5:])
    weekend_share = weekend_total / (weekday_total + weekend_total)
    if contrast:
        inferred_offset = _parse_offset(candidates[0]["id"])
        activity_analysis = analyze_weekly_activity(_shift_weekly_rows(rows, inferred_offset))
        activity_analysis["basis"] = (
            f"weekly business-hours versus weekend/off-hours activity after shifting "
            f"UTC buckets by inferred offset {candidates[0]['id']}"
        )
        activity_analysis["timezone_offset"] = candidates[0]["id"]
    else:
        activity_analysis = analyze_weekly_activity(rows)
        activity_analysis["basis"] = (
            "weekly activity in UTC; no informative daily cycle for offset inference"
        )
        activity_analysis["timezone_offset"] = None
    top_timezone_candidates = candidates[:top]
    probable_countries = _probable_countries_from_timezones(candidates) if contrast else []
    return {
        "input_type": "weekly_timeseries",
        "confidence": round(_distribution_confidence(candidates) * contrast, 6),
        "analysis": activity_analysis,
        "assumptions": [
            "Hourly buckets are interpreted as UTC; timezone candidates are offsets that make the activity look locally human.",
            f"Weekly activity profile: {weekly_profile}. Profiles are illustrative behavioural assumptions, not fitted population models.",
            "Probability and confidence fields are relative heuristic weights, not calibrated geographical probabilities.",
            "Country weights average compatibility across all available reference offsets; they are not independent location evidence.",
            "The local activity classification is conditional on the inferred offset (or uses UTC if the daily cycle is flat).",
            "For fractional offsets, activity is distributed proportionally across the overlapping local hour buckets.",
            "Weekly data cannot distinguish all IANA zones sharing the same offset, and daylight saving time is not inferable without dates.",
        ],
        "signals": {
            "total_activity": int(total) if total.is_integer() else total,
            "utc_quiet_window": _format_hour_window(quiet_start, 6),
            "quiet_activity_ratio": round(quiet_ratio, 3),
            "weekend_share": round(weekend_share, 3),
            "weekly_profile": weekly_profile,
            "daily_cycle_contrast": round(contrast, 6),
            "tied_quiet_windows": len(quiet_starts),
            "score_semantics": "relative_heuristic_weights",
        },
        "probable_countries": probable_countries,
        "results": top_timezone_candidates,
    }


def infer_timestamps(
    data: Any,
    top: int = 5,
    start_date: date | None = None,
    end_date: date | None = None,
    weekly_profile: str = "daytime",
) -> dict[str, Any]:
    """Infer timezone candidates from a list of UTC timestamps.

    Timestamps are normalized into weekly UTC day/hour buckets and then passed
    through the same weekly activity inference used by the structured JSON
    format.
    """
    timestamps = _parse_timestamps(data)
    timestamps_seen = len(timestamps)
    timestamps = [
        stamp
        for stamp in timestamps
        if (start_date is None or stamp.date() >= start_date)
        and (end_date is None or stamp.date() <= end_date)
    ]
    if not timestamps:
        suffix = " in the selected period" if start_date or end_date else ""
        raise DetectionError(f"timestamp input has no activity{suffix}")
    rows = _timestamps_to_weekly_rows(timestamps)
    result = infer_weekly(
        [{"day": day, "hour": hour, "count": count} for day, hour, count in rows],
        top=top,
        weekly_profile=weekly_profile,
    )
    result["input_type"] = "timestamp_list"
    result["assumptions"] = [
        "Timestamp lists are interpreted as UTC instants and aggregated into weekly hourly buckets.",
        "Plain text imports accept one timestamp per line; JSON imports accept a list of timestamp strings or Unix epoch seconds such as PE TimeDateStamp values.",
        *result["assumptions"],
    ]
    result["signals"]["timestamps_seen"] = int(sum(count for _, _, count in rows))
    result["signals"]["timestamps_before_filter"] = timestamps_seen
    _add_period_signal(result, start_date, end_date)
    return result


def infer_yearly(
    data: Any,
    top: int = 5,
    holiday_profile: str = "standard",
    activity_signal: str = "lack",
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[str, Any]:
    if holiday_profile not in {"standard", "public-worker"}:
        raise DetectionError("holiday_profile must be standard or public-worker")
    if activity_signal not in {"lack", "peak"}:
        raise DetectionError("activity_signal must be lack or peak")

    observed = _parse_yearly_rows(data)
    days_before_filter = len(observed)
    observed = {
        day: count
        for day, count in observed.items()
        if (start_date is None or day >= start_date)
        and (end_date is None or day <= end_date)
    }
    if not observed:
        suffix = " in the selected period" if start_date or end_date else ""
        raise DetectionError(f"yearly input has no activity{suffix}")

    first_day = min(observed)
    last_day = max(observed)
    full_series = _fill_dates(observed, first_day, last_day)
    percentiles = _percentiles(full_series)
    counts = list(full_series.values())
    baseline = median(counts)
    has_variation = max(counts) > min(counts)
    top_dates = _top_fraction(
        percentiles, fraction=0.10, high=(activity_signal == "peak")
    )

    candidates = []
    for region_id, label, holidays in _candidate_holidays(
        first_day.year, include_public_worker=(holiday_profile == "public-worker")
    ).values():
        relevant = [
            holiday for holiday in holidays if first_day <= holiday.day <= last_day
        ]
        if not relevant:
            continue

        holiday_percentiles = [percentiles[holiday.day] for holiday in relevant]
        signal = "holiday_drop" if activity_signal == "lack" else "holiday_spike"
        signal_score = mean(
            1.0 - value if activity_signal == "lack" else value
            for value in holiday_percentiles
        )

        holiday_days = {holiday.day for holiday in relevant}
        hits = sorted(day for day in top_dates if day in holiday_days)
        expected = max(0.001, len(holiday_days) / len(full_series))
        observed_hit_rate = len(hits) / max(1, len(top_dates))
        enrichment = max(0.0, min(1.0, observed_hit_rate / (expected * 4.0)))

        raw_score = (0.78 * signal_score) + (0.22 * enrichment)
        if len(holiday_days) < 3:
            raw_score *= 0.72
        if not has_variation:
            raw_score = 0.0

        candidates.append(
            {
                "kind": "region",
                "id": region_id,
                "label": label,
                "score": raw_score,
                "signal": signal,
                "evidence": {
                    "matched_holidays": [
                        {
                            "date": day.isoformat(),
                            "count": full_series[day],
                            "name": _holiday_name(day, relevant),
                        }
                        for day in hits[:6]
                    ],
                    "holiday_dates_seen": len(holiday_days),
                    "median_daily_activity": baseline,
                },
            }
        )

    if not candidates:
        raise DetectionError(
            "no yearly candidates could be evaluated for the observed date range"
        )

    _attach_probabilities(candidates, temperature=7.0)
    candidates.sort(key=lambda item: item["probability"], reverse=True)
    activity_analysis = analyze_yearly_activity(full_series)
    result = {
        "input_type": "yearly_daily_activity",
        "confidence": _distribution_confidence(candidates) if has_variation else 0.0,
        "analysis": activity_analysis,
        "assumptions": [
            "Daily buckets are compared with representative public-holiday and religious-observance calendars.",
            "Candidates labeled fixed-date references (partial) contain selected civic anniversaries only; movable holidays and observed-day substitutions are omitted.",
            (
                "The public-worker holiday profile adds public-sector closure days where they are distinct from general public holidays."
                if holiday_profile == "public-worker"
                else "Public holidays and separately labeled religious references are used; public-sector closure extensions require the public-worker profile."
            ),
            (
                "Yearly holiday matching treats low-count days as the signal; pass activity_signal='peak' if high-count days are meaningful."
                if activity_signal == "lack"
                else "Yearly holiday matching treats high-count days as the signal; use activity_signal='lack' for closure or inactivity patterns."
            ),
            "This first implementation ranks broad regions; it is not a legal or forensic geolocation result.",
            "Tied daily counts receive equal percentile ranks. Probability and confidence are uncalibrated heuristic weights.",
            "Shared holidays and long-term activity trends may confound region rankings; a holiday match is not independent geographic evidence.",
            "Iranian lunar holidays are tabular estimates and may differ from official moon-sighting dates. Zoroastrian references describe observance traditions, not nationwide closures or unique locations.",
        ],
        "signals": {
            "date_range": {"start": first_day.isoformat(), "end": last_day.isoformat()},
            "days_seen": len(observed),
            "days_before_filter": days_before_filter,
            "days_evaluated": len(full_series),
            "median_daily_activity": baseline,
            "max_daily_activity": max(counts),
            "holiday_profile": holiday_profile,
            "activity_signal": activity_signal,
        },
        "results": candidates[:top],
    }
    _add_period_signal(result, start_date, end_date)
    return result


def analyze_activity(
    data: Any,
    kind: str = "auto",
    start_date: str | date | None = None,
    end_date: str | date | None = None,
) -> dict[str, Any]:
    """Classify temporal activity as work-time, vacation-time, or mixed-time."""
    start, end = _parse_period(start_date, end_date)
    detected = _detect_kind(data) if kind == "auto" else kind
    if detected == "weekly":
        if (start, end) != (None, None):
            raise DetectionError(
                "date filtering is not available for weekly input because it has no dates"
            )
        return analyze_weekly_activity(_parse_weekly_rows(data))
    if detected == "timestamps":
        timestamps = [
            stamp
            for stamp in _parse_timestamps(data)
            if (start is None or stamp.date() >= start)
            and (end is None or stamp.date() <= end)
        ]
        if not timestamps:
            suffix = " in the selected period" if start or end else ""
            raise DetectionError(f"timestamp input has no activity{suffix}")
        return analyze_weekly_activity(
            _timestamps_to_weekly_rows(timestamps)
        )
    if detected == "yearly":
        observed = _parse_yearly_rows(data)
        observed = {
            day: count
            for day, count in observed.items()
            if (start is None or day >= start) and (end is None or day <= end)
        }
        if not observed:
            suffix = " in the selected period" if start or end else ""
            raise DetectionError(f"yearly input has no activity{suffix}")
        return analyze_yearly_activity(
            _fill_dates(observed, min(observed), max(observed))
        )
    raise DetectionError(f"unsupported input kind: {detected}")


def _parse_period(
    start_date: str | date | None, end_date: str | date | None
) -> tuple[date | None, date | None]:
    """Validate optional inclusive ISO-8601 date boundaries."""

    def parse(value: str | date | None, name: str) -> date | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if not isinstance(value, str):
            raise DetectionError(f"{name} must be an ISO date (YYYY-MM-DD)")
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise DetectionError(f"{name} must be an ISO date (YYYY-MM-DD)") from exc

    start = parse(start_date, "start_date")
    end = parse(end_date, "end_date")
    if start is not None and end is not None and start > end:
        raise DetectionError("start_date must be on or before end_date")
    return start, end


def _add_period_signal(
    result: dict[str, Any], start_date: date | None, end_date: date | None
) -> None:
    if start_date is not None or end_date is not None:
        result["signals"]["period_filter"] = {
            "start": start_date.isoformat() if start_date else None,
            "end": end_date.isoformat() if end_date else None,
        }


def analyze_weekly_activity(rows: list[tuple[int, int, float]]) -> dict[str, Any]:
    totals = {"work": 0.0, "vacation": 0.0, "other": 0.0}
    total = 0.0
    for day, hour, count in rows:
        total += count
        if day <= 4 and 8 <= hour <= 17:
            totals["work"] += count
        elif day >= 5 or hour < 8 or hour >= 18:
            totals["vacation"] += count
        else:
            totals["other"] += count
    if total <= 0:
        raise DetectionError("weekly input has no activity")

    work_share = totals["work"] / total
    vacation_share = totals["vacation"] / total
    other_share = totals["other"] / total
    expected_work_share = sum(1 for day in range(5) for hour in range(8, 18)) / (7 * 24)
    expected_vacation_share = sum(
        1
        for day in range(7)
        for hour in range(24)
        if day >= 5 or hour < 8 or hour >= 18
    ) / (7 * 24)
    work_lift = work_share - expected_work_share
    vacation_lift = vacation_share - expected_vacation_share
    if work_lift >= 0.12 and work_lift >= vacation_lift:
        activity_type = "work-time"
        confidence = work_lift
    elif vacation_lift >= 0.12 and vacation_lift > work_lift:
        activity_type = "vacation-time"
        confidence = vacation_lift
    else:
        activity_type = "mixed-time"
        confidence = max(abs(work_lift), abs(vacation_lift))
    return {
        "activity_type": activity_type,
        "confidence": round(confidence, 6),
        "basis": "weekly business-hours versus weekend/off-hours activity",
        "shares": {
            "work_time": round(work_share, 6),
            "vacation_time": round(vacation_share, 6),
            "other_time": round(other_share, 6),
            "expected_work_time": round(expected_work_share, 6),
            "expected_vacation_time": round(expected_vacation_share, 6),
        },
    }


def analyze_yearly_activity(series: dict[date, float]) -> dict[str, Any]:
    total = sum(series.values())
    if total <= 0:
        raise DetectionError("yearly input has no activity")
    weekday_total = sum(count for day, count in series.items() if day.weekday() < 5)
    weekend_total = total - weekday_total
    weekday_days = sum(1 for day in series if day.weekday() < 5)
    weekend_days = len(series) - weekday_days
    weekday_share = weekday_total / total
    weekend_share = weekend_total / total
    expected_weekday_share = weekday_days / len(series)
    expected_weekend_share = weekend_days / len(series)
    weekday_lift = weekday_share - expected_weekday_share
    weekend_lift = weekend_share - expected_weekend_share

    if weekday_lift >= 0.12:
        activity_type = "work-time"
        confidence = weekday_lift
    elif weekend_lift >= 0.12:
        activity_type = "vacation-time"
        confidence = weekend_lift
    else:
        activity_type = "mixed-time"
        confidence = max(abs(weekday_lift), abs(weekend_lift))
    return {
        "activity_type": activity_type,
        "confidence": round(confidence, 6),
        "basis": "yearly weekday versus weekend activity balance",
        "shares": {
            "weekday_activity": round(weekday_share, 6),
            "weekend_activity": round(weekend_share, 6),
            "expected_weekday_days": round(expected_weekday_share, 6),
            "expected_weekend_days": round(expected_weekend_share, 6),
        },
    }


def _parse_timestamps(data: Any) -> list[datetime]:
    if not isinstance(data, list):
        raise DetectionError("timestamp input must be a list")
    timestamps = []
    for index, item in enumerate(data):
        try:
            timestamps.append(_parse_timestamp(item))
        except (TypeError, ValueError, OSError, OverflowError) as exc:
            raise DetectionError(
                f"timestamp row {index} contains an invalid UTC timestamp"
            ) from exc
    return timestamps


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, bool):
        raise TypeError("booleans are not timestamps")
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if not isinstance(value, str):
        raise TypeError("timestamp must be a string or Unix epoch number")

    text = value.strip()
    if not text:
        raise ValueError("empty timestamp")
    if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
        return datetime.fromtimestamp(int(text), tz=timezone.utc)

    normalized = text
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    if normalized.upper().endswith(" UTC"):
        normalized = normalized[:-4] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        parsed = datetime.strptime(text, "%a, %d %b %Y %H:%M:%S %Z")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _timestamps_to_weekly_rows(
    timestamps: list[datetime],
) -> list[tuple[int, int, float]]:
    if not timestamps:
        raise DetectionError("timestamp input has no activity")
    buckets: dict[tuple[int, int], float] = {}
    for stamp in timestamps:
        key = (stamp.weekday(), stamp.hour)
        buckets[key] = buckets.get(key, 0.0) + 1.0
    return [(day, hour, count) for (day, hour), count in sorted(buckets.items())]


def _parse_weekly_rows(data: Any) -> list[tuple[int, int, float]]:
    if not isinstance(data, list):
        raise DetectionError("weekly input must be a JSON list")
    rows = []
    for index, item in enumerate(data):
        if not isinstance(item, dict):
            raise DetectionError(f"weekly row {index} is not an object")
        try:
            day = int(item["day"])
            hour = int(item["hour"])
            count = float(item["count"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DetectionError(
                f"weekly row {index} must contain numeric day, hour, and count"
            ) from exc
        if not 0 <= day <= 6:
            raise DetectionError(f"weekly row {index} has invalid day: {day}")
        if not 0 <= hour <= 23:
            raise DetectionError(f"weekly row {index} has invalid hour: {hour}")
        if count < 0:
            raise DetectionError(f"weekly row {index} has negative count")
        rows.append((day, hour, count))
    return rows


def _parse_yearly_rows(data: Any) -> dict[date, float]:
    if not isinstance(data, dict) or not isinstance(data.get("nb"), list):
        raise DetectionError("yearly input must be an object containing an nb list")
    observed = {}
    for index, row in enumerate(data["nb"]):
        if not isinstance(row, list) or len(row) != 2:
            raise DetectionError(f"yearly row {index} must be [date, count]")
        try:
            day = date.fromisoformat(row[0])
            count = float(row[1])
        except (TypeError, ValueError) as exc:
            raise DetectionError(
                f"yearly row {index} contains an invalid date or count"
            ) from exc
        if count < 0:
            raise DetectionError(f"yearly row {index} has negative count")
        observed[day] = observed.get(day, 0.0) + count
    return observed


def _lowest_window(values: list[float], window: int) -> tuple[int, float]:
    best_start = 0
    best_sum = math.inf
    for start in range(len(values)):
        total = sum(values[(start + offset) % len(values)] for offset in range(window))
        if total < best_sum:
            best_start = start
            best_sum = total
    return best_start, best_sum


def _shift_weekly_rows(
    rows: list[tuple[int, int, float]], offset: float
) -> list[tuple[int, int, float]]:
    shifted = []
    whole_hours = math.floor(offset)
    fraction = offset - whole_hours
    for day, hour, count in rows:
        local_hour = day * 24 + hour + whole_hours
        shifted_day, shifted_hour = divmod(local_hour % (7 * 24), 24)
        shifted.append((shifted_day, shifted_hour, count * (1 - fraction)))
        if fraction:
            next_day, next_hour = divmod((local_hour + 1) % (7 * 24), 24)
            shifted.append((next_day, next_hour, count * fraction))
    return shifted


def _parse_offset(offset_id: str) -> float:
    if not offset_id.startswith(("UTC+", "UTC-")):
        raise DetectionError(f"invalid timezone offset id: {offset_id}")
    sign = -1 if offset_id[3] == "-" else 1
    hours, minutes = offset_id[4:].split(":")
    return sign * (int(hours) + int(minutes) / 60)


def _probable_countries_from_timezones(
    timezone_candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Rank offset compatibility, without rewarding a larger number of offsets.

    Use the complete offset distribution, not the user-selected display limit.
    Averaging assumes equal weight for each available reference offset within
    a country; it is a compatibility heuristic, not a population model.
    """
    if not timezone_candidates:
        return []

    probabilities_by_offset = {
        _parse_offset(candidate["id"]): candidate["probability"]
        for candidate in timezone_candidates
    }
    country_candidates = []
    for country_id, (label, country_offsets) in COUNTRY_TIMEZONE_OFFSETS.items():
        matched_offsets = sorted(set(probabilities_by_offset) & country_offsets)
        if not matched_offsets:
            continue

        probability_mass = sum(
            probabilities_by_offset[offset] for offset in matched_offsets
        )
        score = probability_mass / len(matched_offsets)
        country_candidates.append(
            {
                "kind": "country",
                "id": country_id,
                "label": label,
                "score": score,
                "matched_timezone_offsets": [
                    _format_offset(offset) for offset in matched_offsets
                ],
                "matched_timezone_count": len(matched_offsets),
                "country_timezone_count": len(country_offsets),
                "evidence": {
                    "timezone_probability_mass": round(probability_mass, 6),
                    "reference_offset_coverage": round(
                        len(matched_offsets) / len(country_offsets), 6
                    ),
                    "multiple_timezone_match": len(matched_offsets) > 1,
                },
            }
        )

    total_score = sum(item["score"] for item in country_candidates)
    if not total_score:
        return []
    for item in country_candidates:
        item["probability"] = round(item["score"] / total_score, 6)
        item["score"] = round(item["score"], 6)
    country_candidates.sort(key=lambda item: (-item["probability"], item["id"]))
    return country_candidates[:5]


def _format_offset(offset: float) -> str:
    sign = "+" if offset >= 0 else "-"
    hours, minutes = divmod(round(abs(offset) * 60), 60)
    return f"UTC{sign}{hours:02d}:{minutes:02d}"


def _format_hour_window(start: int | float, width: int) -> str:
    start_hour, minute = divmod(round(start * 60) % (24 * 60), 60)
    end_hour = (start_hour + width) % 24
    return f"{start_hour:02d}:{minute:02d}-{end_hour:02d}:{minute:02d}"


def _circular_distance(a: float, b: float, modulo: int) -> float:
    diff = abs(a - b) % modulo
    return min(diff, modulo - diff)


def _attach_probabilities(items: list[dict[str, Any]], temperature: float) -> None:
    if not items:
        return
    max_score = max(item["score"] for item in items)
    weights = [math.exp((item["score"] - max_score) * temperature) for item in items]
    total = sum(weights)
    for item, weight in zip(items, weights):
        item["probability"] = round(weight / total, 6)
        item["score"] = round(item["score"], 6)


def _distribution_confidence(items: list[dict[str, Any]]) -> float:
    probabilities = sorted((item["probability"] for item in items), reverse=True)
    if not probabilities:
        return 0.0
    if len(probabilities) == 1:
        return probabilities[0]
    confidence = max(0.0, probabilities[0] - probabilities[1]) + probabilities[0]
    return round(min(1.0, confidence), 6)


def _fill_dates(
    observed: dict[date, float], start: date, end: date
) -> dict[date, float]:
    series = {}
    current = start
    while current <= end:
        series[current] = observed.get(current, 0.0)
        current += timedelta(days=1)
    return series


def _percentiles(series: dict[date, float]) -> dict[date, float]:
    """Assign midranks so equal counts cannot become artificial holiday signals."""
    ordered = sorted(series.items(), key=lambda item: item[1])
    if len(ordered) == 1:
        return {ordered[0][0]: 0.5}
    result = {}
    start = 0
    while start < len(ordered):
        end = start + 1
        while end < len(ordered) and ordered[end][1] == ordered[start][1]:
            end += 1
        percentile = (start + end - 1) / (2 * (len(ordered) - 1))
        for day, _count in ordered[start:end]:
            result[day] = percentile
        start = end
    return result


def _top_fraction(
    percentiles: dict[date, float], fraction: float, high: bool
) -> set[date]:
    # Use percentile thresholds, rather than arbitrarily breaking count ties
    # by date to fill a fixed quota of peaks or troughs.
    return {
        day for day, value in percentiles.items()
        if (value >= 1.0 - fraction if high else value <= fraction)
    }


def _holiday_name(day: date, holidays: Iterable[Holiday]) -> str:
    names = [holiday.name for holiday in holidays if holiday.day == day]
    return ", ".join(names)


def _candidate_holidays(
    year: int, include_public_worker: bool = False
) -> dict[str, tuple[str, str, list[Holiday]]]:
    easter = _easter_sunday(year)
    orthodox_easter = _orthodox_easter_sunday(year)
    candidates = {
        "US": ("US", "United States", _us_holidays(year)),
        "CA": ("CA", "Canada", _canada_holidays(year, easter)),
        "GB": ("GB", "United Kingdom", _uk_holidays(year, easter)),
        "IE": ("IE", "Ireland", _ireland_holidays(year, easter)),
        "FR": ("FR", "France", _france_holidays(year, easter)),
        "DE": ("DE", "Germany", _germany_holidays(year, easter)),
        "IT": ("IT", "Italy", _italy_holidays(year, easter)),
        "ES": ("ES", "Spain", _spain_holidays(year, easter)),
        "PT": ("PT", "Portugal", _portugal_holidays(year, easter)),
        "BE": ("BE", "Belgium", _belgium_holidays(year, easter)),
        "NL": ("NL", "Netherlands", _netherlands_holidays(year, easter)),
        "CH": ("CH", "Switzerland", _switzerland_holidays(year, easter)),
        "AT": ("AT", "Austria", _austria_holidays(year, easter)),
        "PL": ("PL", "Poland", _poland_holidays(year, easter)),
        "CZ": ("CZ", "Czechia", _czechia_holidays(year, easter)),
        "SK": ("SK", "Slovakia", _slovakia_holidays(year, easter)),
        "HU": ("HU", "Hungary", _hungary_holidays(year, easter)),
        "RO": ("RO", "Romania", _romania_holidays(year, orthodox_easter)),
        "GR": ("GR", "Greece", _greece_holidays(year, orthodox_easter)),
        "CY": ("CY", "Cyprus", _cyprus_holidays(year, orthodox_easter)),
        "MT": ("MT", "Malta", _malta_holidays(year, easter)),
        "BG": ("BG", "Bulgaria", _bulgaria_holidays(year, orthodox_easter)),
        "RS": ("RS", "Serbia", _serbia_holidays(year, orthodox_easter)),
        "UA": ("UA", "Ukraine", _ukraine_holidays(year, orthodox_easter)),
        "RU": ("RU", "Russia", _russia_holidays(year, orthodox_easter)),
        "DK": ("DK", "Denmark", _denmark_holidays(year, easter)),
        "NO": ("NO", "Norway", _norway_holidays(year, easter)),
        "SE": ("SE", "Sweden", _sweden_holidays(year, easter)),
        "FI": ("FI", "Finland", _finland_holidays(year, easter)),
        "IS": ("IS", "Iceland", _iceland_holidays(year, easter)),
        "LU": ("LU", "Luxembourg", _luxembourg_holidays(year, easter)),
        "EE": ("EE", "Estonia", _estonia_holidays(year, easter)),
        "LV": ("LV", "Latvia", _latvia_holidays(year, easter)),
        "LT": ("LT", "Lithuania", _lithuania_holidays(year, easter)),
        "HR": ("HR", "Croatia", _croatia_holidays(year, easter)),
        "SI": ("SI", "Slovenia", _slovenia_holidays(year, easter)),
        "BA": ("BA", "Bosnia and Herzegovina", _bosnia_holidays(year, easter)),
        "JP": ("JP", "Japan", _japan_holidays(year)),
        "KR": ("KR", "South Korea", _south_korea_holidays(year)),
        "CN": ("CN", "China", _china_holidays(year)),
        "KP": ("KP", "North Korea", _north_korea_holidays(year)),
        "VN": ("VN", "Vietnam", _vietnam_holidays(year)),
        "TH": ("TH", "Thailand", _thailand_holidays(year)),
        "SG": ("SG", "Singapore", _singapore_holidays(year)),
        "MY": ("MY", "Malaysia", _malaysia_holidays(year)),
        "PH": ("PH", "Philippines", _philippines_holidays(year)),
        "IN": ("IN", "India", _india_holidays(year)),
        "BR": ("BR", "Brazil", _brazil_holidays(year, easter)),
        "CL": ("CL", "Chile", _chile_holidays(year, easter)),
        "CO": ("CO", "Colombia", _colombia_holidays(year, easter)),
        "PE": ("PE", "Peru", _peru_holidays(year, easter)),
        "UY": ("UY", "Uruguay", _uruguay_holidays(year, easter)),
        "MX": ("MX", "Mexico", _mexico_holidays(year)),
        "AR": ("AR", "Argentina", _argentina_holidays(year, easter)),
        "CR": ("CR", "Costa Rica", _costa_rica_holidays(year, easter)),
        "GT": ("GT", "Guatemala", _guatemala_holidays(year, easter)),
        "PA": ("PA", "Panama", _panama_holidays(year, easter)),
        "CU": ("CU", "Cuba", _cuba_holidays(year, easter)),
        "DO": ("DO", "Dominican Republic", _dominican_republic_holidays(year, easter)),
        "JM": ("JM", "Jamaica", _jamaica_holidays(year, easter)),
        "AU": ("AU", "Australia", _australia_holidays(year, easter)),
        "NZ": ("NZ", "New Zealand", _new_zealand_holidays(year, easter)),
        "AE": ("AE", "United Arab Emirates", _uae_holidays(year)),
        "SA": ("SA", "Saudi Arabia", _saudi_arabia_holidays(year)),
        "EG": ("EG", "Egypt", _egypt_holidays(year)),
        "IL": ("IL", "Israel", _israel_holidays(year)),
        "IR": ("IR", "Iran", _merge_holidays(_iran_solar_holidays(year), _iran_shia_holidays(year))),
        "IR-SOLAR": ("IR-SOLAR", "Iran / Solar Hijri public holidays", _iran_solar_holidays(year)),
        "IR-SHIA": ("IR-SHIA", "Iran / Shia Islamic observances (estimated)", _iran_shia_holidays(year)),
        "QA": ("QA", "Qatar", _qatar_holidays(year)),
        "KW": ("KW", "Kuwait", _kuwait_holidays(year)),
        "BH": ("BH", "Bahrain", _bahrain_holidays(year)),
        "OM": ("OM", "Oman", _oman_holidays(year)),
        "JO": ("JO", "Jordan", _jordan_holidays(year)),
        "TR": ("TR", "Türkiye", _turkiye_holidays(year)),
        "LB": ("LB", "Lebanon", _lebanon_holidays(year, easter)),
        "MA": ("MA", "Morocco", _morocco_holidays(year)),
        "TN": ("TN", "Tunisia", _tunisia_holidays(year)),
        "DZ": ("DZ", "Algeria", _algeria_holidays(year)),
        "NG": ("NG", "Nigeria", _nigeria_holidays(year, easter)),
        "GH": ("GH", "Ghana", _ghana_holidays(year, easter)),
        "CI": ("CI", "Côte d'Ivoire", _cote_divoire_holidays(year, easter)),
        "SN": ("SN", "Senegal", _senegal_holidays(year, easter)),
        "KE": ("KE", "Kenya", _kenya_holidays(year, easter)),
        "ET": ("ET", "Ethiopia", _ethiopia_holidays(year)),
        "NA": ("NA", "Namibia", _namibia_holidays(year, easter)),
        "ZA": ("ZA", "South Africa", _south_africa_holidays(year, easter)),
    }
    for code, label, references in fixed_date_references(year):
        candidates.setdefault(code, (
            code,
            f"{label} / fixed-date references (partial)",
            [Holiday(day, name) for day, name in references],
        ))
    for variant in ("Bastani", "Fasli", "Qadimi", "Shahanshahi"):
        region_id = f"IR-ZOROASTRIAN-{variant.upper()}"
        candidates[region_id] = (
            region_id,
            f"Iran / Zoroastrian {variant} observance reference",
            _zoroastrian_holidays(year, variant),
        )
    if include_public_worker:
        candidates.update(_public_worker_holiday_candidates(year, candidates))
    return candidates


def _public_worker_holiday_candidates(
    year: int, standard: dict[str, tuple[str, str, list[Holiday]]]
) -> dict[str, tuple[str, str, list[Holiday]]]:
    return {
        "US-PUBLIC-WORKER": (
            "US-PUBLIC-WORKER",
            "United States public-sector worker",
            _merge_holidays(
                standard["US"][2],
                [
                    _fixed(year, 2, 12, "Lincoln's Birthday / state worker holiday"),
                    _nth_weekday(year, 11, 1, 1, "Election Day / state worker holiday"),
                    _relative(
                        _nth_weekday(year, 11, 3, 4, "Thanksgiving").day,
                        1,
                        "Day after Thanksgiving / state worker holiday",
                    ),
                    _fixed(year, 12, 24, "Christmas Eve / public-sector closure"),
                    _fixed(year, 12, 31, "New Year's Eve / public-sector closure"),
                ],
            ),
        ),
        "ES-PUBLIC-WORKER": (
            "ES-PUBLIC-WORKER",
            "Spain public-sector worker",
            _merge_holidays(
                standard["ES"][2],
                [
                    _fixed(year, 5, 22, "Santa Rita / civil-servant reference day"),
                    _fixed(year, 12, 24, "Christmas Eve / public-sector closure"),
                    _fixed(year, 12, 31, "New Year's Eve / public-sector closure"),
                ],
            ),
        ),
        "FR-PUBLIC-WORKER": (
            "FR-PUBLIC-WORKER",
            "France public-sector worker",
            _merge_holidays(
                standard["FR"][2],
                [
                    _fixed(year, 5, 9, "Europe Day / institutional reference day"),
                    _fixed(year, 12, 24, "Christmas Eve / administrative closure"),
                    _fixed(year, 12, 31, "New Year's Eve / administrative closure"),
                ],
            ),
        ),
        "CN-PUBLIC-WORKER": (
            "CN-PUBLIC-WORKER",
            "China public-sector worker",
            _merge_holidays(
                standard["CN"][2],
                _china_public_worker_holidays(year),
            ),
        ),
        "RU-PUBLIC-WORKER": (
            "RU-PUBLIC-WORKER",
            "Russia public-sector worker",
            _merge_holidays(
                standard["RU"][2],
                _russia_public_worker_holidays(year),
            ),
        ),
        "AR-PUBLIC-WORKER": (
            "AR-PUBLIC-WORKER",
            "Argentina public-sector worker",
            _merge_holidays(
                standard["AR"][2],
                _south_america_public_worker_holidays(year),
            ),
        ),
        "BR-PUBLIC-WORKER": (
            "BR-PUBLIC-WORKER",
            "Brazil public-sector worker",
            _merge_holidays(
                standard["BR"][2],
                _south_america_public_worker_holidays(year),
            ),
        ),
        "CL-PUBLIC-WORKER": (
            "CL-PUBLIC-WORKER",
            "Chile public-sector worker",
            _merge_holidays(
                standard["CL"][2],
                _south_america_public_worker_holidays(year),
            ),
        ),
        "CO-PUBLIC-WORKER": (
            "CO-PUBLIC-WORKER",
            "Colombia public-sector worker",
            _merge_holidays(
                standard["CO"][2],
                _south_america_public_worker_holidays(year),
            ),
        ),
        "PE-PUBLIC-WORKER": (
            "PE-PUBLIC-WORKER",
            "Peru public-sector worker",
            _merge_holidays(
                standard["PE"][2],
                _south_america_public_worker_holidays(year),
            ),
        ),
        "UY-PUBLIC-WORKER": (
            "UY-PUBLIC-WORKER",
            "Uruguay public-sector worker",
            _merge_holidays(
                standard["UY"][2],
                _south_america_public_worker_holidays(year),
            ),
        ),
    }


def _merge_holidays(*holiday_lists: list[Holiday]) -> list[Holiday]:
    merged: dict[tuple[date, str], Holiday] = {}
    for holidays in holiday_lists:
        for holiday in holidays:
            merged[(holiday.day, holiday.name)] = holiday
    return sorted(merged.values(), key=lambda holiday: (holiday.day, holiday.name))


def _fixed(year: int, month: int, day: int, name: str) -> Holiday:
    return Holiday(date(year, month, day), name)


def _relative(base: date, days: int, name: str) -> Holiday:
    return Holiday(base + timedelta(days=days), name)


def _monday_on_or_after(day: date, name: str) -> Holiday:
    return Holiday(day + timedelta(days=(7 - day.weekday()) % 7), name)


def _sunday_observed_monday(holiday: Holiday) -> list[Holiday]:
    if holiday.day.weekday() != 6:
        return [holiday]
    return [holiday, Holiday(holiday.day + timedelta(days=1), f"{holiday.name} observed")]


def _june_solstice_date(year: int) -> date:
    y = (year - 2000) / 1000
    julian_day = (
        2451716.56767
        + (365241.62603 * y)
        + (0.00325 * y**2)
        + (0.00888 * y**3)
        - (0.00030 * y**4)
    )
    return _julian_day_to_date(julian_day)


def _julian_day_to_date(julian_day: float) -> date:
    julian_day_number = int(julian_day + 0.5)
    if julian_day_number >= 2299161:
        correction = int((julian_day_number - 1867216.25) / 36524.25)
        adjusted = julian_day_number + 1 + correction - int(correction / 4)
    else:
        adjusted = julian_day_number

    b = adjusted + 1524
    c = int((b - 122.1) / 365.25)
    d = int(365.25 * c)
    e = int((b - d) / 30.6001)

    day = b - d - int(30.6001 * e)
    month = e - 1 if e < 14 else e - 13
    year = c - 4716 if month > 2 else c - 4715
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, nth: int, name: str) -> Holiday:
    current = date(year, month, 1)
    while current.weekday() != weekday:
        current += timedelta(days=1)
    current += timedelta(days=7 * (nth - 1))
    return Holiday(current, name)


def _last_weekday(year: int, month: int, weekday: int, name: str) -> Holiday:
    current = date(year, month, calendar.monthrange(year, month)[1])
    while current.weekday() != weekday:
        current -= timedelta(days=1)
    return Holiday(current, name)


def _orthodox_easter_sunday(year: int) -> date:
    """Return Orthodox Easter Sunday in the Gregorian calendar."""
    a = year % 4
    b = year % 7
    c = year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month = (d + e + 114) // 31
    day = ((d + e + 114) % 31) + 1
    return date(year, month, day) + timedelta(days=13)


def _easter_sunday(year: int) -> date:
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _us_holidays(year: int) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _nth_weekday(year, 1, 0, 3, "Martin Luther King Jr. Day"),
        _nth_weekday(year, 2, 0, 3, "Presidents' Day"),
        _last_weekday(year, 5, 0, "Memorial Day"),
        _fixed(year, 6, 19, "Juneteenth"),
        _fixed(year, 7, 4, "Independence Day"),
        _nth_weekday(year, 9, 0, 1, "Labor Day"),
        _nth_weekday(year, 10, 0, 2, "Columbus Day"),
        _fixed(year, 11, 11, "Veterans Day"),
        _nth_weekday(year, 11, 3, 4, "Thanksgiving"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _canada_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -2, "Good Friday"),
        _last_weekday(year, 5, 0, "Victoria Day"),
        _fixed(year, 7, 1, "Canada Day"),
        _nth_weekday(year, 9, 0, 1, "Labour Day"),
        _nth_weekday(year, 10, 0, 2, "Thanksgiving"),
        _fixed(year, 11, 11, "Remembrance Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Boxing Day"),
    ]


def _uk_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _nth_weekday(year, 5, 0, 1, "Early May Bank Holiday"),
        _last_weekday(year, 5, 0, "Spring Bank Holiday"),
        _last_weekday(year, 8, 0, "Summer Bank Holiday"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Boxing Day"),
    ]


def _ireland_holidays(year: int, easter: date) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 3, 17, "Saint Patrick's Day"),
        _relative(easter, 1, "Easter Monday"),
        _nth_weekday(year, 5, 0, 1, "May Day"),
        _nth_weekday(year, 6, 0, 1, "June Bank Holiday"),
        _nth_weekday(year, 8, 0, 1, "August Bank Holiday"),
        _last_weekday(year, 10, 0, "October Bank Holiday"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Saint Stephen's Day"),
    ]
    # Ireland introduced the Saint Brigid's Day public holiday in 2023.  It is
    # observed on 1 February when that is a Friday, otherwise on the first
    # Monday in February.
    if year >= 2023:
        february_first = date(year, 2, 1)
        brigid_day = (
            february_first
            if february_first.weekday() == 4
            else _nth_weekday(year, 2, 0, 1, "Saint Brigid's Day").day
        )
        holidays.append(Holiday(brigid_day, "Saint Brigid's Day"))
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _france_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 8, "Victory Day"),
        _relative(easter, 39, "Ascension Day"),
        _fixed(year, 7, 14, "Bastille Day"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 11, 11, "Armistice Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _germany_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(easter, 39, "Ascension Day"),
        _relative(easter, 50, "Whit Monday"),
        _fixed(year, 10, 3, "German Unity Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _italy_holidays(year: int, easter: date) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 4, 25, "Liberation Day"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 6, 2, "Republic Day"),
        _fixed(year, 8, 15, "Ferragosto"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 8, "Immaculate Conception"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Saint Stephen's Day"),
    ]
    # The restored national feast of Saint Francis takes effect in 2026.
    if year >= 2026:
        holidays.append(_fixed(year, 10, 4, "Saint Francis of Assisi Day"))
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _spain_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 10, 12, "National Day"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 6, "Constitution Day"),
        _fixed(year, 12, 8, "Immaculate Conception"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _portugal_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 4, 25, "Freedom Day"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 6, 10, "Portugal Day"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 10, 5, "Republic Day"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 1, "Restoration of Independence"),
        _fixed(year, 12, 8, "Immaculate Conception"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _belgium_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(easter, 39, "Ascension Day"),
        _relative(easter, 50, "Whit Monday"),
        _fixed(year, 7, 21, "National Day"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 11, 11, "Armistice Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _netherlands_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 4, 27, "King's Day"),
        _fixed(year, 5, 5, "Liberation Day"),
        _relative(easter, 39, "Ascension Day"),
        _relative(easter, 50, "Whit Monday"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _switzerland_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 2, "Berchtold's Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _relative(easter, 39, "Ascension Day"),
        _fixed(year, 8, 1, "National Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Saint Stephen's Day"),
    ]


def _austria_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "State Holiday"),
        _relative(easter, 39, "Ascension Day"),
        _relative(easter, 50, "Whit Monday"),
        _relative(easter, 60, "Corpus Christi"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 10, 26, "National Day"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 8, "Immaculate Conception"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Saint Stephen's Day"),
    ]


def _poland_holidays(year: int, easter: date) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "State Holiday"),
        _fixed(year, 5, 3, "Constitution Day"),
        _relative(easter, 60, "Corpus Christi"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 11, 11, "Independence Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]
    if year >= 2025:
        holidays.append(_fixed(year, 12, 24, "Christmas Eve"))
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _czechia_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 8, "Liberation Day"),
        _fixed(year, 7, 5, "Saints Cyril and Methodius Day"),
        _fixed(year, 7, 6, "Jan Hus Day"),
        _fixed(year, 9, 28, "Statehood Day"),
        _fixed(year, 10, 28, "Independence Day"),
        _fixed(year, 11, 17, "Freedom and Democracy Day"),
        _fixed(year, 12, 24, "Christmas Eve"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _slovakia_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "Republic Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 8, "Victory Day"),
        _fixed(year, 7, 5, "Saints Cyril and Methodius Day"),
        _fixed(year, 8, 29, "National Uprising Day"),
        _fixed(year, 9, 1, "Constitution Day"),
        _fixed(year, 9, 15, "Our Lady of Sorrows"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 11, 17, "Freedom and Democracy Day"),
        _fixed(year, 12, 24, "Christmas Eve"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Saint Stephen's Day"),
    ]


def _hungary_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 3, 15, "National Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(easter, 50, "Whit Monday"),
        _fixed(year, 8, 20, "State Foundation Day"),
        _fixed(year, 10, 23, "National Day"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _romania_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 2, "Second New Year's Day"),
        _fixed(year, 1, 24, "Unification Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(easter, 50, "Whit Monday"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 11, 30, "Saint Andrew's Day"),
        _fixed(year, 12, 1, "National Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _greece_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _fixed(year, 3, 25, "Independence Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 10, 28, "Ochi Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Synaxis of the Mother of God"),
    ]


def _cyprus_holidays(year: int, orthodox_easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(orthodox_easter, -48, "Green Monday"),
        _fixed(year, 3, 25, "Greek Independence Day"),
        _fixed(year, 4, 1, "National Day"),
        _relative(orthodox_easter, -2, "Orthodox Good Friday"),
        _relative(orthodox_easter, 1, "Orthodox Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(orthodox_easter, 50, "Orthodox Pentecost Monday"),
        _fixed(year, 8, 15, "Dormition of the Theotokos"),
        _fixed(year, 10, 1, "Independence Day"),
        _fixed(year, 10, 28, "Ochi Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Boxing Day"),
    ]


def _malta_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 2, 10, "Feast of Saint Paul's Shipwreck"),
        _fixed(year, 3, 19, "Feast of Saint Joseph"),
        _fixed(year, 3, 31, "Freedom Day"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 5, 1, "Workers' Day"),
        _fixed(year, 6, 7, "Sette Giugno"),
        _fixed(year, 6, 29, "Feast of Saints Peter and Paul"),
        _fixed(year, 8, 15, "Assumption Day"),
        _fixed(year, 9, 8, "Victory Day"),
        _fixed(year, 9, 21, "Independence Day"),
        _fixed(year, 12, 8, "Immaculate Conception"),
        _fixed(year, 12, 13, "Republic Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _bulgaria_holidays(year: int, orthodox_easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 3, 3, "Liberation Day"),
        _relative(orthodox_easter, -2, "Orthodox Good Friday"),
        _relative(orthodox_easter, -1, "Orthodox Holy Saturday"),
        Holiday(orthodox_easter, "Orthodox Easter Sunday"),
        _relative(orthodox_easter, 1, "Orthodox Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 6, "Saint George's Day"),
        _fixed(year, 5, 24, "Culture and Literacy Day"),
        _fixed(year, 9, 6, "Unification Day"),
        _fixed(year, 9, 22, "Independence Day"),
        _fixed(year, 12, 24, "Christmas Eve"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _serbia_holidays(year: int, orthodox_easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 2, "Second New Year's Day"),
        _fixed(year, 1, 7, "Orthodox Christmas Day"),
        _fixed(year, 2, 15, "Statehood Day"),
        _fixed(year, 2, 16, "Second Statehood Day"),
        _relative(orthodox_easter, -2, "Orthodox Good Friday"),
        Holiday(orthodox_easter, "Orthodox Easter Sunday"),
        _relative(orthodox_easter, 1, "Orthodox Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 2, "Second Labour Day"),
        _fixed(year, 11, 11, "Armistice Day"),
    ]


def _ukraine_holidays(year: int, orthodox_easter: date) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 3, 8, "International Women's Day"),
        Holiday(orthodox_easter, "Orthodox Easter Sunday"),
        _relative(orthodox_easter, 49, "Orthodox Pentecost"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 6, 28, "Constitution Day"),
        _fixed(year, 8, 24, "Independence Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]
    if year < 2023:
        holidays.append(_fixed(year, 1, 7, "Orthodox Christmas Day"))
        holidays.append(_fixed(year, 10, 14, "Defenders Day"))
        holidays.append(_fixed(year, 5, 9, "Victory Day"))
    else:
        holidays.append(_fixed(year, 5, 8, "Day of Remembrance and Victory"))
        holidays.append(_fixed(year, 10, 1, "Defenders Day"))
    if year in (2022, 2023):
        holidays.append(_fixed(year, 7, 28, "Ukrainian Statehood Day"))
    elif year >= 2024:
        holidays.append(_fixed(year, 7, 15, "Ukrainian Statehood Day"))
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _russia_holidays(year: int, orthodox_easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 7, "Orthodox Christmas Day"),
        _fixed(year, 2, 23, "Defender of the Fatherland Day"),
        _fixed(year, 3, 8, "International Women's Day"),
        Holiday(orthodox_easter, "Orthodox Easter Sunday"),
        _fixed(year, 5, 1, "Spring and Labour Day"),
        _fixed(year, 5, 9, "Victory Day"),
        _fixed(year, 6, 12, "Russia Day"),
        _fixed(year, 11, 4, "Unity Day"),
    ]


def _denmark_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -3, "Maundy Thursday"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _relative(easter, 26, "Great Prayer Day"),
        _relative(easter, 39, "Ascension Day"),
        _relative(easter, 50, "Whit Monday"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _norway_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -3, "Maundy Thursday"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 17, "Constitution Day"),
        _relative(easter, 39, "Ascension Day"),
        _relative(easter, 50, "Whit Monday"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _sweden_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(easter, 39, "Ascension Day"),
        _fixed(year, 6, 6, "National Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _finland_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "May Day"),
        _relative(easter, 39, "Ascension Day"),
        _fixed(year, 12, 6, "Independence Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]



def _iceland_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -3, "Maundy Thursday"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 4, 24, "First Day of Summer"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(easter, 39, "Ascension Day"),
        _relative(easter, 50, "Whit Monday"),
        _fixed(year, 6, 17, "National Day"),
        _fixed(year, 12, 24, "Christmas Eve"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
        _fixed(year, 12, 31, "New Year's Eve"),
    ]


def _luxembourg_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 9, "Europe Day"),
        _relative(easter, 39, "Ascension Day"),
        _relative(easter, 50, "Whit Monday"),
        _fixed(year, 6, 23, "National Day"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Saint Stephen's Day"),
    ]


def _estonia_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 2, 24, "Independence Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 0, "Easter Sunday"),
        _fixed(year, 5, 1, "Spring Day"),
        _fixed(year, 6, 23, "Victory Day"),
        _fixed(year, 6, 24, "Midsummer Day"),
        _fixed(year, 8, 20, "Restoration of Independence Day"),
        _fixed(year, 12, 24, "Christmas Eve"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Boxing Day"),
    ]


def _latvia_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 4, "Restoration of Independence Day"),
        _fixed(year, 6, 23, "Midsummer Eve"),
        _fixed(year, 6, 24, "Midsummer Day"),
        _fixed(year, 11, 18, "Proclamation Day"),
        _fixed(year, 12, 24, "Christmas Eve"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Boxing Day"),
    ]


def _lithuania_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 2, 16, "Restoration of the State Day"),
        _fixed(year, 3, 11, "Restoration of Independence Day"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 6, 24, "Saint John's Day"),
        _fixed(year, 7, 6, "Statehood Day"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 24, "Christmas Eve"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Second Day of Christmas"),
    ]


def _croatia_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 30, "Statehood Day"),
        _relative(easter, 60, "Corpus Christi"),
        _fixed(year, 6, 22, "Anti-Fascist Struggle Day"),
        _fixed(year, 8, 5, "Victory and Homeland Thanksgiving Day"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 11, 18, "Remembrance Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Saint Stephen's Day"),
    ]


def _slovenia_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 2, "Second New Year's Day"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 4, 27, "Resistance Day"),
        _fixed(year, 5, 1, "May Day"),
        _fixed(year, 5, 2, "Second May Day"),
        _fixed(year, 6, 25, "Statehood Day"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 10, 31, "Reformation Day"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Independence and Unity Day"),
    ]


def _bosnia_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 2, "Second New Year's Day"),
        _fixed(year, 3, 1, "Independence Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 2, "Second Labour Day"),
        _fixed(year, 11, 25, "Statehood Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _japan_holidays(year: int) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _nth_weekday(year, 1, 0, 2, "Coming of Age Day"),
        _fixed(year, 2, 11, "National Foundation Day"),
        _fixed(year, 2, 23, "Emperor's Birthday"),
        _fixed(year, 3, 20, "Vernal Equinox Day"),
        _fixed(year, 4, 29, "Showa Day"),
        _fixed(year, 5, 3, "Constitution Memorial Day"),
        _fixed(year, 5, 4, "Greenery Day"),
        _fixed(year, 5, 5, "Children's Day"),
        _nth_weekday(year, 7, 0, 3, "Marine Day"),
        _fixed(year, 8, 11, "Mountain Day"),
        _nth_weekday(year, 9, 0, 3, "Respect for the Aged Day"),
        _fixed(year, 9, 23, "Autumnal Equinox Day"),
        _nth_weekday(year, 10, 0, 2, "Sports Day"),
        _fixed(year, 11, 3, "Culture Day"),
        _fixed(year, 11, 23, "Labour Thanksgiving Day"),
    ]


def _south_korea_holidays(year: int) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 3, 1, "Independence Movement Day"),
        _fixed(year, 5, 5, "Children's Day"),
        _fixed(year, 6, 6, "Memorial Day"),
        _fixed(year, 8, 15, "Liberation Day"),
        _fixed(year, 10, 3, "National Foundation Day"),
        _fixed(year, 10, 9, "Hangul Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]
    if seollal := _chinese_new_year(year):
        holidays.extend(
            Holiday(seollal + timedelta(days=offset), "Seollal")
            for offset in (-1, 0, 1)
        )
    if chuseok := _korean_chuseok(year):
        holidays.extend(
            Holiday(chuseok + timedelta(days=offset), "Chuseok")
            for offset in (-1, 0, 1)
        )
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _north_korea_holidays(year: int) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 2, 16, "Day of the Shining Star"),
        _fixed(year, 4, 15, "Day of the Sun"),
        _fixed(year, 4, 25, "Korean People's Revolutionary Army Foundation Day"),
        _fixed(year, 5, 1, "International Workers' Day"),
        _fixed(year, 7, 27, "Victory Day"),
        _fixed(year, 8, 15, "Liberation Day"),
        _fixed(year, 9, 9, "National Day"),
        _fixed(year, 10, 10, "Party Foundation Day"),
        _fixed(year, 12, 27, "Constitution Day"),
    ]
    if seollal := _chinese_new_year(year):
        holidays.append(Holiday(seollal, "Korean Lunar New Year"))
    if chuseok := _korean_chuseok(year):
        holidays.append(Holiday(chuseok, "Chuseok"))
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _vietnam_holidays(year: int) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 4, 30, "Reunification Day"),
        _fixed(year, 5, 1, "International Workers' Day"),
        _fixed(year, 9, 2, "National Day"),
    ]
    if tet := _chinese_new_year(year):
        holidays.extend(
            Holiday(tet + timedelta(days=offset), "Tet") for offset in range(5)
        )
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _thailand_holidays(year: int) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 4, 6, "Chakri Memorial Day"),
        _fixed(year, 4, 13, "Songkran"),
        _fixed(year, 4, 14, "Songkran"),
        _fixed(year, 4, 15, "Songkran"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 7, 28, "King's Birthday"),
        _fixed(year, 8, 12, "Queen Mother's Birthday"),
        _fixed(year, 10, 13, "King Bhumibol Memorial Day"),
        _fixed(year, 12, 5, "National Day"),
        _fixed(year, 12, 10, "Constitution Day"),
        _fixed(year, 12, 31, "New Year's Eve"),
    ]


def _singapore_holidays(year: int) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 8, 9, "National Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]
    if lunar_new_year := _chinese_new_year(year):
        holidays.extend(
            Holiday(lunar_new_year + timedelta(days=offset), "Chinese New Year")
            for offset in range(2)
        )
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _malaysia_holidays(year: int) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 8, 31, "National Day"),
        _fixed(year, 9, 16, "Malaysia Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]
    if lunar_new_year := _chinese_new_year(year):
        holidays.extend(
            Holiday(lunar_new_year + timedelta(days=offset), "Chinese New Year")
            for offset in range(2)
        )
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _philippines_holidays(year: int) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 2, 25, "People Power Anniversary"),
        _fixed(year, 4, 9, "Day of Valor"),
        _fixed(year, 5, 1, "Labor Day"),
        _fixed(year, 6, 12, "Independence Day"),
        _fixed(year, 8, 21, "Ninoy Aquino Day"),
        _last_weekday(year, 8, 0, "National Heroes Day"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 11, 30, "Bonifacio Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 30, "Rizal Day"),
    ]


def _china_holidays(year: int) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 10, 1, "National Day"),
    ]


def _china_public_worker_holidays(year: int) -> list[Holiday]:
    holidays = [
        _fixed(year, 4, 5, "Qingming Festival / public-sector closure"),
        _fixed(year, 5, 2, "Labour Day Golden Week / public-sector closure"),
        _fixed(year, 5, 3, "Labour Day Golden Week / public-sector closure"),
        _fixed(year, 10, 2, "National Day Golden Week / public-sector closure"),
        _fixed(year, 10, 3, "National Day Golden Week / public-sector closure"),
        _fixed(year, 10, 4, "National Day Golden Week / public-sector closure"),
        _fixed(year, 10, 5, "National Day Golden Week / public-sector closure"),
        _fixed(year, 10, 6, "National Day Golden Week / public-sector closure"),
        _fixed(year, 10, 7, "National Day Golden Week / public-sector closure"),
    ]
    if lunar_new_year := _chinese_new_year(year):
        holidays.extend(
            Holiday(
                lunar_new_year + timedelta(days=offset),
                "Spring Festival / public-sector closure",
            )
            for offset in range(7)
        )
    return holidays


def _south_america_public_worker_holidays(year: int) -> list[Holiday]:
    return [
        _fixed(year, 1, 2, "New Year bridge day / public-sector closure"),
        _fixed(year, 12, 24, "Christmas Eve / public-sector closure"),
        _fixed(year, 12, 31, "New Year's Eve / public-sector closure"),
    ]


def _russia_public_worker_holidays(year: int) -> list[Holiday]:
    return [
        _fixed(year, 1, day, "New Year holidays / public-sector closure")
        for day in range(2, 9)
    ] + [
        _fixed(
            year, 2, 22, "Defender of the Fatherland bridge day / public-sector closure"
        ),
        _fixed(
            year, 3, 7, "International Women's Day bridge day / public-sector closure"
        ),
        _fixed(year, 5, 2, "May holidays / public-sector closure"),
        _fixed(year, 5, 3, "May holidays / public-sector closure"),
        _fixed(year, 5, 10, "Victory Day bridge day / public-sector closure"),
        _fixed(year, 11, 3, "Unity Day bridge day / public-sector closure"),
        _fixed(year, 12, 31, "New Year's Eve / public-sector closure"),
    ]


def _chinese_new_year(year: int) -> date | None:
    dates = {
        2018: (2, 16),
        2019: (2, 5),
        2020: (1, 25),
        2021: (2, 12),
        2022: (2, 1),
        2023: (1, 22),
        2024: (2, 10),
        2025: (1, 29),
        2026: (2, 17),
        2027: (2, 6),
        2028: (1, 26),
        2029: (2, 13),
        2030: (2, 3),
        2031: (1, 23),
        2032: (2, 11),
        2033: (1, 31),
        2034: (2, 19),
        2035: (2, 8),
    }
    if year not in dates:
        return None
    month, day = dates[year]
    return date(year, month, day)


def _korean_chuseok(year: int) -> date | None:
    dates = {
        2018: (9, 24),
        2019: (9, 13),
        2020: (10, 1),
        2021: (9, 21),
        2022: (9, 10),
        2023: (9, 29),
        2024: (9, 17),
        2025: (10, 6),
        2026: (9, 25),
        2027: (9, 15),
        2028: (10, 3),
        2029: (9, 22),
        2030: (9, 12),
        2031: (10, 1),
        2032: (9, 19),
        2033: (9, 8),
        2034: (9, 27),
        2035: (9, 16),
    }
    if year not in dates:
        return None
    month, day = dates[year]
    return date(year, month, day)


def _india_holidays(year: int) -> list[Holiday]:
    return [
        _fixed(year, 1, 26, "Republic Day"),
        _fixed(year, 8, 15, "Independence Day"),
        _fixed(year, 10, 2, "Gandhi Jayanti"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _brazil_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -47, "Carnival Monday"),
        _relative(easter, -46, "Carnival Tuesday"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 4, 21, "Tiradentes"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(easter, 60, "Corpus Christi"),
        _fixed(year, 9, 7, "Independence Day"),
        _fixed(year, 10, 12, "Our Lady of Aparecida"),
        _fixed(year, 11, 2, "All Souls' Day"),
        _fixed(year, 11, 15, "Republic Proclamation Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _chile_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, -1, "Holy Saturday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 21, "Navy Day"),
        Holiday(_june_solstice_date(year), "National Indigenous Peoples Day"),
        _fixed(year, 7, 16, "Our Lady of Mount Carmel"),
        _fixed(year, 8, 15, "Assumption of Mary"),
        _fixed(year, 9, 18, "Independence Day"),
        _fixed(year, 9, 19, "Army Day"),
        _fixed(year, 10, 12, "Encounter of Two Worlds"),
        _fixed(year, 10, 31, "Reformation Day"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 8, "Immaculate Conception"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _colombia_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _monday_on_or_after(date(year, 1, 6), "Epiphany observed"),
        _monday_on_or_after(date(year, 3, 19), "Saint Joseph's Day observed"),
        _relative(easter, -3, "Maundy Thursday"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(easter, 43, "Ascension Day observed"),
        _relative(easter, 64, "Corpus Christi observed"),
        _relative(easter, 71, "Sacred Heart observed"),
        _monday_on_or_after(date(year, 6, 29), "Saint Peter and Saint Paul observed"),
        _fixed(year, 7, 20, "Independence Day"),
        _fixed(year, 8, 7, "Battle of Boyaca"),
        _monday_on_or_after(date(year, 8, 15), "Assumption of Mary observed"),
        _monday_on_or_after(date(year, 10, 12), "Columbus Day observed"),
        _monday_on_or_after(date(year, 11, 1), "All Saints' Day observed"),
        _monday_on_or_after(date(year, 11, 11), "Independence of Cartagena observed"),
        _fixed(year, 12, 8, "Immaculate Conception"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _peru_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -3, "Maundy Thursday"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 6, 7, "Battle of Arica and Flag Day"),
        _fixed(year, 6, 29, "Saint Peter and Saint Paul"),
        _fixed(year, 7, 28, "Independence Day"),
        _fixed(year, 7, 29, "Independence Day holiday"),
        _fixed(year, 8, 6, "Battle of Junin"),
        _fixed(year, 8, 30, "Saint Rose of Lima"),
        _fixed(year, 10, 8, "Battle of Angamos"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 8, "Immaculate Conception"),
        _fixed(year, 12, 9, "Battle of Ayacucho"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _uruguay_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -48, "Carnival Monday"),
        _relative(easter, -47, "Carnival Tuesday"),
        _relative(easter, -3, "Tourism Week Thursday"),
        _relative(easter, -2, "Tourism Week Friday"),
        _fixed(year, 4, 19, "Landing of the Thirty-Three Orientals"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 18, "Battle of Las Piedras"),
        _fixed(year, 6, 19, "Birth of Artigas"),
        _fixed(year, 7, 18, "Constitution Day"),
        _fixed(year, 8, 25, "Independence Day"),
        _fixed(year, 10, 12, "Day of the Americas"),
        _fixed(year, 11, 2, "All Souls' Day"),
        _fixed(year, 12, 25, "Christmas Day / Family Day"),
    ]


def _mexico_holidays(year: int) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _nth_weekday(year, 2, 0, 1, "Constitution Day"),
        _nth_weekday(year, 3, 0, 3, "Benito Juarez Day"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 9, 16, "Independence Day"),
        _nth_weekday(year, 11, 0, 3, "Revolution Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _argentina_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -48, "Carnival Monday"),
        _relative(easter, -47, "Carnival Tuesday"),
        _fixed(year, 3, 24, "Day of Remembrance"),
        _fixed(year, 4, 2, "Malvinas Day"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 5, 25, "May Revolution Day"),
        _fixed(year, 7, 9, "Independence Day"),
        _fixed(year, 12, 8, "Immaculate Conception"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]



def _costa_rica_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 4, 11, "Juan Santamaria Day"),
        _relative(easter, -3, "Maundy Thursday"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 7, 25, "Annexation of Guanacaste"),
        _fixed(year, 8, 2, "Our Lady of the Angels Day"),
        _fixed(year, 8, 15, "Mother's Day"),
        _fixed(year, 9, 15, "Independence Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _guatemala_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -3, "Maundy Thursday"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, -1, "Holy Saturday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 6, 30, "Army Day"),
        _fixed(year, 9, 15, "Independence Day"),
        _fixed(year, 10, 20, "Revolution Day"),
        _fixed(year, 11, 1, "All Saints' Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _panama_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -47, "Carnival Monday"),
        _relative(easter, -46, "Carnival Tuesday"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 11, 3, "Separation Day"),
        _fixed(year, 11, 4, "Flag Day"),
        _fixed(year, 11, 5, "Colon Day"),
        _fixed(year, 11, 10, "First Cry of Independence"),
        _fixed(year, 11, 28, "Independence Day"),
        _fixed(year, 12, 8, "Mother's Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _cuba_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "Triumph of the Revolution"),
        _fixed(year, 1, 2, "Victory Day"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 5, 1, "Labour Day"),
        _fixed(year, 7, 25, "Revolution Anniversary Eve"),
        _fixed(year, 7, 26, "National Rebellion Day"),
        _fixed(year, 7, 27, "Revolution Anniversary Holiday"),
        _fixed(year, 10, 10, "Independence Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 31, "New Year's Eve"),
    ]


def _dominican_republic_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 6, "Epiphany"),
        _fixed(year, 1, 21, "Our Lady of Altagracia"),
        _fixed(year, 1, 26, "Duarte Day"),
        _fixed(year, 2, 27, "Independence Day"),
        _relative(easter, -2, "Good Friday"),
        _fixed(year, 5, 1, "Labour Day"),
        _relative(easter, 60, "Corpus Christi"),
        _fixed(year, 8, 16, "Restoration Day"),
        _fixed(year, 9, 24, "Our Lady of Mercedes"),
        _fixed(year, 11, 6, "Constitution Day"),
        _fixed(year, 12, 25, "Christmas Day"),
    ]


def _jamaica_holidays(year: int, easter: date) -> list[Holiday]:
    labour_day = _fixed(year, 5, 23, "Labour Day")
    christmas = _fixed(year, 12, 25, "Christmas Day")
    boxing_day = _fixed(year, 12, 26, "Boxing Day")
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _relative(easter, -46, "Ash Wednesday"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 0, "Easter Sunday"),
        _relative(easter, 1, "Easter Monday"),
        labour_day,
        *_sunday_observed_monday(_fixed(year, 8, 1, "Emancipation Day")),
        *_sunday_observed_monday(_fixed(year, 8, 6, "Independence Day")),
        _nth_weekday(year, 10, 0, 3, "National Heroes' Day"),
        *_sunday_observed_monday(christmas),
    ]
    if labour_day.day.weekday() >= 5:
        holidays.append(_monday_on_or_after(labour_day.day, "Labour Day observed"))
    if christmas.day.weekday() == 6:
        holidays.append(_relative(boxing_day.day, 1, "Boxing Day observed"))
    else:
        holidays.extend(_sunday_observed_monday(boxing_day))
    return holidays


def _australia_holidays(year: int, easter: date) -> list[Holiday]:
    return [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 26, "Australia Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 4, 25, "Anzac Day"),
        _nth_weekday(year, 6, 0, 2, "King's Birthday"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Boxing Day"),
    ]


def _new_zealand_holidays(year: int, easter: date) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 1, 2, "Day after New Year's Day"),
        _fixed(year, 2, 6, "Waitangi Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 4, 25, "Anzac Day"),
        _nth_weekday(year, 6, 0, 1, "King's Birthday"),
        _nth_weekday(year, 10, 0, 4, "Labour Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Boxing Day"),
    ]
    # Legislated Matariki dates are deliberately explicit: the public holiday
    # follows the maramataka rather than a Gregorian weekday formula.
    matariki_dates = {
        2022: (6, 24), 2023: (7, 14), 2024: (6, 28), 2025: (6, 20),
        2026: (7, 10), 2027: (6, 25), 2028: (7, 14), 2029: (7, 6),
        2030: (6, 21), 2031: (7, 11), 2032: (7, 2), 2033: (6, 24),
        2034: (7, 7), 2035: (6, 29), 2036: (7, 18), 2037: (7, 10),
        2038: (6, 25), 2039: (7, 15), 2040: (7, 6), 2041: (7, 19),
        2042: (7, 11), 2043: (7, 3), 2044: (6, 24), 2045: (7, 7),
        2046: (6, 29), 2047: (7, 19), 2048: (7, 3), 2049: (6, 25),
        2050: (7, 15), 2051: (6, 30), 2052: (6, 21),
    }
    if matariki := matariki_dates.get(year):
        holidays.append(_fixed(year, *matariki, "Matariki"))
    return sorted(holidays, key=lambda holiday: (holiday.day, holiday.name))


def _gregorian_from_jdn(jdn: int) -> date:
    """Convert a Julian day number to a Gregorian date."""
    a = jdn + 32044
    b = (4 * a + 3) // 146097
    c = a - (146097 * b) // 4
    d = (4 * c + 3) // 1461
    e = c - (1461 * d) // 4
    m = (5 * e + 2) // 153
    day = e - (153 * m + 2) // 5 + 1
    month = m + 3 - 12 * (m // 10)
    year = 100 * b + d - 4800 + (m // 10)
    return date(year, month, day)


def _solar_hijri_new_year(gregorian_year: int) -> date | None:
    """Model 1 Farvardin using Borkowski's Jalali break-year calculation.

    The model covers Solar Hijri years -61 through 3177 (Gregorian starts
    560 through 3798). Official equinox announcements remain authoritative.
    See https://www.astro.uni.torun.pl/~kb/Papers/EMP/PersianC-EMP.htm.
    """
    solar_year = gregorian_year - 621
    breaks = (-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181,
              1210, 1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178)
    if not breaks[0] <= solar_year < breaks[-1]:
        return None
    solar_leaps = -14
    previous = breaks[0]
    for boundary in breaks[1:]:
        interval = boundary - previous
        if solar_year < boundary:
            break
        solar_leaps += 8 * (interval // 33) + (interval % 33) // 4
        previous = boundary
    elapsed = solar_year - previous
    solar_leaps += 8 * (elapsed // 33) + ((elapsed % 33) + 3) // 4
    if interval % 33 == 4 and interval - elapsed == 4:
        solar_leaps += 1
    gregorian_leaps = (
        gregorian_year // 4 - ((gregorian_year // 100 + 1) * 3) // 4 - 150
    )
    return date(gregorian_year, 3, 20 + solar_leaps - gregorian_leaps)


def _iran_solar_holidays(year: int) -> list[Holiday]:
    """Iran's recurring official Solar Hijri holiday reference set.

    Month/day rules: https://en.wikipedia.org/wiki/Public_holidays_in_Iran.
    These are modern reference rules, not a reconstruction of past regimes.
    """
    holidays = []
    rules = [
        (1, day, f"Nowruz day {day}") for day in range(1, 5)
    ] + [
        (1, 12, "Islamic Republic Day"),
        (1, 13, "Nature's Day / Sizdah Bedar"),
        (3, 14, "Death of Imam Khomeini"),
        (3, 15, "15 Khordad Uprising"),
        (11, 22, "Islamic Revolution Day"),
        (12, 29, "Oil Nationalization Day"),
    ]
    # January/February holidays belong to the preceding Solar Hijri year.
    for start_year in (year - 1, year):
        start = _solar_hijri_new_year(start_year)
        if start is None:
            continue
        for month, day, name in rules:
            offset = 31 * (month - 1) if month <= 6 else 186 + 30 * (month - 7)
            current = start + timedelta(days=offset + day - 1)
            if current.year == year:
                if name == "Death of Imam Khomeini" and year < 1989:
                    continue
                holidays.append(Holiday(current, name))
    # Esfand 30 is an additional year-end holiday in a Solar Hijri leap year.
    start = _solar_hijri_new_year(year - 1)
    end = _solar_hijri_new_year(year)
    if start and end and (end - start).days == 366:
        holidays.append(Holiday(end - timedelta(days=1), "Solar Hijri leap-year end"))
    return _merge_holidays(holidays)


def _iran_shia_holidays(year: int) -> list[Holiday]:
    """Iranian Shia public observances, using the existing tabular calendar.

    In particular, Iran observes Muhammad's birthday on 17 Rabi al-Awwal,
    rather than the 12th used by the Arabian reference profiles.
    """
    rules = [
        (1, 9, "Tasua"),
        (1, 10, "Ashura"),
        (2, 20, "Arbaeen"),
        (2, 28, "Death of Prophet Muhammad and Martyrdom of Imam Hasan"),
        (2, 30, "Martyrdom of Imam Reza"),
        (3, 8, "Martyrdom of Imam Hasan al-Askari"),
        (3, 17, "Birthday of Prophet Muhammad and Imam Ja'far al-Sadiq"),
        (6, 3, "Martyrdom of Fatima"),
        (7, 13, "Birthday of Imam Ali"),
        (7, 27, "Prophet's Ascension / Mab'ath"),
        (8, 15, "Birthday of Imam Mahdi"),
        (9, 21, "Martyrdom of Imam Ali"),
        (10, 1, "Eid al-Fitr day 1"),
        (10, 2, "Eid al-Fitr day 2"),
        (10, 25, "Martyrdom of Imam Ja'far al-Sadiq"),
        (12, 10, "Eid al-Adha"),
        (12, 18, "Eid al-Ghadir"),
    ]
    # A 30-year tabular Islamic cycle contains 10631 days. Estimating from
    # January 1 also captures years with two occurrences of a lunar holiday.
    epoch = date(622, 7, 19)
    approximate_year = (date(year, 1, 1) - epoch).days * 30 // 10631 + 1
    holidays = []
    for lunar_year in range(max(1, approximate_year - 1), approximate_year + 3):
        for month, day, name in rules:
            # Safar can have 29 days in the tabular model. Imam Reza's
            # commemoration is on its final day, not on 1 Rabi al-Awwal.
            current = (
                _islamic_to_gregorian(lunar_year, 3, 1) - timedelta(days=1)
                if (month, day) == (2, 30)
                else _islamic_to_gregorian(lunar_year, month, day)
            )
            if current.year == year:
                holidays.append(Holiday(current, f"{name} (estimated)"))
    return _merge_holidays(holidays)


def _zoroastrian_holidays(year: int, variant: str) -> list[Holiday]:
    """Major Zoroastrian festivals in four explicitly defined conventions.

    Qadimi and Shahanshahi use 365-day years anchored on Nowruz 2000:
    July 22 and August 21, respectively. Fasli uses March 21; Bastani uses
    the Iranian Solar Hijri equinox model. All have twelve 30-day months
    followed by five Gatha days (plus a seasonal leap day when needed).
    See https://en.wikipedia.org/wiki/Zoroastrian_calendar and
    https://en.wikipedia.org/wiki/Zoroastrian_festivals.
    """
    if variant in {"Bastani", "Fasli"}:
        starts = [
            _solar_hijri_new_year(y) if variant == "Bastani" else date(y, 3, 21)
            for y in (year - 1, year)
            if y >= 1
        ]
    elif variant in {"Qadimi", "Shahanshahi"}:
        anchor = date(2000, 7, 22) if variant == "Qadimi" else date(2000, 8, 21)
        cycle = (date(year, 1, 1) - anchor).days // 365
        starts = [anchor + timedelta(days=365 * i) for i in (cycle, cycle + 1)]
    else:
        raise ValueError(f"unknown Zoroastrian calendar: {variant}")
    # Offsets are zero-based, with 30 days in every named month.
    festivals = [
        (0, "Nowruz"),
        (5, "Khordad Sal / Birth of Zoroaster"),
        (102, "Tirgan"),
        (195, "Mehregan"),
        (280, "Zartosht No-Diso / Death of Zoroaster"),
    ]
    for first, name in [
        (40, "Maidyozarem Gahambar"),
        (100, "Maidyoshahem Gahambar"),
        (175, "Paitishahem Gahambar"),
        (205, "Ayathrem Gahambar"),
        (285, "Maidyarem Gahambar"),
        (360, "Hamaspathmaidyem Gahambar / Gatha days"),
    ]:
        festivals.extend((first + i, f"{name} day {i + 1}") for i in range(5))
    holidays = []
    for start in starts:
        if start is None:
            continue
        for offset, name in festivals:
            current = start + timedelta(days=offset)
            if current.year == year:
                holidays.append(Holiday(current, f"{name} ({variant} reference)"))
    return _merge_holidays(holidays)


def _islamic_to_gregorian(islamic_year: int, month: int, day: int) -> date:
    """Return an approximate Gregorian date for a tabular Islamic calendar day."""
    jdn = (
        day
        + math.ceil(29.5 * (month - 1))
        + (islamic_year - 1) * 354
        + math.floor((3 + (11 * islamic_year)) / 30)
        + 1948439
    )
    return _gregorian_from_jdn(int(jdn))


def _islamic_holidays_for_gregorian_year(
    year: int, month: int, day: int, duration: int, name: str
) -> list[Holiday]:
    holidays = []
    for islamic_year in range(year - 580, year - 576):
        start = _islamic_to_gregorian(islamic_year, month, day)
        for offset in range(duration):
            current = start + timedelta(days=offset)
            if current.year == year:
                suffix = f" day {offset + 1}" if duration > 1 else ""
                holidays.append(Holiday(current, f"{name}{suffix}"))
    return holidays


def _eid_al_fitr(year: int, duration: int = 3) -> list[Holiday]:
    return _islamic_holidays_for_gregorian_year(year, 10, 1, duration, "Eid al-Fitr")


def _eid_al_adha(year: int, duration: int = 4) -> list[Holiday]:
    return _islamic_holidays_for_gregorian_year(year, 12, 10, duration, "Eid al-Adha")


def _islamic_new_year(year: int) -> list[Holiday]:
    return _islamic_holidays_for_gregorian_year(year, 1, 1, 1, "Islamic New Year")


def _prophet_birthday(year: int) -> list[Holiday]:
    return _islamic_holidays_for_gregorian_year(year, 3, 12, 1, "Prophet's Birthday")


def _arab_islamic_holiday_set(year: int) -> list[Holiday]:
    return _merge_holidays(
        _eid_al_fitr(year),
        _eid_al_adha(year),
        _islamic_new_year(year),
        _prophet_birthday(year),
    )


def _uae_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 12, 2, "National Day"),
            _fixed(year, 12, 3, "National Day holiday"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _saudi_arabia_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [_fixed(year, 2, 22, "Founding Day"), _fixed(year, 9, 23, "National Day")],
        _eid_al_fitr(year, duration=4),
        _eid_al_adha(year, duration=4),
    )


def _egypt_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 7, "Coptic Christmas"),
            _fixed(year, 1, 25, "Revolution Day / Police Day"),
            _fixed(year, 4, 25, "Sinai Liberation Day"),
            _fixed(year, 5, 1, "Labour Day"),
            _fixed(year, 6, 30, "June 30 Revolution"),
            _fixed(year, 7, 23, "Revolution Day"),
            _fixed(year, 10, 6, "Armed Forces Day"),
        ],
        _arab_islamic_holiday_set(year),
    )



def _african_fixed_with_sunday_observance(
    year: int, fixed_holidays: list[tuple[int, int, str]]
) -> list[Holiday]:
    holidays: list[Holiday] = []
    for month, day, name in fixed_holidays:
        holidays.extend(_sunday_observed_monday(_fixed(year, month, day, name)))
    return holidays


def _nigeria_holidays(year: int, easter: date) -> list[Holiday]:
    return _merge_holidays(
        _african_fixed_with_sunday_observance(
            year,
            [
                (1, 1, "New Year's Day"),
                (5, 1, "Workers' Day"),
                (6, 12, "Democracy Day"),
                (10, 1, "Independence Day"),
                (12, 25, "Christmas Day"),
                (12, 26, "Boxing Day"),
            ],
        ),
        [_relative(easter, -2, "Good Friday"), _relative(easter, 1, "Easter Monday")],
        _eid_al_fitr(year, duration=2),
        _eid_al_adha(year, duration=2),
        _prophet_birthday(year),
    )


def _ghana_holidays(year: int, easter: date) -> list[Holiday]:
    return _merge_holidays(
        _african_fixed_with_sunday_observance(
            year,
            [
                (1, 1, "New Year's Day"),
                (1, 7, "Constitution Day"),
                (3, 6, "Independence Day"),
                (5, 1, "May Day"),
                (8, 4, "Founders' Day"),
                (9, 21, "Kwame Nkrumah Memorial Day"),
                (12, 5, "Farmers' Day"),
                (12, 25, "Christmas Day"),
                (12, 26, "Boxing Day"),
            ],
        ),
        [_relative(easter, -2, "Good Friday"), _relative(easter, 1, "Easter Monday")],
        _eid_al_fitr(year),
        _eid_al_adha(year),
    )


def _cote_divoire_holidays(year: int, easter: date) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 5, 1, "Labour Day"),
            _fixed(year, 8, 7, "Independence Day"),
            _fixed(year, 11, 15, "National Peace Day"),
            _fixed(year, 12, 25, "Christmas Day"),
            _relative(easter, 1, "Easter Monday"),
            _relative(easter, 39, "Ascension Day"),
            _relative(easter, 50, "Whit Monday"),
            _fixed(year, 8, 15, "Assumption of Mary"),
            _fixed(year, 11, 1, "All Saints' Day"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _senegal_holidays(year: int, easter: date) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 4, 4, "Independence Day"),
            _fixed(year, 5, 1, "Labour Day"),
            _fixed(year, 8, 15, "Assumption of Mary"),
            _fixed(year, 11, 1, "All Saints' Day"),
            _fixed(year, 12, 25, "Christmas Day"),
            _relative(easter, 1, "Easter Monday"),
            _relative(easter, 39, "Ascension Day"),
            _relative(easter, 50, "Whit Monday"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _kenya_holidays(year: int, easter: date) -> list[Holiday]:
    return _merge_holidays(
        _african_fixed_with_sunday_observance(
            year,
            [
                (1, 1, "New Year's Day"),
                (5, 1, "Labour Day"),
                (6, 1, "Madaraka Day"),
                (10, 10, "Mazingira Day"),
                (10, 20, "Mashujaa Day"),
                (12, 12, "Jamhuri Day"),
                (12, 25, "Christmas Day"),
                (12, 26, "Boxing Day"),
            ],
        ),
        [_relative(easter, -2, "Good Friday"), _relative(easter, 1, "Easter Monday")],
        _eid_al_fitr(year),
        _eid_al_adha(year),
    )


def _ethiopia_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 7, "Ethiopian Christmas"),
            _fixed(year, 1, 19, "Timkat"),
            _fixed(year, 3, 2, "Adwa Victory Day"),
            _fixed(year, 5, 1, "International Labour Day"),
            _fixed(year, 5, 5, "Patriots' Victory Day"),
            _fixed(year, 5, 28, "Derg Downfall Day"),
            _fixed(year, 9, 11, "Ethiopian New Year"),
            _fixed(year, 9, 27, "Meskel"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _namibia_holidays(year: int, easter: date) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 3, 21, "Independence Day"),
        _relative(easter, -2, "Good Friday"),
        _relative(easter, 1, "Easter Monday"),
        _fixed(year, 5, 1, "Workers' Day"),
        _fixed(year, 5, 4, "Cassinga Day"),
        _relative(easter, 39, "Ascension Day"),
        _fixed(year, 5, 25, "Africa Day"),
        _fixed(year, 8, 26, "Heroes Day"),
        _fixed(year, 12, 10, "Human Rights Day"),
        _fixed(year, 12, 25, "Christmas Day"),
        _fixed(year, 12, 26, "Family Day"),
    ]
    if year >= 2025:
        holidays.append(_fixed(year, 5, 28, "Genocide Remembrance Day"))
    public_days = {holiday.day for holiday in holidays}
    observed = [
        _relative(holiday.day, 1, f"{holiday.name} observed")
        for holiday in holidays
        if holiday.day.weekday() == 6 and holiday.day + timedelta(days=1) not in public_days
    ]
    return holidays + observed


def _south_africa_holidays(year: int, easter: date) -> list[Holiday]:
    return _merge_holidays(
        _african_fixed_with_sunday_observance(
            year,
            [
                (1, 1, "New Year's Day"),
                (3, 21, "Human Rights Day"),
                (4, 27, "Freedom Day"),
                (5, 1, "Workers' Day"),
                (6, 16, "Youth Day"),
                (8, 9, "National Women's Day"),
                (9, 24, "Heritage Day"),
                (12, 16, "Day of Reconciliation"),
                (12, 25, "Christmas Day"),
                (12, 26, "Day of Goodwill"),
            ],
        ),
        [_relative(easter, -2, "Good Friday"), _relative(easter, 1, "Family Day")],
    )

def _hebrew_calendar_elapsed_days(year: int) -> int:
    months_elapsed = (
        235 * ((year - 1) // 19)
        + 12 * ((year - 1) % 19)
        + (7 * ((year - 1) % 19) + 1) // 19
    )
    parts = 204 + 793 * (months_elapsed % 1080)
    hours = 5 + 12 * months_elapsed + 793 * (months_elapsed // 1080) + parts // 1080
    day = 1 + 29 * months_elapsed + hours // 24
    parts_remaining = 1080 * (hours % 24) + parts % 1080

    if (
        parts_remaining >= 19440
        or (not _is_hebrew_leap_year(year) and day % 7 == 2 and parts_remaining >= 9924)
        or (
            _is_hebrew_leap_year(year - 1) and day % 7 == 1 and parts_remaining >= 16789
        )
    ):
        day += 1

    if day % 7 in {0, 3, 5}:
        day += 1
    return day


def _is_hebrew_leap_year(year: int) -> bool:
    return (7 * year + 1) % 19 < 7


def _hebrew_year_days(year: int) -> int:
    return _hebrew_calendar_elapsed_days(year + 1) - _hebrew_calendar_elapsed_days(year)


def _hebrew_month_days(year: int, month: int) -> int:
    if month in {2, 4, 6, 10, 13}:
        return 29
    if month == 12 and not _is_hebrew_leap_year(year):
        return 29
    if month == 8 and _hebrew_year_days(year) % 10 != 5:
        return 29
    if month == 9 and _hebrew_year_days(year) % 10 == 3:
        return 29
    return 30


def _hebrew_to_gregorian(year: int, month: int, day: int) -> date:
    # Absolute date of the Hebrew epoch relative to date.toordinal().
    hebrew_epoch = -1373428
    days = _hebrew_calendar_elapsed_days(year) + day - 1
    if month >= 7:
        days += sum(_hebrew_month_days(year, current) for current in range(7, month))
    else:
        last_month = 13 if _is_hebrew_leap_year(year) else 12
        days += sum(
            _hebrew_month_days(year, current) for current in range(7, last_month + 1)
        )
        days += sum(_hebrew_month_days(year, current) for current in range(1, month))
    return date.fromordinal(hebrew_epoch + days)


def _hebrew_holiday_for_gregorian_year(
    year: int, hebrew_month: int, hebrew_day: int, name: str
) -> list[Holiday]:
    holidays = []
    for hebrew_year in range(year + 3759, year + 3762):
        holiday = _hebrew_to_gregorian(hebrew_year, hebrew_month, hebrew_day)
        if holiday.year == year:
            holidays.append(Holiday(holiday, name))
    return holidays


def _israel_independence_day(year: int) -> list[Holiday]:
    holidays = []
    for hebrew_year in range(year + 3759, year + 3762):
        observed = _hebrew_to_gregorian(hebrew_year, 2, 5)
        if observed.weekday() in {4, 5}:
            observed -= timedelta(days=1 if observed.weekday() == 4 else 2)
        elif observed.weekday() == 0:
            observed += timedelta(days=1)
        if observed.year == year:
            holidays.append(Holiday(observed, "Independence Day reference"))
    return holidays


def _israel_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        _hebrew_holiday_for_gregorian_year(year, 1, 15, "Passover reference day"),
        _hebrew_holiday_for_gregorian_year(year, 1, 21, "Passover final reference day"),
        _israel_independence_day(year),
        _hebrew_holiday_for_gregorian_year(year, 3, 6, "Shavuot reference day"),
        _hebrew_holiday_for_gregorian_year(year, 7, 1, "Rosh Hashanah reference day"),
        _hebrew_holiday_for_gregorian_year(year, 7, 10, "Yom Kippur reference day"),
        _hebrew_holiday_for_gregorian_year(year, 7, 15, "Sukkot reference day"),
        _hebrew_holiday_for_gregorian_year(year, 7, 22, "Simchat Torah reference day"),
    )


def _qatar_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [_fixed(year, 12, 18, "National Day")], _eid_al_fitr(year), _eid_al_adha(year)
    )


def _kuwait_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 2, 25, "National Day"),
            _fixed(year, 2, 26, "Liberation Day"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _bahrain_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 12, 16, "National Day"),
            _fixed(year, 12, 17, "National Day holiday"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _oman_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 1, 11, "Accession Day"),
            _fixed(year, 11, 18, "National Day"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _jordan_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 5, 1, "Labour Day"),
            _fixed(year, 5, 25, "Independence Day"),
            _fixed(year, 12, 25, "Christmas Day"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _turkiye_holidays(year: int) -> list[Holiday]:
    holidays = [
        _fixed(year, 1, 1, "New Year's Day"),
        _fixed(year, 4, 23, "National Sovereignty and Children's Day"),
        _fixed(year, 5, 19, "Youth and Sports Day"),
        _fixed(year, 8, 30, "Victory Day"),
        _fixed(year, 10, 29, "Republic Day"),
    ]
    if year >= 2009:
        holidays.append(_fixed(year, 5, 1, "Labour and Solidarity Day"))
    if year >= 2017:
        holidays.append(_fixed(year, 7, 15, "Democracy and National Unity Day"))
    return _merge_holidays(
        holidays,
        _islamic_holidays_for_gregorian_year(year, 10, 1, 3, "Ramazan Bayramı (estimated)"),
        _islamic_holidays_for_gregorian_year(year, 12, 10, 4, "Kurban Bayramı (estimated)"),
    )


def _lebanon_holidays(year: int, easter: date) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 2, 9, "Saint Maroun's Day"),
            _fixed(year, 5, 1, "Labour Day"),
            _fixed(year, 11, 22, "Independence Day"),
            _fixed(year, 12, 25, "Christmas Day"),
            _relative(easter, -2, "Good Friday"),
            _relative(easter, 1, "Easter Monday"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _morocco_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 1, 11, "Independence Manifesto Day"),
            _fixed(year, 5, 1, "Labour Day"),
            _fixed(year, 7, 30, "Throne Day"),
            _fixed(year, 8, 14, "Oued Ed-Dahab Day"),
            _fixed(year, 8, 20, "Revolution Day"),
            _fixed(year, 8, 21, "Youth Day"),
            _fixed(year, 11, 6, "Green March"),
            _fixed(year, 11, 18, "Independence Day"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _tunisia_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 3, 20, "Independence Day"),
            _fixed(year, 4, 9, "Martyrs' Day"),
            _fixed(year, 5, 1, "Labour Day"),
            _fixed(year, 7, 25, "Republic Day"),
            _fixed(year, 8, 13, "Women's Day"),
            _fixed(year, 10, 15, "Evacuation Day"),
            _fixed(year, 12, 17, "Revolution Day"),
        ],
        _arab_islamic_holiday_set(year),
    )


def _algeria_holidays(year: int) -> list[Holiday]:
    return _merge_holidays(
        [
            _fixed(year, 1, 1, "New Year's Day"),
            _fixed(year, 1, 12, "Amazigh New Year"),
            _fixed(year, 5, 1, "Labour Day"),
            _fixed(year, 7, 5, "Independence Day"),
            _fixed(year, 11, 1, "Revolution Day"),
        ],
        _arab_islamic_holiday_set(year),
    )

