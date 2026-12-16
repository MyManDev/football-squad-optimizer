"""Read member picks from one captured response, using canonical player codes.

This offline application adapter implements EntryPicksProvider. Network transport and
backend context/cache assembly remain in the platform layer.
"""

from collections.abc import Mapping, Sequence

import pandas as pd

from squadopt.application.early_results import EARLY_SCORE_ERRORS, official_week_points
from squadopt.application.forecast_record import CaptureReading, WeekOutcome
from squadopt.data.errors import DataError
from squadopt.data.member_picks import CapturePicksProvider as CapturePicksProvider
from squadopt.data.member_picks import capture_element_codes as capture_element_codes
from squadopt.data.payloads.fpl_live import (
    BOOTSTRAP_PAYLOAD,
    EntryGameweekPoints,
    entry_history_payload,
    entry_picks_payload,
    entry_week_lineup,
    fpl_entry_history_points,
    gameweek_deadlines,
    gameweek_is_checked,
    gameweek_is_over,
    live_event_outcomes,
    live_payload,
)
from squadopt.live import season_from_bootstrap


def forecast_capture_reading(
    payloads: Mapping[str, bytes], *, snapshot_id: str, captured_at_utc: str
) -> CaptureReading:
    """What the season's forecast record reads from one capture.

    The season and each gameweek's deadline come from the capture's event list, and a
    gameweek's outcome from its live document, by persistent player code. A week has an
    outcome once the capture shows it over: its event finished and checked, or every match
    of it finished in the capture's fixture list, the rule the published points move by.
    A week that is over and whose live document is missing or does not read has none, and
    one printed line says so.
    """

    if BOOTSTRAP_PAYLOAD not in payloads:
        raise DataError(f"Capture {snapshot_id} holds no bootstrap payload.")
    bootstrap = payloads[BOOTSTRAP_PAYLOAD]

    def outcome(gameweek: int) -> WeekOutcome | None:
        try:
            if not gameweek_is_over(payloads, gameweek):
                return None
            frame = live_event_outcomes(
                payloads[live_payload(gameweek)], bootstrap, gameweek=gameweek
            )
            checked = gameweek_is_checked(payloads, gameweek)
        except EARLY_SCORE_ERRORS as error:
            print(
                f"forecast record: gameweek {gameweek} keeps its actual column, its live "
                f"document does not read from {snapshot_id} ({type(error).__name__}: {error})"
            )
            return None
        points = dict(
            zip(
                frame["player_id"].astype("int64").tolist(),
                frame["total_points"].astype("int64").tolist(),
                strict=True,
            )
        )
        return WeekOutcome(points=points, checked=checked)

    return CaptureReading(
        snapshot_id=snapshot_id,
        captured_at_utc=captured_at_utc,
        season=season_from_bootstrap(bootstrap),
        deadlines={
            deadline.gameweek: deadline.deadline_utc for deadline in gameweek_deadlines(bootstrap)
        },
        elements={code: element for element, code in capture_element_codes(payloads).items()},
        outcome=outcome,
    )


def early_member_week(
    payloads: Mapping[str, bytes],
    *,
    entry_id: int,
    gameweek: int,
    outcomes: pd.DataFrame | None = None,
) -> EntryGameweekPoints:
    """One member's week from a capture's picks and live document, before the game's check.

    For a week whose matches are over while the game has not yet finalised it. The member's
    own history row is short then for anyone whose starter did not play, so the week is
    scored from the lineup they named (``early_results``). ``points`` is gross, as in a
    history row; ``transfer_cost`` is the cost the picks state; and ``total_points`` is
    the member's total at the week before, from their history, plus the net week. A
    member with no earlier row joined this week and starts from nothing.

    Raises one of ``EARLY_SCORE_ERRORS`` when the capture does not hold what the score
    needs: the member's picks for the week, their history, the week's live document, or a
    week before it that the game has checked, which the running total is built on.
    ``outcomes`` may be a later capture's reading of the same week's live document.
    """

    bootstrap = payloads[BOOTSTRAP_PAYLOAD]
    if gameweek > 1 and not gameweek_is_checked(payloads, gameweek - 1):
        raise DataError(
            f"Gameweek {gameweek - 1} is not checked in this capture, so no running total "
            f"can be carried into gameweek {gameweek}."
        )
    lineup = entry_week_lineup(
        payloads[entry_picks_payload(entry_id, gameweek)],
        bootstrap,
        entry_id=entry_id,
        gameweek=gameweek,
    )
    if lineup.finalised is not None:
        return lineup.finalised
    if outcomes is None:
        outcomes = live_event_outcomes(
            payloads[live_payload(gameweek)], bootstrap, gameweek=gameweek
        )
    earlier = [
        row
        for row in fpl_entry_history_points(
            payloads[entry_history_payload(entry_id)], entry_id=entry_id
        )
        if row.gameweek < gameweek
    ]
    points = official_week_points(lineup, outcomes)
    return EntryGameweekPoints(
        entry_id=entry_id,
        gameweek=gameweek,
        points=points,
        total_points=(earlier[-1].total_points if earlier else 0) + points - lineup.transfer_cost,
        transfer_cost=lineup.transfer_cost,
    )


def early_member_weeks(
    payloads: Mapping[str, bytes], entry_ids: Sequence[int], *, gameweek: int
) -> dict[int, EntryGameweekPoints] | None:
    """Every named member's early week, all of them or none.

    ``None`` when any one member cannot be scored, with one printed line naming the member
    and the reason. A league table or a mean over the members who happened to be readable
    would rank a short number beside a full one, so the week is then left for the game's
    check instead.
    """

    try:
        outcomes = live_event_outcomes(
            payloads[live_payload(gameweek)], payloads[BOOTSTRAP_PAYLOAD], gameweek=gameweek
        )
    except EARLY_SCORE_ERRORS as error:
        print(
            f"early results: gameweek {gameweek} waits for the game's check, its live "
            f"document does not read ({type(error).__name__}: {error})"
        )
        return None
    weeks: dict[int, EntryGameweekPoints] = {}
    for entry_id in entry_ids:
        try:
            weeks[entry_id] = early_member_week(
                payloads, entry_id=entry_id, gameweek=gameweek, outcomes=outcomes
            )
        except EARLY_SCORE_ERRORS as error:
            print(
                f"early results: gameweek {gameweek} waits for the game's check, member "
                f"{entry_id} cannot be scored from picks ({type(error).__name__}: {error})"
            )
            return None
    return weeks
