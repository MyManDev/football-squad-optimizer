"""Restart-safe run admission; this lock is always acquired before the queue lock.

Reservations are published before queue intent. A crash may waste capacity, but cannot
grant another attempt. Run metadata never changes the immutable answer or spec key.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from squadopt.contracts.llmopt_run import job_capacity
from squadopt.optimization.work_budget import WorkBudget, WorkBudgetExhausted
from squadopt.platform.backend.run_admission import CANCEL_TTL_SECONDS as CANCEL_TTL_SECONDS
from squadopt.platform.backend.run_admission import MAX_CANCELLED_IDS as MAX_CANCELLED_IDS
from squadopt.platform.backend.run_admission import (
    FileRunAdmissionStore,
    _bundle_receipt,
    _close_grant,
    _spent,
)
from squadopt.platform.backend.run_admission import (
    RunAdmissionError as RunAdmissionError,
)
from squadopt.platform.backend.run_admission import RunTransaction as RunTransaction


class BundleWorkJournal:
    """Persist each solver grant before the current queue attempt may use it."""

    def __init__(self, store: FileRunStore, job_id: str, attempt: int) -> None:
        self.store = store
        self.job_id = job_id
        self.attempt = attempt

    @contextmanager
    def _update(self) -> Iterator[tuple[dict[str, Any], float]]:
        with self.store.transaction() as tx:
            job = tx.state["jobs"][self.job_id]
            receipt = job["receipt"]
            if receipt["attempt"] != self.attempt or receipt.get("finished"):
                raise WorkBudgetExhausted("This attempt no longer owns the planning work.")
            yield receipt, float(job["limit"])
            self.store._save(tx.state)

    def begin_cp(self, requested: float) -> float:
        with self._update() as (receipt, limit):
            remaining = limit - _spent(receipt)
            grant = min(requested, remaining)
            single = limit / 3
            if grant > single:
                grant = min(grant, max(single, remaining - single / 4))
            if grant <= 0 or receipt["pending"] != 0:
                raise WorkBudgetExhausted("No further planning work can start.")
            receipt["pending"] = grant
            receipt["calls"] += 1
            return grant

    def finish_cp(self, used: float) -> None:
        with self._update() as (receipt, _):
            if receipt["pending"] <= 0 or not math.isfinite(used) or used < 0:
                raise WorkBudgetExhausted("The planning work cannot be confirmed.")
            receipt["cp_used"] += used
            receipt["pending"] = 0.0

    def abandon_cp(self) -> float:
        with self._update() as (receipt, _):
            grant = float(receipt["pending"])
            receipt["unconfirmed"] += grant
            receipt["pending"] = 0.0
            return grant

    def reserve_native(self, units: int) -> None:
        with self._update() as (receipt, limit):
            if receipt["pending"] or units > limit - _spent(receipt):
                raise WorkBudgetExhausted("The native solve cannot fit the admitted work.")
            receipt["native_reserved"] += units
            receipt["calls"] += 1


class FileRunStore(FileRunAdmissionStore):
    def allocation(self, job_id: str, *, attempt: int = 1) -> WorkBudget | None:
        with self.transaction() as tx:
            job = tx.state["jobs"].get(job_id)
            if job is None:
                return None
            if job["limit"] in (63, 366):
                receipt = job["receipt"]
                if (
                    attempt > 1
                    and not job["legacy_consumer"]
                    and all(tx.state["runs"][owner]["closed"] for owner in job["runs"])
                ):
                    if (
                        isinstance(receipt, dict)
                        and "attempt" in receipt
                        and attempt > receipt["attempt"]
                    ):
                        _close_grant(receipt)
                        receipt["attempt"] = attempt
                        self._save(tx.state)
                    raise RunAdmissionError("RUN_CANCELLED", "This planning run has ended.")
                if receipt is None:
                    receipt = job["receipt"] = _bundle_receipt(attempt)
                elif (
                    "attempt" not in receipt
                    or attempt <= receipt["attempt"]
                    or "charged" in receipt
                ):
                    raise RunAdmissionError("RUN_BUDGET_EXHAUSTED", "The admitted work was used.")
                else:
                    _close_grant(receipt)
                    receipt.update(attempt=attempt, pending=0.0, finished=False)
                self._save(tx.state)
                return WorkBudget(
                    max(0.0, job["limit"] - _spent(receipt)),
                    journal=BundleWorkJournal(self, job_id, attempt),
                )
            # Retries cannot reset work: previous execution was charged its entire limit.
            if job["receipt"] is not None:
                raise RunAdmissionError("RUN_BUDGET_EXHAUSTED", "The admitted work was used.")
            job["receipt"] = {"started": True}
            self._save(tx.state)
            return WorkBudget(float(job["limit"]))

    def finish(
        self, job_id: str, budget: WorkBudget, *, rollback_answer: bytes | None = None
    ) -> None:
        with self.transaction() as tx:
            job = tx.state["jobs"][job_id]
            if isinstance(budget.journal, BundleWorkJournal):
                receipt = job["receipt"]
                if receipt["attempt"] != budget.journal.attempt or receipt["finished"]:
                    return
                _close_grant(receipt)
            else:
                job["receipt"] = {
                    "cp_used": budget.cp_used,
                    "native_reserved": budget.native_reserved,
                    "calls": budget.calls,
                }
                if rollback_answer is not None and job["limit"] == job_capacity(3):
                    job["receipt"]["answer_sha256"] = hashlib.sha256(rollback_answer).hexdigest()
            self._save(tx.state)
