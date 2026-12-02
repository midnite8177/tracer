"""The git steps on a worktree that laps, passes, validation and the landing gate share: where a worktree goes, hiding
the worktree folder from git, cutting a detached worktree with the main checkout's private docs, removing one, and
staging what a worker left outside the scratch folder."""
from __future__ import annotations

from pathlib import Path

import git_exclude
import private_docs
from commands import SCRATCH_FOLDER, WORKTREE_FOLDER, CommandError, capture, env_as_factory, run

WORKTREE_EXCLUDE_LINE = f"{WORKTREE_FOLDER}/"


def stage_worktree(prefix: str, bead: str, main_tree: Path) -> Path:
    """The folder of a worktree that a stage, a lap or the landing cuts for the bead, named by the stage's prefix."""
    return main_tree / WORKTREE_FOLDER / f"{prefix}{bead}"


def hide_worktrees(main_tree: Path) -> None:
    git_exclude.add(git_exclude.exclude_file(main_tree), [WORKTREE_EXCLUDE_LINE])


def remove_worktree(path: Path, main_tree: Path) -> None:
    capture(["git", "worktree", "remove", "--force", str(path)], main_tree, None)


def check_out_submodules(path: Path, main_tree: Path) -> None:
    """Checks out the submodules of a worktree that git worktree add just made, because that command leaves each
    submodule folder empty and a test command can read one. A repo without submodules has no .gitmodules and sees no
    git call. When a submodule cannot be fetched, it removes the worktree again, so a retry makes it afresh instead of
    reusing one with an empty submodule, and raises the CommandError."""
    if not (path / ".gitmodules").exists():
        return
    try:
        run(["git", "submodule", "update", "--init", "--recursive", "--quiet"], path, None)
    except CommandError:
        remove_worktree(path, main_tree)
        raise


def cut_detached(path: Path, head: str, home: Path, main_tree: Path) -> None:
    """Cuts a detached worktree at the head, checks out its submodules and links the main checkout's private docs into
    it. When a private path clashes, it removes the worktree again and raises private_docs.ClashError."""
    hide_worktrees(main_tree)
    run(["git", "worktree", "add", "-q", "--detach", str(path), head], main_tree, None)
    check_out_submodules(path, main_tree)
    try:
        private_docs.share(main_tree, path.resolve(), home)
    except private_docs.ClashError:
        remove_worktree(path, main_tree)
        raise


def stage_without_scratch(worktree: Path) -> list[str]:
    """Stages everything the worktree changed from its head except the scratch folder, and returns the staged paths,
    sorted."""
    env = env_as_factory()
    run(["git", "add", "--all"], worktree, env)
    run(["git", "reset", "--quiet", "--", SCRATCH_FOLDER], worktree, env)
    return sorted(run(["git", "diff", "--cached", "--name-only", "--no-renames"], worktree, env).splitlines())


def unmerged_files(worktree: Path) -> list[str]:
    """The paths a merge in the worktree left in conflict."""
    return run(["git", "diff", "--name-only", "--diff-filter=U"], worktree, None).split()


def added_since_head(worktree: Path) -> list[str]:
    """The staged paths that the worktree's head does not hold, sorted."""
    listed = run(["git", "diff", "--cached", "--name-only", "--no-renames", "--diff-filter=A"], worktree,
                 env_as_factory())
    return sorted(listed.splitlines())
