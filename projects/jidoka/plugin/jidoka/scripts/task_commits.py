"""Lands an epic on main as one commit for each task, with the pass's own commits folded into the tasks' commits.

The epic branch holds one commit for each task, which the merge gate put there, and the commits the pass's stages added
after them (the test cleanup, the tidy, the fix worker). Each task's commit is found by the sha that the merge gate
wrote in the task's close reason. Each path the epic changed belongs to the last task commit that touched it; a path
no task commit touched belongs to the last task commit. A commit on main carries its task's message and holds each
path it owns as the epic's final tree has it, and each path another task commit owns later as that task commit left
it, so the last commit's tree is the tree the epic branch merged onto main would have. A task commit whose subject is a
fragment, such as one that ends in an ellipsis, is refused with the task's id.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from commands import MAIN_REF, capture, run
from epic_reader import child_ids, shown_beads
from report_text import is_fragment
from settings_reader import Settings


@dataclass(frozen=True)
class TaskCommit:
    """A commit of one task on the epic branch: its sha, the id of the task that recorded it and its message."""
    sha: str
    task: str
    message: str


def merged_task_commits(epic: str, branch: str, main_tree: Path) -> list[TaskCommit]:
    """The task commits the epic branch holds that main lacks, oldest first."""
    recorded = {str(child.get("close_reason") or "").partition(":")[0].strip(): str(child.get("id"))
                for child in shown_beads(child_ids(epic, main_tree), main_tree)}
    listed = run(["git", "log", "--no-merges", "--topo-order", "--reverse", "--format=%H",
                  f"{MAIN_REF}..refs/heads/{branch}"], main_tree, None).split()
    return [TaskCommit(commit, recorded[commit], run(["git", "log", "-1", "--format=%B", commit], main_tree, None))
            for commit in listed if commit in recorded]


def refuse_a_cut_off_subject(message: str, task: str, error: type[Exception]) -> None:
    """Refuses a message whose subject is a fragment, such as one that ends in an ellipsis, which is how a title cut to
    length ends, and names the task whose commit holds it."""
    subject = message.strip().splitlines()[0] if message.strip() else ""
    if is_fragment(subject):
        raise error(f"the commit of task {task} has the subject {subject!r}, which ends cut off, so nothing landed. "
                    f"Reword that commit on the epic branch, or give {task} a whole title, and run the gate again")


def paths_between(old: str, new: str, worktree: Path) -> list[str]:
    """The paths that differ between two commits or trees, a rename counted as a deletion and an addition."""
    listed = run(["git", "diff", "--name-only", "--no-renames", "-z", old, new], worktree, None)
    return [path for path in listed.split("\0") if path]


def has_path(source: str, path: str, worktree: Path) -> bool:
    return capture(["git", "cat-file", "-e", f"{source}:{path}"], worktree, None).returncode == 0


def take_paths(source: str, paths: list[str], worktree: Path) -> None:
    """Stages each path as the commit or tree has it, and stages the deletion of each path it lacks."""
    present = [path for path in paths if has_path(source, path, worktree)]
    absent = [path for path in paths if path not in present]
    if present:
        run(["git", "--literal-pathspecs", "checkout", source, "--", *present], worktree, None)
    if absent:
        run(["git", "--literal-pathspecs", "rm", "-q", "-f", "--ignore-unmatch", "--", *absent], worktree, None)


def owners_of(touched: list[list[str]], final_paths: list[str]) -> dict[str, int]:
    """For each path the epic changed, the index of the task commit that owns it."""
    owners: dict[str, int] = {}
    for index, paths in enumerate(touched):
        for path in paths:
            owners[path] = index
    for path in final_paths:
        owners.setdefault(path, len(touched) - 1)
    return owners


def commit_landing(worktree: Path, message: str, settings: Settings) -> None:
    """Commits what is staged in the worktree as a commit that lands on main, with the message keeping its attribution
    trailers only when the settings say so. Every commit that lands goes through here."""
    run(["git", "commit", "-q", "-m", settings.commit_message(message)], worktree, None)


def commit_per_task(epic: str, branch: str, worktree: Path, main_tree: Path, settings: Settings,
                    error: type[Exception]) -> str:
    """Commits the epic once for each task in the worktree, which is at main's head with the epic branch squashed into
    its index; returns the last commit, whose tree is the squashed tree. Each message keeps its attribution trailers
    only when the settings say so."""
    owed = merged_task_commits(epic, branch, main_tree)
    if not owed:
        raise error(f"{branch} holds no commit of a task that main lacks, so there is no commit to land for a task")
    commits = [each.sha for each in owed]
    for each in owed:
        refuse_a_cut_off_subject(each.message, each.task, error)
    final = run(["git", "write-tree"], worktree, None).strip()
    run(["git", "reset", "-q", "--hard"], worktree, None)
    touched = [paths_between(f"{commit}^", commit, worktree) for commit in commits]
    owners = owners_of(touched, paths_between("HEAD", final, worktree))
    for index, (commit, task_commit) in enumerate(zip(commits, owed)):
        sources: dict[str, list[str]] = {}
        for path in touched[index]:
            sources.setdefault(final if owners[path] == index else commit, []).append(path)
        sources.setdefault(final, []).extend(path for path, owner in owners.items()
                                             if owner == index and path not in touched[index])
        for source, paths in sources.items():
            take_paths(source, paths, worktree)
        if capture(["git", "diff", "--cached", "--quiet"], worktree, None).returncode == 0:
            continue
        commit_landing(worktree, task_commit.message.rstrip(), settings)
    if run(["git", "rev-parse", "HEAD^{tree}"], worktree, None).strip() != final:
        raise error(f"the commits for the tasks of {epic} do not add up to the epic branch's tree, so nothing landed")
    return run(["git", "rev-parse", "HEAD"], worktree, None).strip()
