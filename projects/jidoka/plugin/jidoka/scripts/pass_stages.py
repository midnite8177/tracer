"""The stages of a finished epic's pass, in their order, and the report modes that settle them.

The order is test cleanup, tidy, the review's fix, review, the merge worker of a validation whose merge of main
conflicts, which `report-merge` settles, validation, and the run of the holdouts that validation leaves waiting.
The scheduler asks this module to take the epic through its pass and which stage a `report-*` mode settles, and it
prints what the module returns and what a mode's `settle` returns. A stage's own work around its settling sits behind
its mode's `settle`, so the scheduler reads no stage by name.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cleanup
import holdouts_run
import pass_support
import review
import tidy
import tidy_trial
import validation_merge
from epic_reader import Epic
from epics import awaits_holdouts, state_of
from recorded_validation import RecordedValidation
from settings_reader import Settings


class Settled(Protocol):
    """What a settled stage returns: the fields the scheduler prints under the stage's key."""

    def fields(self) -> dict: ...


@dataclass(frozen=True)
class ReportMode:
    """A `report-*` mode: the key its settled fields print under, the name its workers' ledger rows carry as their
    stage, its help, the call that settles the stage, and the call that counts a run that ended failed or cut off,
    given the epic, the ending, the worker's why and the main tree, and true when it parked the epic. A stage whose
    ended runs are not counted has none, and takes no `--why`."""
    key: str
    stage: str
    help: str
    settle: Callable[[str, str, dict, Path, Path], Settled]
    count_ended_run: Callable[[str, str, str | None, Path], bool] | None


HOLDOUTS_STAGE = "holdouts"


def count_ended_holdouts_run(epic: str, ended: str, why: str | None, main_tree: Path) -> bool:
    return holdouts_run.count_failed_run(epic, ended, why or f"the validation worker ended {ended} with no reason",
                                         main_tree)


REPORT_MODES = {
    "report-cleanup": ReportMode("cleanup", cleanup.ACTION,
                                 "take the test cleanup worker's report, and print the next moves", cleanup.settle,
                                 None),
    "report-tidy": ReportMode("tidy", tidy.ACTION,
                              "take the word of every tidy batch's worker that it is done, and print the next moves",
                              tidy_trial.settle, None),
    "report-review": ReportMode("review", review.REVIEW_ACTION,
                                "take the reports of the review's lanes, and print the next moves", review.settle,
                                None),
    "report-fix": ReportMode("fix", review.FIX_ACTION,
                             "take the fix worker's word that it is done, and print the next moves",
                             review.settle_fix, None),
    "report-holdouts": ReportMode("validation", HOLDOUTS_STAGE,
                                  "take the validation worker's report on the epic's holdouts, and print the next "
                                  "moves", holdouts_run.settle_holdouts, count_ended_holdouts_run),
    "report-merge": ReportMode("merge", validation_merge.STAGE,
                               "take the report of the merge worker that merges main into the epic branch for "
                               "validation, and print the next moves", validation_merge.settle,
                               validation_merge.count_ended_run),
}


@dataclass(frozen=True)
class PassRun:
    """What a finished epic's pass did in one call. It holds the actions of the stage the epic still owes, or else the
    validation it ran and the run of the holdouts that validation left waiting."""
    actions: list[dict]
    validated: holdouts_run.ValidationResult | None

    @property
    def holdouts(self) -> holdouts_run.HoldoutsToRun | None:
        return self.validated.to_run if self.validated is not None else None


def run_pass(epic: Epic, settings: Settings, home: Path, main_tree: Path) -> PassRun:
    """Takes a finished epic through its pass in order. It runs the first stage the epic still owes, and when it owes
    none, its validation, which reads the epic's recorded validation once and runs the merge worker's stage, the gate or
    the suite by it."""
    actions = pass_stage_actions(epic, settings, home, main_tree)
    if actions:
        return PassRun(actions, None)
    passed = passed_validation(epic, main_tree)
    merging = validation_to_run(epic, passed, home, main_tree)
    if merging is not None:
        return PassRun(merging, None)
    return PassRun([], holdouts_run.validate(epic.id, epic.branch, passed, settings, home, main_tree))


def holdouts_owed(epic: Epic, home: Path, main_tree: Path) -> holdouts_run.HoldoutsToRun | None:
    """The run of the holdouts that an epic waits on, when no human label holds it; None when it waits on none. This
    is the run a restarted manager hands out again."""
    state = state_of(epic.shown)
    if state.labeled_for_human or not state.awaiting_holdouts:
        return None
    return holdouts_run.holdouts_to_run(epic.id, epic.shown, home, main_tree)


@dataclass(frozen=True)
class PassStep:
    """A stage's place in the pass: what it owes, asked without cutting a worktree, as the names of the stages that may
    start at it (empty when it owes none), and what it runs, the actions of the stage that starts at it, or None when
    it owes none."""
    owed: Callable[[Epic, Settings, Path], list[str]]
    to_run: Callable[[Epic, Settings, Path, Path], list[dict] | None]


def cleanup_owed(epic: Epic, settings: Settings, main_tree: Path) -> list[str]:
    owes = pass_support.owed(cleanup.STAGE, epic.id, epic.shown, epic.branch, settings, main_tree) is not None
    return [cleanup.ACTION] if owes else []


def cleanup_to_run(epic: Epic, settings: Settings, home: Path, main_tree: Path) -> list[dict] | None:
    cleaned = cleanup.to_run(epic.id, epic.shown, epic.branch, settings, home, main_tree)
    return [cleaned.fields()] if cleaned is not None else None


def tidy_owed(epic: Epic, settings: Settings, main_tree: Path) -> list[str]:
    return [tidy.ACTION] if tidy_trial.owes_a_tidy(epic.id, epic.shown, epic.branch, settings, main_tree) else []


def tidy_to_run(epic: Epic, settings: Settings, home: Path, main_tree: Path) -> list[dict] | None:
    tidied = tidy_trial.to_run(epic.id, epic.shown, epic.branch, settings, home, main_tree)
    return tidied.actions() if tidied is not None else None


def fix_owed(epic: Epic, settings: Settings, main_tree: Path) -> list[str]:
    owes = review.fix_owed(epic.id, epic.shown, epic.branch, settings, main_tree) is not None
    return [review.FIX_ACTION] if owes else []


def fix_to_run(epic: Epic, settings: Settings, home: Path, main_tree: Path) -> list[dict] | None:
    fixing = review.fix_to_run(epic.id, epic.shown, epic.branch, settings, home, main_tree)
    return [fixing.fields()] if fixing is not None else None


def review_owed(epic: Epic, settings: Settings, main_tree: Path) -> list[str]:
    reviewing = review.review_owed(epic.id, epic.shown, epic.branch, settings, main_tree)
    return [review.lane_stage(lane) for lane in reviewing.lanes] if reviewing is not None else []


def review_to_run(epic: Epic, settings: Settings, home: Path, main_tree: Path) -> list[dict] | None:
    reviewing = review.to_run(epic.id, epic.shown, epic.branch, settings, home, main_tree)
    return reviewing.actions() if reviewing is not None else None


def validation_owed(epic: Epic, passed: RecordedValidation | None) -> list[str]:
    """The workers validation may hand out. The merge worker is owed when the epic records one, and the validation
    worker when it records its holdouts as pending. Before either is recorded only a merge of main tells which comes,
    so both are named. An epic with a validation passed on the epic branch's head is owed none."""
    if passed is not None:
        return []
    if validation_merge.owes_merge(epic.shown):
        return [validation_merge.STAGE]
    if awaits_holdouts(epic.shown):
        return [holdouts_run.ACTION]
    return [validation_merge.STAGE, holdouts_run.ACTION]


def validation_to_run(epic: Epic, passed: RecordedValidation | None, home: Path,
                      main_tree: Path) -> list[dict] | None:
    """The merge worker's action when validation owes one, and None when it owes none, as for an epic with a
    validation passed on the epic branch's head."""
    if passed is not None:
        return None
    merging = validation_merge.to_run(epic.id, epic.shown, epic.branch, home, main_tree)
    return [merging.fields()] if merging is not None else None


def passed_validation(epic: Epic, main_tree: Path) -> RecordedValidation | None:
    """The validation the epic records as passed on its epic branch's head, read once for the call that asks. The
    stages of validation branch on this one value."""
    return holdouts_run.passed_on_the_head(epic.shown, epic.branch, main_tree)


PASS_STEPS = (
    PassStep(cleanup_owed, cleanup_to_run),
    PassStep(tidy_owed, tidy_to_run),
    PassStep(fix_owed, fix_to_run),
    PassStep(review_owed, review_to_run),
)
"""The stages of the pass before validation in their order, written once for what the pass owes and what it runs. A fix
owed comes before a review, so the fix of one review is never reviewed as the next one's diff."""


def stages_owed(epic: Epic, settings: Settings, main_tree: Path) -> list[str]:
    """The names of the stages the next call of the pass may start, cutting no worktree: those of the first step in
    PASS_STEPS that owes any, else validation's. Validation owes some whenever no step before it does. The scheduler
    asks for them to check the reserves before the stage's worktree is cut."""
    for step in PASS_STEPS:
        owed = step.owed(epic, settings, main_tree)
        if owed:
            return owed
    return validation_owed(epic, passed_validation(epic, main_tree))


def pass_stage_actions(epic: Epic, settings: Settings, home: Path, main_tree: Path) -> list[dict]:
    """The actions of the first step in PASS_STEPS that a finished epic still owes; empty when only validation is
    left."""
    for step in PASS_STEPS:
        actions = step.to_run(epic, settings, home, main_tree)
        if actions is not None:
            return actions
    return []
