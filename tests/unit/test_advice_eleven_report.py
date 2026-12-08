from copy import deepcopy

import pytest
from scripts._advice_eleven_report import flag, summarize


def population():
    return [
        {
            "side": side,
            "season": "2026-27",
            "gameweek": gw,
            "member": member,
            "observed": member + (2 if side == "advice" else 0),
            "eleven_only": member + 3,
            "loss": 1 if side == "advice" else 3,
            "bench_order": 0,
            "zero_minute_starter": 0,
            "played_starter": 1 if side == "advice" else 3,
            "absences": [],
            "zero_minute_starters": [],
            "zero_minute_replacements_gain": 0,
            "bench_order_overlap": 0,
            "played_stage_change": {"direct_played_swap": None},
            "captured_at_utc": "capture",
            "deadline_utc": "deadline",
            "hours_before_deadline": gw,
        }
        for gw in range(4, 14)
        for side in ("member", "advice")
        for member in range(1, 16)
    ]


def test_paired_draws_keep_all_fifteen_members_and_both_scores():
    rows = population()
    result = summarize(rows)
    assert result["paired"]["net"]["interval_90_total"] == [300, 300]
    assert result["paired"]["loss"]["interval_90_total"] == [-300, -300]
    assert result["capture_hours_spearman"]["loss"]["advice_minus_member"] is None
    incomplete = deepcopy(rows)
    incomplete.pop()
    with pytest.raises(ValueError, match="fifteen paired"):
        summarize(incomplete)


@pytest.mark.parametrize(
    ("status", "chance", "expected"),
    [
        (None, None, "unknown"),
        ("a", None, "unflagged"),
        ("a", 75, "flagged"),
        ("d", 100, "flagged"),
    ],
)
def test_flag_uses_only_captured_information(status, chance, expected):
    assert flag({"status": status, "chance_of_playing": chance}) == expected
