"""The words of a permission question and the reading of its answer.

A permission question is a question about a call the lap mod denied. park.py
reads the worker's report and posts the question; this module owns what is
particular to the permission question: the Denial it is about and what makes a
report's call, pattern and cause a denial, the four answers (the three lists
and `none`), the options a denial offers (a cause that no list can lift offers
`none` alone), the sentence, situation line, diagram steps and option cards that
jidoka writes from the denial in words that need no jidoka vocabulary, and the
reading of the answer that puts the pattern on a list, which reads a reply only
when the question offered a list. The page names the
denied call wherever it tells of it; the comment names it once, in its denial
paragraph, and calls it "the call" everywhere else. The wording is plain
functions of a denial, with no repo and no bd. Only `allow` writes, and it
writes through rules.py and repo_settings.py.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path

import question_page
import repo_settings
import rules

EPIC_LIST, REPO_LIST, BUILT_IN_LIST = "epic", "repo", "built-in"
NO_LIST = "none"
PERMISSION_LISTS = (EPIC_LIST, REPO_LIST, BUILT_IN_LIST)
PERMISSION_ANSWERS = (*PERMISSION_LISTS, NO_LIST)
LONE_ANSWER_CONFIDENCE = 100
LIST_WORD = re.compile(rf"^\W*({'|'.join(re.escape(name) for name in PERMISSION_LISTS)})(?![\w-])", re.IGNORECASE)
OFF_LISTS, OUTSIDE_WORKTREE, UNREADABLE_DELETE = "off-lists", "outside-worktree", "unreadable-delete"
PLACED_OUTSIDE_WORKTREE = "placed-outside-worktree"
INSIDE_ACCEPTANCE_FOLDER, HOLDS_ACCEPTANCE_FOLDER = "inside-acceptance-folder", "holds-acceptance-folder"
ACCEPTANCE_FOLDERS_UNREAD = "acceptance-folders-unread"
CAUSES = (OFF_LISTS, OUTSIDE_WORKTREE, UNREADABLE_DELETE, PLACED_OUTSIDE_WORKTREE, INSIDE_ACCEPTANCE_FOLDER,
          HOLDS_ACCEPTANCE_FOLDER, ACCEPTANCE_FOLDERS_UNREAD)
PATH_CAUSES = tuple(cause for cause in CAUSES if cause != OFF_LISTS)
LIST_LIFTABLE_CAUSES = (OFF_LISTS, UNREADABLE_DELETE)
SITUATION_LABEL = "What happened"
SHELL_SYNTAX = re.compile(r"[;&|<>`\n]|\$\(")


class AnswerError(Exception):
    """A reason an answer cannot be applied, worded for the human who wrote it."""


class DenialError(Exception):
    """A reason a report's call, pattern and cause are no denial, worded for the worker that writes the next report."""


@dataclass(frozen=True)
class Denial:
    """The call the lap mod denied, and the command prefix whose entry on a list would allow it."""
    call: str
    pattern: str


@dataclass(frozen=True)
class Denied:
    """A denial and its cause, one of CAUSES: the reason the lap mod gave for it."""
    denial: Denial
    cause: str


@dataclass(frozen=True)
class PermissionOption:
    """The option of a permission question that chooses one list. Its name is the answer word the human types.
    `next_step` is what happens next in the comment's words, `page_next_step` the same naming the call, `change` is the
    change the list makes, and `reason` is the worker's reasoning for its pick, held by the recommended option and None
    on any other."""
    name: str
    confidence: int
    next_step: str
    page_next_step: str
    change: str
    reason: str | None

    def line(self) -> str:
        """The option as one line of the question's comment."""
        reason = f" The worker picks it because: {self.reason}" if self.reason is not None else ""
        return f"- {self.change} ({self.confidence}%). Answer word: {self.name}. {self.next_step}{reason}"

    def card(self, recommended: bool) -> question_page.Card:
        """The option as a card of the question's page."""
        return question_page.Card(self.change, self.name, self.confidence, self.page_next_step, self.reason,
                                  recommended)


def pattern_start(wanted: list[str], spoken: list[str]) -> int | None:
    """Where the words of the pattern begin in the words of the call, or None when they do not appear in a row."""
    return next((start for start in range(len(spoken)) if spoken[start:start + len(wanted)] == wanted), None)


def words_of(command: str, what: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError as error:
        raise DenialError(f"{what} {command!r} is not a command: {error}") from error


def no_list_can_allow(denied: Denied) -> bool:
    """True when `none` is the only answer of the denial's question that can change its outcome. The lap mod judges a
    delete, a new folder or a move by where its paths land before it reads any list, so a list entry lifts only a call
    it refuses as off the lists or as a delete whose paths it cannot tell."""
    return denied.cause not in LIST_LIFTABLE_CAUSES


def denied_in(call: str, pattern: str, cause: str, option_names: list[str]) -> Denied:
    """The denial a permission question's report describes; raises DenialError when the cause is none of CAUSES, the
    options are neither the four answers nor, when no list can allow the call, `none` alone, or the pattern is not one
    simple command whose words appear in the call."""
    if cause not in CAUSES:
        raise DenialError(f"cause must be one of {', '.join(CAUSES)}, not {cause!r}")
    if SHELL_SYNTAX.search(pattern):
        raise DenialError("pattern must be one simple command, with no separator, redirect or substitution")
    if pattern_start(words_of(pattern, "pattern"), words_of(call, "call")) is None:
        raise DenialError("the words of pattern must appear in call, one after the other")
    denied = Denied(Denial(call, pattern), cause)
    names = sorted(option_names)
    if names != sorted(PERMISSION_ANSWERS) and not (no_list_can_allow(denied) and names == [NO_LIST]):
        raise DenialError(f"the options of a permission question must be the four answers, one each: "
                          f"{', '.join(PERMISSION_ANSWERS)}, or {NO_LIST} alone when the cause is none of "
                          f"{', '.join(LIST_LIFTABLE_CAUSES)}")
    return denied


@dataclass(frozen=True)
class Offer:
    """The options a permission question puts to the human, the name of the one it recommends and the worker's
    reasoning for its pick, which is None when the pick is not offered."""
    options: tuple[PermissionOption, ...]
    recommended: str
    reason: str | None


def offer_of(denied: Denied, confidences: dict[str, int], recommended: str, reason: str | None) -> Offer:
    """What the question offers for the worker's report, which gives each answer it listed its confidence in percent,
    the answer it recommends and its `reason`. When no list can allow the call, `none` alone is offered and
    recommended at the confidence of a lone answer, and the reason stays only when the worker recommended `none`,
    because it argues for the answer it picked. Otherwise every answer of the report is offered as the worker gave
    it."""
    if no_list_can_allow(denied):
        kept = reason if recommended == NO_LIST else None
        return Offer((permission_option(NO_LIST, LONE_ANSWER_CONFIDENCE, denied, kept),), NO_LIST, kept)
    return Offer(tuple(permission_option(name, confidence, denied, reason if name == recommended else None)
                       for name, confidence in confidences.items()), recommended, reason)


def sentence_of(denied: Denied) -> str:
    """The question, in one sentence."""
    if no_list_can_allow(denied):
        return f"How should the worker go on without this {denied.denial.pattern} call?"
    return f"May lap workers run {denied.denial.pattern}?"


def rule_of(denied: Denied) -> str:
    """The rule that stopped the call, as a clause."""
    rules_by_cause = {
        OFF_LISTS: f"workers may not run {denied.denial.pattern}",
        OUTSIDE_WORKTREE: "workers may delete only inside their worktree",
        UNREADABLE_DELETE: "workers may delete only paths they name one by one inside their worktree",
        PLACED_OUTSIDE_WORKTREE: "workers may make folders and move files only inside their worktree",
        INSIDE_ACCEPTANCE_FOLDER: "only the spec task's lap may change anything inside an acceptance folder",
        HOLDS_ACCEPTANCE_FOLDER: "only the spec task's lap may move or delete a folder that holds an acceptance folder",
        ACCEPTANCE_FOLDERS_UNREAD: "jidoka could not read which acceptance folders workers may not change",
    }
    return rules_by_cause[denied.cause]


def targets_of(denial: Denial) -> list[str]:
    """The words after the pattern in the call that are no flag, up to the first shell separator, redirect or
    substitution."""
    wanted, spoken = shlex.split(denial.pattern), shlex.split(denial.call)
    start = pattern_start(wanted, spoken)
    if start is None:
        return []
    targets = []
    for word in spoken[start + len(wanted):]:
        syntax = SHELL_SYNTAX.search(word)
        head = word[:syntax.start()] if syntax else word
        if head and not head.startswith("-"):
            targets.append(head)
        if syntax:
            break
    return targets


def attempt_on_paths(denied: Denied) -> str | None:
    """What the worker tried to do to the paths the lap mod judged, named by the command the pattern ends in; None
    when the cause judges no paths, the call names none, or the command is not one that deletes, makes folders or
    moves."""
    targets = targets_of(denied.denial) if denied.cause in PATH_CAUSES else []
    command = shlex.split(denied.denial.pattern)[-1]
    if not targets:
        return None
    if command == "rm":
        what = f"delete {' '.join(targets)}"
    elif command == "mkdir":
        what = f"make folders at {' '.join(targets)}"
    elif command == "mv":
        what = f"move {' '.join(targets[:-1])} to {targets[-1]}" if len(targets) > 1 else f"move {targets[0]}"
    else:
        return None
    return f"{what} with {denied.denial.pattern}"


def situation(denied: Denied, attempt_without_paths: str) -> str:
    """What the worker tried and the rule that stopped it, so the task stopped, in plain words."""
    attempt = attempt_on_paths(denied) or attempt_without_paths
    rule = rule_of(denied)
    return f"The worker tried to {attempt}. {rule[0].upper()}{rule[1:]}, so the task stopped."


def situation_on_page(denied: Denied) -> str:
    return situation(denied, f"run `{denied.denial.call}`")


def situation_in_comment(denied: Denied) -> str:
    """The situation line of the comment, which tells the call by its pattern."""
    return situation(denied, f"run {denied.denial.pattern}")


def denial_steps(task: str, denied: Denied, call_step: str) -> tuple[str, ...]:
    return (f"The worker was building {task}",
            call_step,
            f"The call was denied, because {rule_of(denied)}",
            "The task is parked and waits for your answer")


def steps_on_page(task: str, denied: Denied) -> tuple[str, ...]:
    return denial_steps(task, denied, f"It made the call {denied.denial.call}")


def steps_in_comment(task: str, denied: Denied) -> tuple[str, ...]:
    """The steps of the diagram as the comment's Why chain, which tells the call by its pattern."""
    return denial_steps(task, denied, f"It made a call that runs {denied.denial.pattern}")


def permission_option(name: str, confidence: int, denied: Denied, reason: str | None) -> PermissionOption:
    """The option with the change its list makes and what the worker does next with the denied call, both written
    here from the denial; the worker's own `next` is dropped, for it cannot know what the list does. `reason` is the
    worker's reasoning, kept on the option only when it is the recommended one."""
    change, page_next_step = changes_of(denied, f"`{denied.denial.call}`")[name]
    _, next_step = changes_of(denied, "the call")[name]
    return PermissionOption(name, confidence, next_step, page_next_step, change, reason)


def changes_of(denied: Denied, call: str) -> dict[str, tuple[str, str]]:
    """The change each answer makes, and what the worker does next with the call, which `call` words."""
    pattern = denied.denial.pattern
    nothing_changes = ("Nothing changes, and the worker goes on without this call"
                       if no_list_can_allow(denied) else f"Nothing changes, and no worker may run {pattern}")
    return {
        EPIC_LIST: (f"Only the workers on this group of tasks may run {pattern}",
                    f"The worker starts again and runs {call}. Workers on other groups of tasks are still refused "
                    f"{pattern}."),
        REPO_LIST: (f"Every worker in this repo may run {pattern}",
                    f"The worker starts again and runs {call}, and so does every later worker in this repo, whatever "
                    "its group of tasks."),
        BUILT_IN_LIST: (f"Every worker in every repo on this machine may run {pattern}",
                        f"The worker starts again and runs {call}, and so does every later worker in every repo on "
                        "this machine."),
        NO_LIST: (nothing_changes,
                  f"The worker starts again with every permission as it was, so {call} is still refused. It reads "
                  "your comment and carries on without it."),
    }


def denial_paragraph(denied: Denied) -> str:
    """The paragraph of the question's comment that tells the human how to answer."""
    denial = denied.denial
    if no_list_can_allow(denied):
        return (f"The call `{denial.call}` was denied. No list can allow it, because the rule that denied it judges "
                "where its paths land. Your comment goes to the worker, who goes on without the call.\n\n")
    return (f"The call `{denial.call}` was denied. Open your comment with the answer word of the one list that "
            f"should allow `{denial.pattern}` from now on, or with none to change no list. Anything after the word "
            "is your comment to the worker.\n\n")


def list_named(replies: tuple[str, ...]) -> str:
    """The one list the replies name, or `none` when they name no list. A reply names a list when it opens with the
    list's name, and what follows is a comment to the worker; raises AnswerError when replies open with the names of
    more than one list."""
    named = {match.group(1).lower() for reply in replies if (match := LIST_WORD.match(reply))}
    if len(named) > 1:
        text = "\n\n".join(replies)
        raise AnswerError(f"the answer must name at most one list of {', '.join(PERMISSION_LISTS)}, and "
                          f"{text!r} names {len(named)}")
    return named.pop() if named else NO_LIST


@dataclass(frozen=True)
class ParkedDenial:
    """The denial a parked permission question is about, and the lists its options offered: the three lists, or none
    when `none` alone could change its outcome."""
    denial: Denial
    lists: tuple[str, ...]


@dataclass(frozen=True)
class Allowed:
    """The list a permission answer chose, the pattern, and whether the list changed."""
    chosen: str
    pattern: str
    changed: bool


def allow(chosen: str, pattern: str, epic: str, home: Path, main_tree: Path) -> bool:
    """Adds the pattern to the chosen list; False when the list already holds it or the answer chose no list."""
    if chosen == NO_LIST:
        return False
    if chosen == EPIC_LIST:
        return rules.allow_extra_command(epic, pattern, home, main_tree)
    if chosen == REPO_LIST:
        return repo_settings.add_worker_command(home, main_tree, pattern)
    return repo_settings.add_built_in_command(home, pattern)


def allow_answered(parked: ParkedDenial, replies: tuple[str, ...], epic: str, home: Path,
                   main_tree: Path) -> Allowed:
    """Puts the denial's pattern on the list the replies name, so the next lap's mod allows the call. The replies are
    read only when the question offered a list; a question that offered `none` alone is answered `none` whatever the
    replies open with."""
    chosen = list_named(replies) if parked.lists else NO_LIST
    pattern = parked.denial.pattern
    return Allowed(chosen, pattern, allow(chosen, pattern, epic, home, main_tree))
