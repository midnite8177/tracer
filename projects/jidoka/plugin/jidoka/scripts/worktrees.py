"""The git steps on a worktree that laps, passes, validation and the landing gate share: where a worktree goes, hiding
the worktree folder from git, cutting a detached worktree with the main checkout's private docs, removing one, and
staging what a worker left outside the scratch folder."""
from __future__ import annotations

from pathlib import Path

import git_exclude
import private_docs
import settings_reader
from commands import (SCRATCH_FOLDER, WORKTREE_FOLDER, CommandError, capture, capture_within, env_as_factory, run,
                      run_within)

WORKTREE_EXCLUDE_LINE = f"{WORKTREE_FOLDER}/"


def stage_worktree(prefix: str, bead: str, main_tree: Path) -> Path:
    """The folder of a worktree that a stage, a lap or the landing cuts for the bead, named by the stage's prefix."""
    return main_tree / WORKTREE_FOLDER / f"{prefix}{bead}"


def hide_worktrees(main_tree: Path) -> None:
    git_exclude.add(git_exclude.exclude_file(main_tree), [WORKTREE_EXCLUDE_LINE])


def remove_worktree(path: Path, main_tree: Path) -> None:
    capture(["git", "worktree", "remove", "--force", str(path)], main_tree, None)


def check_out_submodules(path: Path, main_tree: Path, home: Path) -> None:
    """Checks out the submodules of a worktree that git worktree add just made, because that command leaves each
    submodule folder empty and a test command can read one. A repo without submodules has no .gitmodules and sees no
    git call. Every git call of the checkout runs under `submodule_seconds_limit`, since a large submodule can take
    longer than the limit of a git call elsewhere.

    A submodule that the main checkout holds is cloned from the main checkout's copy, with its objects taken from there
    through an alternate, so the clone copies no history and contacts no remote. Then a plain submodule update
    fetches whatever the main checkout lacked. When a submodule still cannot be checked out, it removes the worktree
    again, so a retry makes it afresh instead of reusing one with an empty submodule, and raises a CommandError that
    names the worktree."""
    if not (path / ".gitmodules").exists():
        return
    seconds_limit = settings_reader.submodule_seconds_limit(home, main_tree)
    try:
        clone_from_main_checkout(path, main_tree, seconds_limit)
        run_within(["git", "submodule", "update", "--init", "--recursive", "--quiet"], path, None, seconds_limit)
    except CommandError as error:
        remove_worktree(path, main_tree)
        raise CommandError(f"in the worktree {path}, {error}") from error


def submodules_of(tree: Path, seconds_limit: float) -> list[tuple[str, str]]:
    """The name and folder of each submodule that the tree's .gitmodules lists. Git prints a NUL after each record and
    a newline between its key and its value, because a name may hold a space."""
    listed = capture_within(["git", "config", "--file", ".gitmodules", "-z", "--get-regexp", r"^submodule\..*\.path$"],
                            tree, None, seconds_limit)
    entries = []
    for record in filter(None, listed.stdout.split("\0")):
        key, _, folder = record.partition("\n")
        entries.append((key.removeprefix("submodule.").removesuffix(".path"), folder))
    return entries


def declared_url(tree: Path, name: str, seconds_limit: float) -> str:
    """The url that the tree's own .gitmodules gives the submodule, empty when it gives none. A url relative to the
    superproject is taken from the superproject's origin, else from the tree's folder."""
    url = capture_within(["git", "config", "--file", ".gitmodules", "--get", f"submodule.{name}.url"], tree, None,
                         seconds_limit).stdout.strip()
    if not url.startswith(("./", "../")):
        return url
    origin = capture_within(["git", "config", "--get", "remote.origin.url"], tree, None, seconds_limit).stdout.strip()
    return resolved_against(url, origin or str(tree))


def resolved_against(url: str, base: str) -> str:
    """The relative url as git resolves it against the base url: each `../` takes off the base's last component."""
    base = base.rstrip("/")
    while url.startswith(("./", "../")):
        if url.startswith("./"):
            url = url[2:]
            continue
        url = url[3:]
        head, separator, _ = base.rpartition("/")
        base = head if separator else base.rpartition(":")[0] + ":"
    return base + ("" if base.endswith(":") else "/") + url


def clone_from_main_checkout(tree: Path, counterpart: Path, seconds_limit: float) -> None:
    """Checks out each submodule of the tree that the counterpart, the same folder of the main checkout, has checked
    out, then does the same for the submodules inside it. The file transport is allowed for the clone because its url
    is the main checkout's own folder. The clone then names the url that the tree's own .gitmodules gives, not the one
    the main checkout configures, so a fetch of a commit the main checkout lacks goes where the tree says. That fetch
    and the checkout finish before the submodules inside are listed, because only a checked-out submodule has its
    .gitmodules. A submodule that the counterpart has not checked out is left for the plain update that follows."""
    for name, folder in submodules_of(tree, seconds_limit):
        held = counterpart / folder
        if not (held / ".git").exists():
            continue
        remote = declared_url(tree, name, seconds_limit)
        if not remote:
            continue
        held_git_dir = Path(run_within(["git", "rev-parse", "--absolute-git-dir"], held, None,
                                       seconds_limit).strip())
        capture_within(["git", "-c", "protocol.file.allow=always", "-c", f"submodule.{name}.url={held_git_dir.as_uri()}",
                        "submodule", "update", "--init", "--no-fetch", "--quiet", "--reference", str(held_git_dir),
                        "--", folder], tree, None, seconds_limit)
        if (tree / folder / ".git").exists():
            run_within(["git", "remote", "set-url", "origin", remote], tree / folder, None, seconds_limit)
            run_within(["git", "submodule", "update", "--init", "--quiet", "--", folder], tree, None, seconds_limit)
            clone_from_main_checkout(tree / folder, held, seconds_limit)


def cut_detached(path: Path, head: str, home: Path, main_tree: Path) -> None:
    """Cuts a detached worktree at the head, checks out its submodules and links the main checkout's private docs into
    it. When a private path clashes, it removes the worktree again and raises private_docs.ClashError."""
    hide_worktrees(main_tree)
    run(["git", "worktree", "add", "-q", "--detach", str(path), head], main_tree, None)
    check_out_submodules(path, main_tree, home)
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
