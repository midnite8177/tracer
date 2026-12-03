"""The budget that handoff proposes for an epic, from the number of its tasks.

handoff.py imports it; the scheduler does not. The proposal is the dollars for the epic's own stages, once, plus the
dollars for each task times the epic's tasks, at list price and rounded up to a whole dollar. The epic's own stages
(the test cleanup, the tidy, the review and the validation) cost about the same whatever the task count, and a lap
costs about the same for each task, so the two are priced apart. The manager's spend grows with the laps, so it is
priced for each task, with the laps. Each is what the repo's epics spent in the ledger when it holds enough to say,
else a fixed figure; the stage figure comes only from epics that reached a pass stage. The human may change the
proposal at handoff.
"""
from __future__ import annotations

import math
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

import ledger

FIXED_DOLLARS_PER_EPIC = 15
FIXED_DOLLARS_PER_TASK = 10
MIN_LEDGER_TASKS = 5
FLOAT_NOISE_PLACES = 6
FROM_LEDGER = "ledger"
FIXED = "fixed"
MIXED = "mixed"


@dataclass(frozen=True)
class Price:
    """The dollars for the epic's own stages and for each task, and where each came from: `stages_from_ledger` and
    `laps_from_ledger` are true when the repo's ledger priced that part, false when the fixed figure did."""
    per_epic: float
    per_task: float
    stages_from_ledger: bool
    laps_from_ledger: bool

    @property
    def basis(self) -> str:
        if self.stages_from_ledger and self.laps_from_ledger:
            return FROM_LEDGER
        if self.stages_from_ledger or self.laps_from_ledger:
            return MIXED
        return FIXED


@dataclass(frozen=True)
class BudgetProposal:
    """A proposed budget, the dollars for the epic and for each task and the task count they came from, and its
    basis: FROM_LEDGER when the repo's ledger priced both, FIXED when the fixed figures did, MIXED when each did one."""
    dollars: int
    per_epic: float
    per_task: float
    tasks: int
    basis: str

    def fields(self) -> dict:
        return {"proposed": self.dollars, "per_epic": self.per_epic, "per_task": self.per_task, "tasks": self.tasks,
                "basis": self.basis}


def price_of(home: Path, main_tree: Path) -> Price:
    """The dollars for the epic and for each task, and where they come from. A ledger that cannot be read is a line on
    stderr and gives the fixed figures."""
    fixed = Price(float(FIXED_DOLLARS_PER_EPIC), float(FIXED_DOLLARS_PER_TASK), False, False)
    try:
        history = ledger.history_of(home, main_tree)
    except (sqlite3.Error, OSError) as error:
        print(f"budget_proposal: the ledger could not be read, so the fixed figures stand: {error}", file=sys.stderr)
        return fixed
    enough = history.tasks >= MIN_LEDGER_TASKS
    task_dollars = history.lap_dollars + history.manager_dollars
    laps_priced = enough and task_dollars > 0
    stages_priced = enough and history.stages_epics > 0 and history.stages_dollars > 0
    return Price(round(history.stages_dollars / history.stages_epics, 2) if stages_priced else fixed.per_epic,
                 round(task_dollars / history.tasks, 2) if laps_priced else fixed.per_task,
                 stages_priced, laps_priced)


def propose(tasks: int, home: Path, main_tree: Path) -> BudgetProposal:
    """The budget for an epic of this many tasks in the repo whose main worktree this is."""
    price = price_of(home, main_tree)
    # A float sum a hair above a whole dollar would ceiling to the next one; rounding away that noise first stops it.
    dollars = max(1, math.ceil(round(price.per_epic + price.per_task * tasks, FLOAT_NOISE_PLACES)))
    return BudgetProposal(dollars, price.per_epic, price.per_task, tasks, price.basis)
