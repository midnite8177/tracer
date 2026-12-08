"""The run of an epic's holdouts, which follows a green full suite, and the settling of its report.

The scheduler calls `validate` to validate an epic. When the epic holds holdouts and its suite is green, `validate`
sets `validation.holdouts` and `validation.result` to pending, and the epic is not at the gate. Only this module
writes the pending state and the result of the holdouts. The validation worktree stays, and the scheduler hands the
run of the holdouts to a worker of the validation agent type, which makes it against the app built from that
worktree. The worker lists, in
`.scratch/holdouts-report.json` of the worktree, one entry for every holdout, numbered from 1 in the order
`holdouts.py read` prints them: {"holdout", "verdict" (pass or fail), "saw"}. `saw` says what a user saw, never the
holdout's scenario or steps, and a report whose `saw` holds a scenario is refused.

A report with every holdout green goes to the gate as validation.py does. The worktree and the report stay until the
gate is written, so a write that fails leaves them. An epic that records a validation passed on the epic branch's
current head, with main already in it, goes to the gate on the next call and runs no stage of validation; a validation
on an older head, or one that main has moved past, runs again. A red holdout files one task in the epic,
for each one, with what a user saw, the track simple and the area of the holdout's app, and the epic stays out of
the gate for the next pass. A report that is missing or unusable refuses the call and writes nothing.

A run that ends failed or cut off counts toward the try cap of caps.TRY_CAP, in `validation.tries`. Each count
comments on the epic. At the cap the epic parks with the human label, and the count starts again, so a human who
takes the label off gives the worker a new set of tries.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

import acceptance
import caps
import holdouts
import park
import pass_ledger
import recorded_validation
import spec_time_limit
import validation
import validation_merge
from commands import (HUMAN_LABEL, NONE_YET, SCRATCH_FOLDER, MetadataChange, comment_from_file, env_as_factory,
                      metadata_of, read_bead, run, set_metadata, unset_metadata)
from epic_task import NewTask, file_task
from epics import HOLDOUTS_PENDING_KEY, PENDING, awaits_holdouts
from lap_record import SIMPLE_TRACK
from pass_support import MAIN_BRANCH, count_of, park_epic, worktree_at
from report_text import shortened_title
from recorded_validation import RUNS_KEY, VALIDATED_HEAD_KEY, RecordedValidation, validated_head
from settings_reader import Settings
from validation import FAIL, PASS, ValidationError
from worktrees import remove_worktree

ACTION = "holdouts"
TRIES_KEY = "validation.tries"
HOLDOUTS_REPORT = "holdouts-report.json"
WAITING_HEADLINE = "Validation passed the full suite, and its holdouts run next."


@dataclass(frozen=True)
class HoldoutsToRun:
    """The run of an epic's holdouts that a validation worker makes: the commit it tests, the worktree that holds
    that commit, and how many holdouts the epic has."""
    epic: str
    head: str
    worktree: Path
    count: int

    @property
    def report(self) -> Path:
        return self.worktree / SCRATCH_FOLDER / HOLDOUTS_REPORT

    def fields(self) -> dict:
        return {"action": ACTION, "epic": self.epic, "head": self.head, "worktree": str(self.worktree),
                "scratch": str(self.report.parent), "report": str(self.report), "holdouts": self.count}


@dataclass(frozen=True)
class Verdict:
    """What the validation worker reported of one holdout: whether it passed, and what a user saw when it did not."""
    holdout: holdouts.Holdout
    passed: bool
    saw: str


@dataclass(frozen=True)
class ValidationResult:
    """What validating an epic left, as the scheduler prints it: the validation the epic records, the tasks filed, and
    the run of the holdouts when one is owed. The result is fail when the suite, a spec or a holdout ended red,
    pending while the run of the holdouts is owed, and pass otherwise."""
    recorded: RecordedValidation
    filed: list[str]
    to_run: HoldoutsToRun | None

    @property
    def result(self) -> str:
        return self.recorded.result

    def fields(self) -> dict:
        return self.recorded.fields(self.filed)


def passed_on_the_head(shown: dict, branch: str, main_tree: Path) -> RecordedValidation | None:
    """The validation the epic records as passed on the epic branch's current head, which still holds everything main
    holds, so that nothing validation checks has changed; None when it records none. An epic whose gate could not be
    written after its validation passed is in this state."""
    metadata = metadata_of(shown)
    recorded = recorded_validation.read(metadata)
    if recorded is None or recorded.result != PASS or acceptance.moved_since_validation(metadata, branch, main_tree):
        return None
    return recorded


def reach_the_gate_after_a_pass(epic: str, branch: str, recorded: RecordedValidation, settings: Settings,
                                main_tree: Path) -> ValidationResult:
    """Writes the gate of an epic whose validation passed, runs no validation stage, and removes the validation
    worktree that the failed write left."""
    validation.reach_the_gate(epic, branch, recorded, list(settings.hand_run()), main_tree)
    remove_worktree(validation_merge.worktree_of(epic, main_tree), main_tree)
    return ValidationResult(recorded, [], None)


def validate(epic: str, branch: str, passed: RecordedValidation | None, settings: Settings, home: Path,
             main_tree: Path) -> ValidationResult:
    """Validates the epic. An epic with holdouts whose suite is green keeps its worktree, does not reach the gate and
    waits for its holdouts to run; any other epic is settled as validation settles it. An epic whose caller found a
    validation passed on the epic branch's current head, as `passed_on_the_head` finds it, goes to the gate instead."""
    if passed is not None:
        return reach_the_gate_after_a_pass(epic, branch, passed, settings, main_tree)
    listed = holdouts.read(epic, main_tree)
    suite = validation.run_suite(epic, branch, settings, home, main_tree, bool(listed))
    if suite.kept is None:
        settled = validation.settle(epic, branch, suite, main_tree)
        return ValidationResult(settled.recorded(settled.result), settled.filed, None)
    validated = suite.validated
    recorded = validated.recorded(PENDING)
    validation.record(epic, recorded, WAITING_HEADLINE, MetadataChange({HOLDOUTS_PENDING_KEY: PENDING}, ()), main_tree)
    spec_time_limit.file_design_findings(epic, validated.slow, main_tree)
    return ValidationResult(recorded, [], HoldoutsToRun(epic, validated.head, suite.kept, len(listed)))


def holdouts_to_run(epic: str, shown: dict, home: Path, main_tree: Path) -> HoldoutsToRun:
    """The run of the epic's holdouts that its validation waits on, in a worktree cut again from the validated
    head when the folder is gone."""
    head = validated_head(metadata_of(shown))
    path = validation_merge.worktree_of(epic, main_tree)
    if not head:
        raise ValidationError(f"{epic} waits on its holdouts but records no {VALIDATED_HEAD_KEY} to test. Run its "
                              "validation again by taking the validation metadata off the epic")
    worktree_at(path, head, home, main_tree)
    return HoldoutsToRun(epic, head, path, len(holdouts.of_epic(shown)))


def verdicts_of(report: Path, listed: list[holdouts.Holdout]) -> list[Verdict]:
    """Reads the worker's report, which must give every holdout one verdict and never quote a scenario."""
    try:
        entries = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValidationError(f"the holdouts report {report} cannot be read: {error}. The validation worker writes "
                              "it before it ends") from error
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise ValidationError(f"the holdouts report {report} is not a JSON list of objects")
    numbers = [entry.get("holdout") for entry in entries]
    for number in range(1, len(listed) + 1):
        if numbers.count(number) != 1:
            raise ValidationError(f"the holdouts report {report} must give holdout {number} of {len(listed)} one "
                                  f"verdict, and gives it {numbers.count(number)}")
    if len(entries) != len(listed):
        raise ValidationError(f"the holdouts report {report} holds {len(entries)} verdicts for {len(listed)} holdouts")
    verdicts = []
    for entry in sorted(entries, key=lambda entry: entry["holdout"]):
        holdout = listed[entry["holdout"] - 1]
        saw = str(entry.get("saw") or "").strip()
        if entry.get("verdict") not in (PASS, FAIL):
            raise ValidationError(f"holdout {entry['holdout']} has the verdict {entry.get('verdict')!r} in {report}, "
                                  f"and a verdict is {PASS} or {FAIL}")
        if entry["verdict"] == FAIL and not saw:
            raise ValidationError(f"holdout {entry['holdout']} failed in {report} with no word on what a user saw")
        if any(each.scenario.strip() in saw for each in listed):
            raise ValidationError(f"the saw of holdout {entry['holdout']} in {report} holds the text of a scenario. "
                                  "Say what a user saw, never the steps")
        verdicts.append(Verdict(holdout, entry["verdict"] == PASS, saw))
    return verdicts


def holdout_description(app: str, way_in: str, saw: str) -> str:
    return "\n".join(["## What", "",
                      f"A user of the {app} app, reaching it through {way_in}, saw this on the epic branch after "
                      f"validation merged {MAIN_BRANCH} into it:", "", saw, "", "## Demo", "",
                      f"A user of the {app} app no longer sees this, and sees what the epic's spec says instead.", "",
                      "## Seams", "", f"The {app} app, reached as a user reaches it, through {way_in}."])


def holdout_title(app: str, saw: str) -> str:
    return f"Fix what a user of {app} saw: {shortened_title(saw.splitlines()[0])}"


def file_holdout_failure(epic: str, verdict: Verdict, settings: Settings, main_tree: Path) -> str:
    """Files the task that says what a user saw, with neither the holdout's scenario nor its steps."""
    app = verdict.holdout.app
    known = settings.find_app(app)
    way_in = known.way_in if known is not None and known.way_in else "its way in"
    task = NewTask(holdout_title(app, verdict.saw), holdout_description(app, way_in, verdict.saw), app, SIMPLE_TRACK)
    return file_task(epic, task, None, env_as_factory(), main_tree)


def count_failed_run(epic: str, ended: str, why: str, main_tree: Path) -> bool:
    """Counts a run of the holdouts that ended failed or cut off, and parks the epic at the try cap.

    The park comment carries the worker's why. The count starts again at the park, so a human who takes the label off
    gives the worker a new set of tries. Returns True when it parked the epic.
    """
    shown = read_bead(epic, main_tree)
    if not awaits_holdouts(shown):
        raise ValidationError(f"{epic} waits on no run of its holdouts, so nothing was written")
    tries = count_of(shown, TRIES_KEY) + 1
    return caps.count_against_cap(
        epic, tries, caps.TRY_CAP,
        lambda: park_epic(epic, f"{park.PARKED_PREFIX}the try cap of {caps.TRY_CAP} is reached: the holdouts run "
                                f"{ended} {tries} of {caps.TRY_CAP} times, the last time because {why}. Take the "
                                f"{HUMAN_LABEL} label off the epic to run it again.", {TRIES_KEY: str(NONE_YET)},
                          main_tree),
        f"Holdouts run {tries} of {caps.TRY_CAP} {ended}: {why}. The worker starts again.",
        set_metadata((TRIES_KEY, tries)), main_tree)


def settle_holdouts(epic: str, branch: str, settings: Settings, home: Path, main_tree: Path) -> ValidationResult:
    """Takes the validation worker's report on the epic's holdouts: the gate when all are green, and one task in
    the epic for each red one."""
    shown = read_bead(epic, main_tree)
    if not awaits_holdouts(shown):
        raise ValidationError(f"{epic} waits on no run of its holdouts, so nothing was written")
    hand_run = list(settings.hand_run())
    to_run = holdouts_to_run(epic, shown, home, main_tree)
    verdicts = verdicts_of(to_run.report, holdouts.of_epic(shown))
    red = [verdict for verdict in verdicts if not verdict.passed]
    filed = [file_holdout_failure(epic, verdict, settings, main_tree) for verdict in red]
    recorded = recorded_validation.read(metadata_of(shown))
    if recorded is None:
        raise ValidationError(f"{epic} waits on its holdouts but records no {RUNS_KEY} of its validation. Run its "
                              "validation again by taking the validation metadata off the epic")
    settled = ValidationResult(replace(recorded, result=FAIL if red else PASS), filed, None)
    env = env_as_factory()
    comment_from_file(epic, f"Holdouts: {len(verdicts) - len(red)} of {len(verdicts)} passed on {to_run.head}."
                      + (f" The red ones are filed as {', '.join(filed)}." if filed else ""), main_tree, env)
    run(["bd", "update", epic, *recorded_validation.result_metadata(settled.result),
         *unset_metadata(HOLDOUTS_PENDING_KEY, TRIES_KEY)], main_tree, env)
    if red:
        pass_ledger.end_pass(epic, main_tree)
    else:
        validation.reach_the_gate(epic, branch, settled.recorded, hand_run, main_tree)
    remove_worktree(to_run.worktree, main_tree)
    return settled
