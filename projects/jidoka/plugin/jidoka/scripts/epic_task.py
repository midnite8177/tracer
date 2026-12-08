"""Filing a task: in the epic, a child of the epic with the track and the area the scheduler needs to open its lap, or
outside every epic, a bead with no parent that a bench or a later epic takes up."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import lap_record
from commands import comment_from_file, created_id, env_as_factory, labels_of, read_bead, run

DISCOVERED_FROM = "discovered-from"
NEEDS_TRIAGE = "needs-triage"
PLACE_PREFIX = "found at: "
FILE_STAND_IN = "the file the found-at comment names"
LINE_SUFFIX = re.compile(r"(?::\d+(?:-\d+)?|\s+(?:at\s+)?lines?\s+\d+.*)$", re.IGNORECASE)


def paths_in(place: str) -> list[str]:
    """The file or folder paths a place names, longest first: the whole place without its line, and each word of it that
    looks like a path."""
    words = [LINE_SUFFIX.sub("", word.strip(",;()\"'`")) for word in place.split()]
    looks_like_a_path = [word for word in words if "/" in word or "." in word.strip(".")]
    found = {LINE_SUFFIX.sub("", place).strip(), *looks_like_a_path}
    return sorted((each for each in found if each), key=len, reverse=True)


def without_place(text: str, place: str | None) -> str:
    """The text with each path of the place replaced by a phrase that points at the comment holding it, so a description
    keeps its meaning and names no file."""
    if place is None:
        return text
    for path in paths_in(place):
        text = text.replace(path, FILE_STAND_IN)
    return text


@dataclass(frozen=True)
class FoundWork:
    """Work a worker found outside its task, in the finder's own words, to be filed outside every epic. `demo` and
    `seams` are None when the finder gave none; `place` is where the work was seen, None when it names no place, and
    it goes to a `found at:` comment, never into the description, where the place's paths stand as a phrase."""
    title: str
    what: str
    demo: str | None
    seams: str | None
    place: str | None

    def description(self) -> str:
        """The What section, then the Demo and Seams sections the finder wrote. A section the finder left out is left
        out, so no bead carries a stock line in its place. The place's paths come out of every section."""
        sections = [("What", self.what), ("Demo", self.demo), ("Seams", self.seams)]
        sections = [(name, without_place(text, self.place)) for name, text in sections if text is not None]
        return "\n\n".join(f"## {name}\n\n{text}" for name, text in sections)

    def labels(self) -> list[str]:
        """`needs-triage` when the finder gave no Demo or no Seams, so planning shapes the bead before a task is made
        of it."""
        return [] if self.demo is not None and self.seams is not None else [NEEDS_TRIAGE]


@dataclass(frozen=True)
class NewTask:
    """The words and the placement of a task before it exists: its title, its description with the Demo and Seams
    sections, the area it touches and its track. Four strings that a caller must not swap travel as one record."""
    title: str
    description: str
    area: str
    track: str


def file_task(epic: str, task: NewTask, found_in: str | None, env: dict[str, str], main_tree: Path) -> str:
    """Files a task in the epic, linked discovered-from to the bead it was found in when there is one, and returns its
    id. The bead is written under the actor of `env`, which the caller chooses. bd copies the epic's labels onto a child
    and the task asks for none, so they come off: a human label from a parked epic would park the task."""
    origin = [] if found_in is None else ["--deps", f"{DISCOVERED_FROM}:{found_in}"]
    created = run(["bd", "create", "--title", task.title, "--description", task.description, "--type=task",
                   "--parent", epic, *origin, "--json"], main_tree, env)
    filed = created_id(created)
    for inherited in labels_of(read_bead(filed, main_tree)):
        run(["bd", "label", "remove", filed, inherited], main_tree, env)
    run(["bd", "update", filed, *lap_record.assigning(task.track, task.area)], main_tree, env)
    return filed


def file_outside(title: str, description: str, found_in: str | None, labels: list[str], main_tree: Path) -> str:
    """Files a task with no parent and no area, so no lap takes it, linked discovered-from to the bead it was found in
    when there is one and carrying the labels, and returns its id."""
    env = env_as_factory()
    origin = [] if found_in is None else ["--deps", f"{DISCOVERED_FROM}:{found_in}"]
    tagged = ["--labels", ",".join(labels)] if labels else []
    created = run(["bd", "create", "--title", title, "--description", description, "--type=task", *tagged, *origin,
                   "--json"], main_tree, env)
    return created_id(created)


def file_found_outside(found: FoundWork, found_in: str | None, main_tree: Path) -> str:
    """Files the work outside every epic with the finder's Demo and Seams, labeled `needs-triage` when one is
    missing, and with a `found at:` comment that names its place when it has one. The comment has a prefix of its own,
    because a comment that starts with the research brief's prefix tells the lap that the research already ran.
    Returns the bead's id."""
    bead = file_outside(found.title, found.description(), found_in, found.labels(), main_tree)
    if found.place is not None:
        comment_from_file(bead, f"{PLACE_PREFIX}{found.place}", main_tree, env_as_factory())
    return bead
