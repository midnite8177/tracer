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
    git call.

    A submodule that the main checkout holds is cloned from the main checkout's copy, with its objects taken from there
    through an alternate, so the clone copies no history and contacts no remote. Then a plain submodule update
    fetches whatever the main checkout lacked. When a submodule still cannot be checked out, it removes the worktree
    again, so a retry makes it afresh instead of reusing one with an empty submodule, and raises a CommandError that
    names the worktree."""
    if not (path / ".gitmodules").exists():
        return
    try:
        clone_from_main_checkout(path, main_tree)
        run(["git", "submodule", "update", "--init", "--recursive", "--quiet"], path, None)
    except CommandError as error:
        remove_worktree(path, main_tree)
        raise CommandError(f"in the worktree {path}, {error}") from error


def submodules_of(tree: Path) -> list[tuple[str, str]]:
    """The name and folder of each submodule that the tree's .gitmodules lists."""
    listed = capture(["git", "config", "--file", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$"], tree, None)
    entries = []
    for line in listed.stdout.splitlines():
        key, _, folder = line.partition(" ")
        entries.append((key.removeprefix("submodule.").removesuffix(".path"), folder))
    return entries


def clone_from_main_checkout(tree: Path, counterpart: Path) -> None:
    """Checks out each submodule of the tree that the counterpart, the same folder of the main checkout, has checked
    out, then does the same for the submodules inside it. A submodule that this cannot check out is left for the
    plain update that follows. The file transport is allowed for the clone because its url is the main checkout's own
    folder; the remote url the clone then names is the one the repo configures."""
    for name, folder in submodules_of(tree):
        held = counterpart / folder
        if not (held / ".git").exists():
            continue
        remote = capture(["git", "config", "--get", f"submodule.{name}.url"], counterpart, None).stdout.strip()
        if not remote:
            continue
        held_git_dir = Path(run(["git", "rev-parse", "--absolute-git-dir"], held, None).strip())
        capture(["git", "-c", "protocol.file.allow=always", "-c", f"submodule.{name}.url={held_git_dir.as_uri()}",
                 "submodule", "update", "--init", "--no-fetch", "--quiet", "--reference", str(held_git_dir), "--",
                 folder], tree, None)
        if (tree / folder / ".git").exists():
            capture(["git", "remote", "set-url", "origin", remote], tree / folder, None)
            clone_from_main_checkout(tree / folder, held)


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
