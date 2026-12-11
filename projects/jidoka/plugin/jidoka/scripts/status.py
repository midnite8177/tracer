#!/usr/bin/env python3
"""Shows the factory's state from any terminal: each epic it holds and each task's lap, stage, tries and time.

Run it from inside any checkout of the repo. It needs no host: it reads the beads through bd and the
heartbeat files in the jidoka home, and changes nothing. For each open epic with the `factory` label it prints
a heading with the epic's state (running, parked or at the acceptance gate), and for a running epic the age of
its heartbeat, as heartbeat.py writes it, or that there is none. It also says when the epic's brake is on, and while the epic's pause waits, its cause, the wait left and the
retries so far (JIDOKA_NOW stands in for the clock, as clock.py says). While a merge of the epic waits for the repo's
merge lock, a line names the bead or epic that holds the lock and how long it has held it, as merge_lock.py says. A
table follows with one row for each task of the epic:
  lap    the lap's number, or - for a task with no lap yet.
  stage  the lap's stage; merged for a closed task, and no lap yet for an open one with no lap.
  tries  the tries the lap has used against the cap of its stage, three for the build, two for the merge.
  time   for a lap at a stage with a wall clock, the minutes the stage has run, the clock, and the minutes
         left, or over when the clock has run out. The clock is the epic's wall_clocks rule for the stage,
         else the fixed one.
After the epics it lists the slots the machine's running epics hold, as slots.py records them, one line for each with
the slot, the epic and the task that hold it. Those are the epics of every repo whose heartbeat is fresh, not only
this repo's, and the list is left out when no slot is held. When an Antigravity host's scheduler left a fresh reading
of the account's quota, as antigravity_usage.py describes, it ends with that reading by bucket: each bucket's five-hour
and weekly use and the time to each window's reset.

The home is --jidoka-home, else $JIDOKA_HOME, else ~/.jidoka.

Exit codes:
  0  success, including when the factory holds no epic.
  1  it could not read the beads, with the reason on stderr.
  2  a usage error.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import antigravity_usage
import caps
import clock
import heartbeat
import lap_record
import merge_lock
import pause
import rules
import settings_reader
import slots
from clock import age, minutes
from commands import COMMAND_TIMEOUT_SECONDS, FACTORY_LABEL, CommandError, NotAWholeNumber, labels_of, metadata_of
from epic_reader import CLOSED, EpicReadError, read_epic
from epics import EpicsError, epics_of, is_closed, state_of
from lap_outcomes import SchedulerError

NO_VALUE = "-"
COLUMNS = ("task", "lap", "stage", "tries", "time")


def tries_of(metadata: dict, stage: str) -> str:
    return f"{lap_record.tries_used(metadata, stage)}/{lap_record.try_cap(stage)}"


def time_of(metadata: dict, stage: str, epic_rules: rules.Rules, now: int) -> str:
    """The stage's time against its wall clock, the one the epic's rules give it; nothing for a lap at rest or one
    that records no start."""
    if stage in lap_record.RESTING_STAGES:
        return NO_VALUE
    started = lap_record.started_of(metadata)
    if started is None:
        return NO_VALUE
    clock = epic_rules.wall_clock_seconds(stage)
    elapsed = max(0, now - started)
    left = f"({minutes(clock - elapsed)} left)" if elapsed <= clock else "(over)"
    return f"{minutes(elapsed)} of {minutes(clock)} {left}"


def row_of(task: dict, epic_rules: rules.Rules, now: int) -> tuple[str, ...]:
    metadata = metadata_of(task)
    stage = lap_record.stage_of(metadata)
    lap = lap_record.number_of(metadata) or NO_VALUE
    if task.get("status") == CLOSED:
        return str(task["id"]), lap, lap_record.MERGED if stage else "closed", NO_VALUE, NO_VALUE
    if not stage:
        return str(task["id"]), NO_VALUE, "no lap yet", NO_VALUE, NO_VALUE
    return str(task["id"]), lap, stage, tries_of(metadata, stage), time_of(metadata, stage, epic_rules, now)


def table(tasks: list[dict], epic_rules: rules.Rules, now: int) -> list[str]:
    rows = [COLUMNS] + [row_of(task, epic_rules, now) for task in sorted(tasks, key=lambda task: str(task["id"]))]
    widths = [max(len(row[column]) for row in rows) for column in range(len(COLUMNS))]
    titles = ["title"] + [str(task.get("title") or "") for task in sorted(tasks, key=lambda task: str(task["id"]))]
    return ["  " + "  ".join(cell.ljust(width) for cell, width in zip(row, widths)) + "  " + title
            for row, title in zip(rows, titles)]


def epic_lines(epic: dict, home: Path, main_tree: Path, now: int) -> list[str]:
    state = state_of(epic)
    lines = [f"{epic['id']}  {epic.get('title') or ''} [{state.name}]"]
    if state.is_running:
        seconds = heartbeat.beat_age_seconds(home, str(epic["id"]), now)
        lines.append("  " + ("no heartbeat" if seconds is None else f"heartbeat {age(seconds)} ago"))
    held_pause = pause.held_by(epic)
    if held_pause is not None and held_pause.is_waiting(now):
        retries = f"{held_pause.retries} retry" if held_pause.retries == 1 else f"{held_pause.retries} retries"
        left = f"{minutes(held_pause.until - now)} left"
        waiting_on = left if held_pause.cause == pause.RESERVE else f"{left}, {retries}"
        lines.append(f"  paused on {pause.WORDS[held_pause.cause]}, {waiting_on}")
    brake = caps.brake_of(epic)
    if brake.is_on:
        lines.append(f"  brake on at the {brake.stage}: {brake.laps} laps in a row parked there")
    tasks = read_epic(epic, main_tree).task_beads
    lock_wait = merge_lock.wait_of({str(bead["id"]) for bead in [epic, *tasks]}, home, main_tree, now)
    if lock_wait is not None:
        lines.append(f"  {lock_wait}")
    return lines + table(tasks, rules.of_epic(epic), now)


def slot_lines(home: Path, now: int) -> list[str]:
    """The slots the machine's running epics hold, in any repo, each with the epic and the task that hold it."""
    claims = slots.live(home, now)
    if not claims:
        return []
    return ["slots on this machine"] + [f"  {claim.slot}  {claim.epic}  {claim.task}" for claim in claims]


def window_text(label: str, window: antigravity_usage.Window | None, now: int) -> str:
    """One window of a bucket: its label, the share used and the time to its reset; nothing for a window the bucket
    lacks."""
    if window is None:
        return ""
    resets = ""
    if window.resets_at is not None:
        resets = ", resets in " + age(window.resets_at - now) if window.resets_at > now else ", has reset"
    return f"{label} {window.used_percent:g}% used{resets}"


def usage_lines(home: Path, now: int) -> list[str]:
    """The Antigravity account's quota by bucket, each with its five-hour and weekly use, as the last scheduler call
    on an Antigravity host left it. The list is empty when there is no fresh reading."""
    reading = antigravity_usage.read(home, now)
    if reading is None:
        return []
    lines = [f"Antigravity usage, checked {age(max(0, now - reading.checked_at))} ago"]
    for bucket in reading.buckets:
        windows = [window_text("five-hour", bucket.session, now), window_text("weekly", bucket.weekly, now)]
        lines.append(f"  {bucket.name}  " + "; ".join(text for text in windows if text))
    return lines


def status(home: Path, main_tree: Path, now: int) -> str:
    epics = [epic for epic in epics_of(main_tree) if FACTORY_LABEL in labels_of(epic) and not is_closed(epic)]
    sections = ["\n".join(epic_lines(epic, home, main_tree, now)) for epic in epics]
    held = slot_lines(home, now)
    if held:
        sections.append("\n".join(held))
    quota = usage_lines(home, now)
    if quota:
        sections.append("\n".join(quota))
    return "\n\n".join(sections) if sections else "no epic is in the factory"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="status.py", description="Show each epic the factory holds and each "
                                                                    "task's lap, stage, tries and time.")
    parser.add_argument("--jidoka-home", help="the folder that holds jidoka's per-machine state")
    args = parser.parse_args(argv)
    try:
        main_tree = settings_reader.main_worktree(Path.cwd(), COMMAND_TIMEOUT_SECONDS)
        printed = status(settings_reader.jidoka_home(args.jidoka_home), main_tree, clock.now())
    except (EpicsError, EpicReadError, SchedulerError, NotAWholeNumber, CommandError, rules.RulesError,
            settings_reader.SettingsError, OSError) as error:
        print(f"status: {error}", file=sys.stderr)
        return 1
    print(printed)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
