"""The park of an epic whose only open tasks carry the bench label.

The factory never takes a task labeled bench, so an epic that holds nothing else open has no lap to open and is not
finished either. `parks_for_bench` says so, and `park_for_bench` parks the epic with a question that names the tasks,
so the human settles them at the bench or gives them to the factory. The bench refuses a task under an epic that
carries the factory label, so the first answer starts by taking that label off. Taking the human label off the epic
while a bench task is still open asks again. Everything here writes to bd with BEADS_ACTOR set to jidoka.
"""
from __future__ import annotations

from pathlib import Path

import park
import routes
from commands import BENCH_LABEL, FACTORY_LABEL, HUMAN_LABEL
from epic_reader import Epic
from epics import state_of
from lap_record import open_lap

AT_THE_BENCH = "Build them at the bench"
IN_THE_FACTORY = "Give them to the factory"


def parks_for_bench(epic: Epic) -> bool:
    """True when the epic holds open tasks, every one of them carries the bench label, none has an open lap, and the
    epic does not carry the human label already."""
    return (bool(epic.tasks) and len(epic.bench_tasks) == len(epic.tasks)
            and all(open_lap(task) is None for task in epic.open_task_beads)
            and not state_of(epic.shown).labeled_for_human)


def named(epic: Epic) -> str:
    """Each bench task as its id and title, joined as a sentence lists them."""
    each = [f"{task.id} ({task.title or 'no title'})" for task in epic.bench_tasks]
    return each[0] if len(each) == 1 else f"{', '.join(each[:-1])} and {each[-1]}"


def question_of(epic: Epic) -> park.Question:
    """The question the bench tasks ask: one sentence, which tasks they are, and an option for each way on, each with
    its next step."""
    found = (f"Every open task of {epic.id} carries the {BENCH_LABEL} label, which the factory never takes: "
             f"{named(epic)}. No lap can open, so the factory parked the epic.")
    options = (park.Option(AT_THE_BENCH, 70, f"Take the {FACTORY_LABEL} label off {epic.id}, which the bench needs "
                                             f"before it starts a task under the epic, then run "
                                             f"{routes.slash_command('bench')} on each task."),
               park.Option(IN_THE_FACTORY, 30, f"Take the {BENCH_LABEL} label off each task and the {HUMAN_LABEL} "
                                               f"label off {epic.id}, and each task gets a lap."))
    return park.plain_question(f"Who builds the bench tasks of {epic.id}?", found, options, AT_THE_BENCH)


def park_for_bench(epic: Epic, home: Path, main_tree: Path) -> None:
    """Parks the epic with a question that names its bench tasks, instead of waiting on them."""
    park.park_epic_on_question(epic.id, question_of(epic), {}, home, main_tree)
