"""Member request grammar and the overlap bands admitted by the plain planner."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from squadopt.contracts.advice_options import MEMBER_WINDOWS
from squadopt.contracts.advice_options import PREDICTION_MODELS as PREDICTION_MODELS


class EntryError(ValueError):
    """An entry record could not be used."""


CHIP_NAMES: Final = ("wildcard", "freehit", "bboost", "3xc")

STRATEGY_BANDS: Mapping[str, tuple[int | None, int | None]] = MappingProxyType(
    {
        "saf-puan": (None, None),
        "ortak-koru": (9, None),
        "fark-yarat": (None, 5),
    }
)


COMPUTED_MODE = "saf-puan"


COMPUTED_WINDOW = 1


TOP100_WEIGHTS: tuple[int, ...] = (0, 5, 10, 20, 30, 40, 50)


AUTOMATIC_CHIP = "auto"


@dataclass(frozen=True, slots=True)
class AdviceCapability:
    windows: tuple[int, ...]
    requires_rival: bool
    #: The windows a Top 100 setting may be asked at, and the ones the manager's word may.
    #: Empty means the switch is not offered for this strategy on this path.
    top100_windows: tuple[int, ...] = ()
    managers_word_windows: tuple[int, ...] = ()
    chip_windows: tuple[int, ...] = ()


def _rival_strategies() -> tuple[str, ...]:
    return tuple(
        slug
        for slug, (floor, ceiling) in STRATEGY_BANDS.items()
        if floor is not None or ceiling is not None
    )


def advice_capabilities() -> dict[str, AdviceCapability]:
    capabilities = {COMPUTED_MODE: AdviceCapability(MEMBER_WINDOWS, False)}
    for slug in _rival_strategies():
        capabilities[slug] = AdviceCapability((COMPUTED_WINDOW,), True)
    return capabilities


def menu_capabilities() -> dict[str, AdviceCapability]:
    """Everything the member menu offers, which is what the batch publishes.

    A switch is one more tuple of windows on the capability; a further one (a chip, say)
    is added here the same way and validated in ``validate_advice_selection``.
    """

    capabilities = {
        COMPUTED_MODE: AdviceCapability(
            MEMBER_WINDOWS,
            False,
            top100_windows=MEMBER_WINDOWS,
            managers_word_windows=(COMPUTED_WINDOW,),
            chip_windows=MEMBER_WINDOWS,
        )
    }
    for slug in _rival_strategies():
        capabilities[slug] = AdviceCapability(MEMBER_WINDOWS, True, top100_windows=MEMBER_WINDOWS)
    return capabilities


def validate_advice_selection(
    *,
    strategy: str,
    window: int,
    entry_id: int,
    rival_entry_id: int | None,
    capabilities: Mapping[str, AdviceCapability] | None = None,
    top100_weight: int = 0,
    managers_word: bool = False,
    chip: str | None = None,
) -> None:
    available = advice_capabilities() if capabilities is None else capabilities
    capability = available.get(strategy)
    if capability is None:
        raise EntryError(f"Strategy {strategy!r} is not computed on this path yet.")
    if isinstance(window, bool) or not isinstance(window, int) or window not in capability.windows:
        raise EntryError(f"Strategy {strategy!r} supports windows {capability.windows} only.")
    if capability.requires_rival and rival_entry_id is None:
        raise EntryError(f"Strategy {strategy!r} needs a rival: pass rival_entry_id.")
    if not capability.requires_rival and rival_entry_id is not None:
        raise EntryError(f"{strategy!r} is rival-free; ask for a rival strategy to name a rival.")
    if rival_entry_id is not None and rival_entry_id == entry_id:
        raise EntryError("A member cannot be their own rival.")
    if (
        isinstance(top100_weight, bool)
        or not isinstance(top100_weight, int)
        or top100_weight not in TOP100_WEIGHTS
    ):
        raise EntryError(
            f"The Top 100 influence must be one of {list(TOP100_WEIGHTS)}; got {top100_weight!r}."
        )
    if not isinstance(managers_word, bool):
        raise EntryError("managers_word must be true or false.")
    if top100_weight and window not in capability.top100_windows:
        raise EntryError(
            f"The Top 100 influence is not computed for {strategy!r} at window {window} "
            "on this path."
        )
    if managers_word and window not in capability.managers_word_windows:
        raise EntryError("The manager's word applies to the one-week pure-points plan only.")
    if chip is not None:
        if chip not in (*CHIP_NAMES, AUTOMATIC_CHIP):
            raise EntryError("Unknown chip choice.")
        if chip == AUTOMATIC_CHIP:
            raise EntryError(
                "The automatic chip strategy is not offered: it cannot yet value holding a "
                "chip past the window. Name a chip, or ask for none."
            )
        if window not in capability.chip_windows or managers_word:
            raise EntryError(
                "A chip requires a supported pure-points window with the manager's word off."
            )
