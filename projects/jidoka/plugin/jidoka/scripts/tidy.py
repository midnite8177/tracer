"""Tidy, the stage of a pass after test cleanup, which runs no-comments and unslop over the epic's files in tidy
batches, side by side, without asking anyone.

The scheduler calls `to_run` once every task of an epic is closed and its test cleanup is done. When the epic branch
differs from main in files outside every app's acceptance folder, which is protected, it cuts a detached worktree at
.worktrees/tidy-<epic> from the epic branch's head and hands the scheduler one `tidy` action for each tidy batch, each
for a worker on the local tier. A file that only moved, and a file whose change adds and deletes fewer than
MIN_CHANGED_LINES lines, are not among those files, and the epic's `tidy_batch_limit` factory rule caps the batches.
The files that would fill the batches past it are left out, and the settle records them in `tidy.left_out`, which the
gate page names. A batch is a slice of the remaining files, sorted by path, of at most BATCH_FILES files and,
unless it holds one file, at most BATCH_BYTES bytes at the epic branch's head, so no worker runs out of effort before
it has read its files. The batches share the worktree and its head, and each has a scratch folder of its own,
.scratch/batch-<n>. Each action also holds `base`, the commit where the epic branch left main, so a worker can see what
the epic changed in its batch's files, from the base to the head. Each worker follows the two skills in their
unattended mode over its batch alone, asks no question, starts no workers, commits nothing, and lists the work it found
outside its files in its scratch folder's discovered-work report, which `settle` files in the epic, once for each
title.

The manager reports the tidy once, after every batch's worker ended done. `settle` takes their word: it refuses, and
writes nothing, when the worktree changed a path outside the epic's files that the epic's head already holds (a new
file is accepted, unless it lies in an acceptance folder), or when the worktree is gone or at another head than the
workers started from. Otherwise it commits the change as one commit, "No comments and unslop", fast-forwards the epic
branch to it under the merge lock, and with BEADS_ACTOR set to jidoka records on the epic `tidy.state` (done) and posts
a comment. A tidy that changes nothing makes no commit. Validation clears `tidy.state` when it ends red, so the next
pass tidies again.

An epic on the local-model trial tidies twice in its first pass, as tidy_trial.py says; it calls `to_run_as` with the
stage and the `TidyRoute` of each tidy, and `settle_recording` for the tidy that lands.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import discovered
import pass_support
import routes
import rules
from commands import (MetadataChange, comment_from_file, env_as_factory, metadata_of, read_bead, run,
                      update_metadata)
from pass_support import (MAIN_BRANCH, Committed, Narrowed, PassError, Stage, StageToRun, accepts_any_change,
                          every_file, worktree_at)
from settings_reader import Settings

STATE_KEY = "tidy.state"
ACTION = "tidy"
AREA = "tidy"
BATCH_FILES = 4
BATCH_BYTES = 40_000
BATCH_FOLDER_PREFIX = "batch-"
LEFT_OUT_KEY = "tidy.left_out"
MIN_CHANGED_LINES = 4


class TidyError(PassError):
    """A reason the tidy writes nothing more, worded for the person who reads stderr."""


@dataclass(frozen=True)
class SizedFile:
    """A file of the epic and its size in bytes at the epic branch's head."""
    path: str
    size: int


@dataclass(frozen=True)
class TidyRoute:
    """Which route one tidy of the local-model trial is for, which its actions name: `route`, and for a native tidy
    `native_route`, the native route of the local tier."""
    route: str
    native_route: routes.Route | None

    def fields(self) -> dict:
        if self.native_route is None:
            return {"route": self.route}
        return {"route": self.route, "native_route": self.native_route.as_dict()}


@dataclass(frozen=True)
class TidyToRun:
    """The tidy a pass owes: the stage over the files the tidy takes, which the settle checks the worktree against, the
    epic's base, and the route of the tidy when the local-model trial runs it, which every action names. The tidy
    batches its workers take are the batches the stage narrowed to."""
    stage: StageToRun
    base: str
    route: TidyRoute | None

    @property
    def batches(self) -> list[list[str]]:
        return self.stage.narrowed.batches

    def scratch_of(self, number: int) -> Path:
        return self.stage.scratch / f"{BATCH_FOLDER_PREFIX}{number}"

    def scratch_folders(self) -> list[Path]:
        return [self.scratch_of(number) for number in range(1, len(self.batches) + 1)]

    def actions(self) -> list[dict]:
        named = self.route.fields() if self.route is not None else {}
        return [{**self.stage.fields(), "batch": number, "scratch": str(self.scratch_of(number)),
                 "base": self.base, self.stage.stage.files_key: files, **named}
                for number, files in enumerate(self.batches, 1)]


def worktree_of(epic: str, main_tree: Path) -> Path:
    return STAGE.worktree_of(epic, main_tree)


def batches_of(files: list[SizedFile], most_files: int, most_bytes: int) -> list[list[str]]:
    """The files in batches, in path order. A batch takes the next file while it holds fewer than `most_files` files
    and the file keeps its total within `most_bytes`. A file larger than `most_bytes` gets a batch of its own."""
    batches: list[list[str]] = []
    total = 0
    for each in sorted(files, key=lambda sized: sized.path):
        if not batches or len(batches[-1]) >= most_files or total + each.size > most_bytes:
            batches.append([])
            total = 0
        batches[-1].append(each.path)
        total += each.size
    return batches


def sizes_at(head: str, files: list[str], main_tree: Path) -> dict[str, int]:
    """The size of each of the files, which are raw paths, in the commit, read from git, so the batches stay the same
    while the head does. A file the commit does not hold has size 0."""
    listed = run(["git", "--literal-pathspecs", "ls-tree", "-r", "-l", "-z", head, "--", *files], main_tree, None)
    sizes = {path: 0 for path in files}
    for entry in filter(None, listed.split("\0")):
        described, path = entry.split("\t", 1)
        size = described.split()[3]
        sizes[path] = int(size) if size.isdigit() else 0
    return sizes


def base_of(head: str, main_tree: Path) -> str:
    """The epic's base: the commit where the epic branch left main."""
    return run(["git", "merge-base", MAIN_BRANCH, head], main_tree, None).strip()


def diff_of(base: str, head: str, files: list[str], main_tree: Path) -> str:
    """What the epic changed in the files, from its base to the head."""
    return run(["git", "--literal-pathspecs", "diff", base, head, "--", *files], main_tree, None)


def changed_lines_of(head: str, main_tree: Path) -> dict[str, int]:
    """The lines the epic added and deleted in each file, from main to the head, with a renamed file under its new
    path. A file that only moved has none, and neither has a binary file."""
    listed = run(["git", "diff", "--numstat", "-z", "--find-renames", f"{MAIN_BRANCH}...{head}"], main_tree,
                 None).split("\0")
    lines: dict[str, int] = {}
    index = 0
    while index < len(listed) and listed[index]:
        added, deleted, path = listed[index].split("\t", 2)
        index += 1
        if not path:
            path = listed[index + 1]
            index += 2
        lines[path] = int(added) + int(deleted) if added.isdigit() and deleted.isdigit() else 0
    return lines


QUOTED_ESCAPE = re.compile(rb'\\([0-7]{3}|[abtnvfr"\\])')
QUOTED_CONTROL = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}


def raw_path_of(listed: str) -> str:
    """The path as git stores it, from the way a name-only listing prints it: git wraps a path with a non-ASCII or
    control character in double quotes and escapes those characters, and the NUL-delimited listings print it as is."""
    if len(listed) < 2 or not (listed.startswith('"') and listed.endswith('"')):
        return listed

    def unescaped(found: re.Match[bytes]) -> bytes:
        escape = found.group(1).decode()
        return bytes([int(escape, 8) if escape.isdigit() else QUOTED_CONTROL[escape]])

    return QUOTED_ESCAPE.sub(unescaped, listed[1:-1].encode()).decode("utf-8", "surrogateescape")


def select(files: list[str], shown: dict, head: str, main_tree: Path) -> Narrowed:
    """The tidy batches over the files a tidy takes, and the files it leaves out. It leaves out a file that only
    moved and a file whose change is under MIN_CHANGED_LINES lines, then cuts the rest off after the epic's tidy
    batch limit of batches. The files keep the form the other stages' lists give them, and the lookups in git's
    NUL-delimited listings go by each file's raw path."""
    raw = {path: raw_path_of(path) for path in files}
    changed = changed_lines_of(head, main_tree)
    worth = [path for path in files if changed.get(raw[path], 0) >= MIN_CHANGED_LINES]
    sizes = sizes_at(head, [raw[path] for path in worth], main_tree)
    batches = batches_of([SizedFile(path, sizes[raw[path]]) for path in worth], BATCH_FILES, BATCH_BYTES)
    limit = rules.of_epic(shown).tidy_batch_limit
    return Narrowed(batches[:limit], [path for batch in batches[limit:] for path in batch])


def left_out_of(shown: dict) -> list[str]:
    """The files the epic's tidy left out for its batch limit, as the settle recorded them; none when it recorded
    none."""
    stored = metadata_of(shown).get(LEFT_OUT_KEY)
    if stored in (None, ""):
        return []
    try:
        listed = json.loads(stored) if isinstance(stored, str) else stored
    except ValueError as error:
        raise TidyError(f"the {LEFT_OUT_KEY} metadata of the epic cannot be read: {error}") from error
    if not isinstance(listed, list) or not all(isinstance(path, str) for path in listed):
        raise TidyError(f"the {LEFT_OUT_KEY} metadata of the epic is not a list of paths")
    return listed


STAGE = Stage(name="tidy", action=ACTION, prefix="tidy-", state_key=STATE_KEY,
              commit_message="No comments and unslop", allowed_kind="files the epic added or changed",
              may_add_files=True, files_key="files", wants=every_file, narrowed=select, report=None,
              error=TidyError)
LOCAL_STAGE = replace(STAGE, prefix="local-tidy-")


def tidy_of(found: StageToRun, route: TidyRoute | None, main_tree: Path) -> TidyToRun:
    return TidyToRun(found, base_of(found.head, main_tree), route)


def to_run(epic: str, shown: dict, branch: str, settings: Settings, home: Path, main_tree: Path) -> TidyToRun | None:
    """The tidy this pass still owes, or None when it is done or the epic holds no file to tidy. The worktree is cut
    again from the epic branch's head when its folder is gone, and each batch's scratch folder is made in it."""
    return to_run_as(STAGE, None, epic, shown, branch, settings, home, main_tree)


def to_run_as(stage: Stage, route: TidyRoute | None, epic: str, shown: dict, branch: str, settings: Settings,
              home: Path, main_tree: Path) -> TidyToRun | None:
    """The tidy that the stage, whose worktree is its own, still owes. Each action also names the `route`."""
    found = pass_support.owed(stage, epic, shown, branch, settings, main_tree)
    if found is None:
        return None
    worktree_at(found.worktree, found.head, home, main_tree)
    owed = tidy_of(found, route, main_tree)
    for folder in owed.scratch_folders():
        folder.mkdir(exist_ok=True)
    return owed


def batch_folders(scratch: Path) -> list[Path]:
    """The scratch folder of every batch that the tidy's worktree holds, in batch order. The settle reads the folders
    `to_run` made, so it depends on no recomputation of the batches."""
    numbered = []
    for folder in scratch.glob(f"{BATCH_FOLDER_PREFIX}*"):
        number = folder.name[len(BATCH_FOLDER_PREFIX):]
        if folder.is_dir() and number.isdigit():
            numbered.append((int(number), folder))
    return [folder for _, folder in sorted(numbered)]


def discovered_work(folders: list[Path]) -> list[discovered.Finding]:
    """The work the tidy's workers discovered, every batch's report in batch order, with a title an earlier batch
    already listed left out.

    The tidy has no task to block, so a finding placed `blocks` refuses the report, as an unusable report does.
    """
    try:
        findings = [finding for folder in folders for finding in discovered.read_findings(folder)]
        if discovered.blockers_in(findings):
            raise discovered.DiscoveryError(f"the tidy has no task to block, so no finding is placed "
                                            f"{discovered.BLOCKS}; place each one {discovered.EPIC} or "
                                            f"{discovered.OUTSIDE}")
    except discovered.DiscoveryError as error:
        raise TidyError(f"the tidy's discovered work cannot be filed, so nothing was written: {error}") from error
    titles: set[str] = set()
    kept = []
    for finding in findings:
        if finding.title not in titles:
            titles.add(finding.title)
            kept.append(finding)
    return kept


def settle(epic: str, branch: str, settings: Settings, home: Path, main_tree: Path) -> Committed:
    return settle_recording(epic, branch, settings, home, main_tree, lambda settled: [])


def settle_recording(epic: str, branch: str, settings: Settings, home: Path, main_tree: Path,
                     recorded: Callable[[Committed], list[tuple[str, str]]]) -> Committed:
    """Commits what the tidy's workers left as one commit on the epic branch, records that the tidy is done together
    with the metadata that `recorded` gives for the commit, and files the work the workers discovered. The findings
    are read before the commit, because settling removes the worktree that holds them, and a report that cannot be
    used refuses the settle."""
    shown = read_bead(epic, main_tree)
    found = pass_support.owed_in_worktree(STAGE, epic, shown, branch, settings, main_tree)
    findings = discovered_work(batch_folders(found.scratch))
    left_out = found.narrowed.left_out
    settled = pass_support.settle_worktree(found, accepts_any_change, settings, home, main_tree)
    env = env_as_factory()
    comment_from_file(epic, settled.comment(STAGE.commit_message), main_tree, env)
    update_metadata(epic, MetadataChange({STATE_KEY: pass_support.DONE,
                                          LEFT_OUT_KEY: json.dumps(left_out, separators=(",", ":")),
                                          **dict(recorded(settled))}, ()), main_tree, env)
    discovered.file_findings(findings, epic, AREA, epic, main_tree)
    return settled
