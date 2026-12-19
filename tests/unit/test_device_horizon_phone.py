"""The phone reading's driver: its cells, its references and its declared outcome."""

from __future__ import annotations

from typing import Any

import pytest
from tests.unit import device_horizon_phone as phone
from tests.unit.test_device_horizon_admission_record import REFERENCES, sample

HEAD = "a" * 40
CELLS = phone.declared_order()
DESKTOP = "gw15-member1-own"
ANSWER = sample(0)
# Every cell gives the one synthetic answer of the desktop half's tests.
PREPARED = {
    "repository_commit": HEAD,
    "order": CELLS,
    "references": dict.fromkeys(CELLS, REFERENCES[DESKTOP]),
}


def attempt(cell: str, number: int = 0, seconds: float = 20.0, **changes: Any) -> dict[str, Any]:
    return {
        "cell": cell,
        "attempt": number,
        "started_at": "2026-12-16T09:00:00Z",
        "reported_at": "2026-12-16T09:00:20Z",
        "void": None,
        "elapsed_seconds": seconds,
        "clock_seconds": seconds,
        "probe": {"milliseconds": 600.0},
        "head": HEAD,
        **{key: ANSWER[key] for key in ("reply", "records", "tiers")},
        **changes,
    }


def test_every_cell_runs_once_in_a_mixed_order() -> None:
    assert len(CELLS) == len(set(CELLS)) == 45
    assert sorted(CELLS) == sorted(cell for cells in phone.GROUPS.values() for cell in cells)
    group = {cell: name for name, cells in phone.GROUPS.items() for cell in cells}
    for third in range(3):
        assert len({group[cell] for cell in CELLS[third * 15 : third * 15 + 15]}) == 3


def test_other_managers_hold_the_squad_their_last_week_shows() -> None:
    def picks(entry: int, chip: str | None = None) -> dict[str, Any]:
        return {
            "active_chip": chip,
            "entry_history": {"bank": 12, "value": 1043},
            "picks": [
                {"element": entry + n, "is_captain": n == 3, "is_vice_captain": n == 4}
                for n in range(15)
            ],
        }

    documents = {entry: picks(entry) for entry in range(100, 120)}
    codes = {element: element + 9000 for element in range(100, 140)}
    first = phone.other_managers(documents, codes)
    assert [manager.entry_id for manager in first] == sorted(documents, key=phone.drawn)[:15]
    one = first[0]
    assert one.squad[3] == one.captain and one.squad[4] == one.vice_captain
    assert one.squad[0] == one.entry_id + 9000
    assert (one.bank_tenths, one.squad_sell_value_tenths, one.free_transfers) == (12, 1031, 1)
    # A free hit's squad is not the one the manager holds the week after.
    documents[one.entry_id] = picks(one.entry_id, "freehit")
    assert one.entry_id not in {m.entry_id for m in phone.other_managers(documents, codes)}


def test_a_reference_needs_both_models_and_the_service_to_agree() -> None:
    plain, rows = ANSWER | {"uniqueness": {"verdict": "UNIQUE"}}, ANSWER
    reference, problem = phone.reference_of(plain, rows, None)
    assert problem is None and reference is not None and reference["unique"]
    assert phone.reference_of(None, rows, None) == (None, "no complete reference")
    unproved = {**rows, "records": [{"status": "TimeLimit"}] * 4}
    assert phone.reference_of(plain, unproved, None)[1] == "no complete reference"
    other = {**rows, "tiers": {**rows["tiers"], "captain": -1}}
    assert "rows" in (phone.reference_of(plain, other, None)[1] or "")
    service = {
        "status": "OPTIMAL",
        "tiebreak_completed": True,
        "four": [0, 0, 0, 0],
        "plan_sha256": "other",
    }
    assert "service" in (phone.reference_of(plain, rows, service)[1] or "")


def test_the_phone_agrees_only_when_every_cell_passes() -> None:
    attempts = [attempt(cell) for cell in CELLS]
    agreed = phone.reading(PREPARED, attempts)
    assert agreed["outcome"] == "agrees"
    assert all(group["passes"] == 15 for group in agreed["groups"].values())
    assert agreed["kernel"]["median_ms"] == 600.0
    assert phone.reading(PREPARED, attempts[:-1])["outcome"] == "not determined"
    slow = [*attempts[:-1], attempt(CELLS[-1], seconds=60.0)]
    assert phone.reading(PREPARED, slow)["outcome"] == "disagrees"
    # A failure stands whatever else is missing.
    assert phone.reading(PREPARED, slow[1:])["outcome"] == "disagrees"


@pytest.mark.parametrize(
    ("changes", "fault"),
    [
        ({"elapsed_seconds": 59.9, "clock_seconds": 60.4}, "not under 60 seconds"),
        ({"reply": {"kind": "timeout"}, "records": None}, "not proved"),
        ({"reply": {"kind": "error"}, "records": None}, "not proved"),
        ({"tiers": {"objective_scaled": 1, "captain": 1, "starter": 1, "squad": 1}}, "another"),
    ],
)
def test_what_fails_a_run(changes: dict[str, Any], fault: str) -> None:
    found = phone.faults(attempt(DESKTOP, **changes), REFERENCES[DESKTOP])
    assert len(found) == 1 and fault in found[0]


def test_void_and_lost_attempts_decide_nothing_and_are_reported() -> None:
    cell = CELLS[0]
    lost = {"cell": cell, "attempt": 0, "started_at": "2026-12-16T09:00:00Z"}
    hidden = attempt(cell, 1, seconds=90.0, void="hidden")
    rest = [attempt(other) for other in CELLS[1:]]
    read = phone.reading(PREPARED, [attempt(cell, 2), hidden, lost, *rest])
    assert read["outcome"] == "agrees"
    assert read["cells"][cell]["set_aside"] == ["lost", "hidden"]
    assert phone.reading(PREPARED, [lost, hidden, *rest])["outcome"] == "not determined"
    # The first attempt that counts settles the cell; a later one cannot replace it.
    twice = [attempt(cell, 0, seconds=70.0), attempt(cell, 1), *rest]
    assert phone.reading(PREPARED, twice)["cells"][cell]["verdict"] == "fail"


def test_attempts_of_another_page_are_refused() -> None:
    with pytest.raises(ValueError, match="another page"):
        phone.reading(PREPARED, [attempt(CELLS[0], head="b" * 40)])
