"""The budget that handoff proposes for an epic, from the number of its tasks.

handoff.py imports it; the scheduler does not. The proposal is the dollars for each task, at list price, times the
epic's tasks, rounded up to a whole dollar. The dollars for each task are what the repo's epics spent for each task
in the ledger when it holds enough tasks to say, else a fixed figure. The human may change the proposal at handoff.
"""
from __future__ import annotations

import math
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

import ledger

FIXED_DOLLARS_PER_TASK = 15
MIN_LEDGER_TASKS = 5
FROM_LEDGER = "ledger"
FIXED = "fixed"


@dataclass(frozen=True)
class BudgetProposal:
    """A proposed budget, the dollars for each task and the task count it came from, and its basis: FROM_LEDGER when
    the repo's ledger priced the dollars for each task, FIXED when the fixed figure did."""
    dollars: int
    per_task: float
    tasks: int
    basis: str

    def fields(self) -> dict:
        return {"proposed": self.dollars, "per_task": self.per_task, "tasks": self.tasks, "basis": self.basis}


def per_task_of(home: Path, main_tree: Path) -> tuple[float, str]:
    """The dollars for each task, and where they come from. A ledger that cannot be read is a line on stderr and gives
    the fixed figure."""
    try:
        history = ledger.history_of(home, main_tree)
    except (sqlite3.Error, OSError) as error:
        print(f"budget_proposal: the ledger could not be read, so the fixed figure stands: {error}", file=sys.stderr)
        return float(FIXED_DOLLARS_PER_TASK), FIXED
    if history.tasks >= MIN_LEDGER_TASKS and history.dollars > 0:
        return round(history.dollars / history.tasks, 2), FROM_LEDGER
    return float(FIXED_DOLLARS_PER_TASK), FIXED


def propose(tasks: int, home: Path, main_tree: Path) -> BudgetProposal:
    """The budget for an epic of this many tasks in the repo whose main worktree this is."""
    per_task, basis = per_task_of(home, main_tree)
    return BudgetProposal(max(1, math.ceil(per_task * tasks)), per_task, tasks, basis)
