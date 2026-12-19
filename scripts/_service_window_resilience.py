"""Run the timed producer and retain a refusal from the service's own safety clock."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from scripts import measure_service_window_speed as producer

from squadopt.application import advice
from squadopt.optimization import SolverWallTimeLimit

WALL_REFUSAL = "NO_PLAN_WALL_LIMIT"


def main() -> None:
    solve = advice.solve_window_plan
    identity = producer.identity

    def observed_solve(*args: Any, **kwargs: Any) -> Any:
        try:
            return solve(*args, **kwargs)
        except SolverWallTimeLimit:
            return SimpleNamespace(
                solver_status=SimpleNamespace(value=WALL_REFUSAL), diagnostics={}, weeks=()
            )

    def observed_identity(plan: Any, horizon: Any, trace: producer.Trace) -> dict[str, Any]:
        if plan.solver_status.value != WALL_REFUSAL:
            return identity(plan, horizon, trace)
        return {
            "status": WALL_REFUSAL,
            "objective": None,
            "objective_integer": None,
            "tie_rank_sums": None,
            "tiebreak_completed": False,
            "tiebreak_status": None,
            "weeks": [],
        }

    with (
        patch.object(advice, "solve_window_plan", observed_solve),
        patch.object(producer, "identity", observed_identity),
    ):
        producer.main()


if __name__ == "__main__":
    main()
