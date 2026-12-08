"""Posts the assumptions and the public API changes a build worker reports, where the acceptance gate reads them.

The scheduler imports it; no command line runs it. A build worker never posts a comment. It lists what it assumed and
what it changed in a library's public API in the JSON file `build-notes.json` in its worktree's scratch folder: an
object whose `assumptions` and `public_api_changes` are each a list of plain sentences, and either may be left out. The
scheduler reads the report once, into a BuildNotes, and a build that ended done has each entry posted on its task from
that value as a comment that starts with `assumption:` or `public API change:`, which gate_items.py lists.

A build also gives `commit_subject`, one sentence that says what the change does. The scheduler commits the task under
it, whatever the task's type, because a task's title may state the problem it was filed for, and the acceptance gate
lists the commit under that subject.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from commands import comment_from_file, env_as_factory
from gate_items import API_CHANGE_PREFIX, ASSUMPTION_PREFIX
from report_text import is_fragment, parsed_report

NOTES_REPORT = "build-notes.json"
COMMIT_SUBJECT = "commit_subject"
ASSUMPTIONS = "assumptions"
API_CHANGES = "public_api_changes"


LEFT_BEHIND_SUBJECT = "Keep the work a lap left behind until its build says what the change does"


class NotesError(Exception):
    """A reason a build-notes report cannot be posted, worded for the worker that writes the next one."""


def why_a_subject_cannot_head_a_commit(subject: str, title: str) -> str | None:
    """Why a subject cannot head the commit of a task with this title, as a clause that follows the subject, or None
    when it can. The build checks the subject it is given with it, and the landing checks the subject each task commit
    holds, so that both hold one rule and each words only its own advice. A subject must be a whole sentence that says
    what the change does, so it cannot be the task's title, which may state the problem and then reads as if the commit
    caused it, nor a fragment, nor the placeholder that holds a lap's work until its build gives a subject."""
    if subject == LEFT_BEHIND_SUBJECT:
        return "is the placeholder that holds a lap's work until its build says what the change does"
    if subject.casefold() == title.strip().casefold():
        return "is the task's title, which may state the problem and not what the change does"
    if is_fragment(subject):
        return "stops before it says its point"
    return None


def entries_of(report: dict, key: str) -> list[str]:
    entries = report.get(key, [])
    if not isinstance(entries, list) or not all(isinstance(entry, str) and entry.strip() for entry in entries):
        raise NotesError(f"`{key}` in {NOTES_REPORT} must be a list of non-empty strings")
    return [entry.strip() for entry in entries]


@dataclass(frozen=True)
class BuildNotes:
    """What a build's report says, read once so that the commit and the posting both use it: the `commit_subject` it
    gives, None when it gives none that is a non-empty string, and the comments it asks for, assumptions first. A build
    that left no report has no subject and no comments."""
    commit_subject: str | None
    comments: tuple[str, ...]

    def subject_of_task(self, title: str) -> str:
        """The subject the report gives a task's commit, one sentence that says what the change does. It must be one
        line that why_a_subject_cannot_head_a_commit accepts; anything else raises NotesError."""
        subject = self.commit_subject
        if subject is None:
            raise NotesError(f"a build must write {NOTES_REPORT} with a `{COMMIT_SUBJECT}`: one sentence that "
                             "says what the change does")
        if "\n" in subject:
            raise NotesError(f"the `{COMMIT_SUBJECT}` in {NOTES_REPORT} must be one line")
        why = why_a_subject_cannot_head_a_commit(subject, title)
        if why is not None:
            raise NotesError(f"the `{COMMIT_SUBJECT}` in {NOTES_REPORT} {why}; write a whole sentence that says what "
                             "the change does")
        return subject


def read_notes(scratch: Path) -> BuildNotes:
    """The notes the build left in the scratch folder; none when it left no report, and NotesError when the report is
    unusable."""
    path = scratch / NOTES_REPORT
    if not path.exists():
        return BuildNotes(None, ())
    report = parsed_report(path, f"the build-notes report {path}", NotesError)
    if not isinstance(report, dict):
        raise NotesError(f"the build-notes report {path} must be a JSON object with {ASSUMPTIONS} and {API_CHANGES}")
    subject = report.get(COMMIT_SUBJECT)
    comments = (*(f"{ASSUMPTION_PREFIX} {entry}" for entry in entries_of(report, ASSUMPTIONS)),
                *(f"{API_CHANGE_PREFIX} {entry}" for entry in entries_of(report, API_CHANGES)))
    return BuildNotes(subject.strip() if isinstance(subject, str) and subject.strip() else None, comments)


def post_notes(task: str, notes: BuildNotes, scratch: Path, main_tree: Path) -> None:
    """Posts each comment of the notes on the task under the actor jidoka and removes the report."""
    env = env_as_factory()
    for comment in notes.comments:
        comment_from_file(task, comment, main_tree, env)
    (scratch / NOTES_REPORT).unlink(missing_ok=True)
