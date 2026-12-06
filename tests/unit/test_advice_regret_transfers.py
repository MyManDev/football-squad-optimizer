"""Check conditional transfer proofs against exhaustive slot assignments and official scoring."""

from dataclasses import replace
from itertools import product

import pandas as pd
import pytest
from scripts._advice_regret import Budget, Plan, Week
from scripts._advice_regret_transfers import transfer_hindsight


def fixture() -> tuple[Week, Plan]:
    positions = ["GK"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3 + ["DEF", "FWD"]
    frame = pd.DataFrame(
        {
            "player_id": range(17),
            "position": positions,
            "team_id": range(17),
            "price_tenths": [50] * 15 + [51, 51],
            "expected_points": range(17),
            "minutes": [90] * 7 + [0] + [90] * 4 + [0] + [90] * 4,
            "total_points": [3, 4, 2, 2, 2, -2, 5, 0, 6, 1, 1, 3, 0, 2, 2, 8, 10],
            "card_participation": [False] * 17,
        }
    )
    return Week(frame), Plan((0, 2, 3, 4, 7, 8, 9, 10, 12, 13, 14), (1, 5, 6, 11), 12, 8)


@pytest.mark.parametrize("chip", [None, "bboost", "3xc", "freehit"])
def test_matches_every_legal_same_position_replacement(chip: str | None) -> None:
    week, original = fixture()
    original = replace(original, chip=chip)
    state = Budget(2, dict.fromkeys(original.squad, 50), 1)
    captain = original.squad.index(original.captain)
    vice = original.squad.index(original.vice)
    best = -1000
    for outgoing_def, outgoing_fwd in product([None, 2, 3, 4, 5, 6], [None, 12, 13, 14]):
        recruits = {p: new for p, new in [(outgoing_def, 15), (outgoing_fwd, 16)] if p is not None}
        slots = tuple(recruits.get(p, p) for p in original.squad)
        cost = 0 if chip == "freehit" else 4 * max(0, len(recruits) - state.free)
        plan = Plan(slots[:11], slots[11:], slots[captain], slots[vice], cost, chip)
        best = max(best, week.official(plan))
    assert transfer_hindsight(week, state, original) == best


def test_cannot_move_retained_starters_or_skip_a_negative_mandatory_autosub() -> None:
    week, original = fixture()
    # Both outside players cost more than the matching sale. The original picks are the
    # only affordable fifteen, with the negative defender ahead of the positive one.
    week.frame.loc[12, "minutes"] = 90
    week = Week(week.frame.reset_index(drop=True))
    assert transfer_hindsight(
        week, Budget(0, dict.fromkeys(original.squad, 50), 1), original
    ) == week.official(original)
