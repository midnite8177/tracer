"""The merge lock of a repo, which landing, the acceptance gate, the merge gate and every other move of an epic branch
take before they move a branch.

Each repo has one, <jidoka-home>/locks/<key>.merge.lock, with the key that names the repo's settings file. The key
comes from the main worktree, so every worktree of the repo takes the same lock, and two repos never wait for each
other. The lock file holds a claim, a JSON object with
  pid    the id of the process that took the lock.
  bead   the bead or epic it merges.
  since  the second it took the lock, since the epoch.
A process that waits keeps the same record of itself beside the lock, <key>.merge.lock.waiting-<pid>, with `since` the
second its wait began, so that the status scripts can say which epic waits. It removes the record when the wait ends.
A process that is killed leaves its file behind, and a file whose process is gone counts as no claim.

jidoka 0.1.79 and older takes one lock for every repo, <jidoka-home>/locks/merge.lock, which holds only a process id. A
session on such a version can merge in any repo, so a taker also waits while a live process holds that lock. It never
takes or clears that lock. A session on an older version does not look at the repo's lock, so one that starts to merge
while the repo's lock is held does not wait for it.
"""
from __future__ import annotations

import glob
import json
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TextIO

import clock
import home_files
import processes
import settings_reader
from commands import CommandError, bd_show

POLL_SECONDS = 0.1
UNRECORDED_SECONDS = 60


@dataclass(frozen=True)
class Claim:
    """Who holds a lock, or waits for one, and since when. A lock file with no readable process id, which its holder
    has not written yet or never wrote, gives no pid. One that names no bead, such as the lock of older versions, gives
    no bead."""
    pid: int | None
    bead: str | None
    since: int

    def is_live(self) -> bool:
        """True while the process runs. A claim with no process id is live until it is older than UNRECORDED_SECONDS,
        which is longer than a live holder needs to write its id."""
        if self.pid is None:
            return time.time() - self.since <= UNRECORDED_SECONDS
        return processes.is_alive(self.pid)

    def holder(self) -> str:
        return f"process {self.pid}" if self.pid is not None else "a process that recorded no id"

    def held_for(self, now: int) -> str:
        return clock.age(max(0, now - self.since))


def lock_path(home: Path, main_tree: Path) -> Path:
    return home / "locks" / f"{settings_reader.settings_path(home, main_tree).stem}.merge.lock"


def shared_lock_path(home: Path) -> Path:
    """The one lock that jidoka 0.1.79 and older takes for every repo."""
    return home / "locks" / "merge.lock"


def read_claim(path: Path) -> Claim | None:
    """The claim the file holds, or None when there is no file. A file that gives no start was written when it was
    last changed."""
    try:
        text = path.read_text(encoding="utf-8")
        written = int(path.stat().st_mtime)
    except OSError:
        return None
    try:
        held = json.loads(text)
    except ValueError:
        held = None
    fields = held if isinstance(held, dict) else {"pid": held}
    pid, bead, since = fields.get("pid"), fields.get("bead"), fields.get("since")
    return Claim(pid if isinstance(pid, int) else None, bead if isinstance(bead, str) else None,
                 since if isinstance(since, int) else written)


def live_claim(path: Path) -> Claim | None:
    claim = read_claim(path)
    return claim if claim is not None and claim.is_live() else None


def blocking(home: Path, main_tree: Path) -> tuple[Path, Claim] | None:
    """The lock a taker of the repo's merge lock waits on now, with its live holder, or None when nothing holds it
    up."""
    for path in (shared_lock_path(home), lock_path(home, main_tree)):
        claim = live_claim(path)
        if claim is not None:
            return path, claim
    return None


def clear_dead(home: Path, main_tree: Path) -> str | None:
    """Removes the repo's lock when its holder is gone, and returns a line saying so; None when it is free or held.

    The process that took the lock may have been killed before it could remove the file. The claim is read again just
    before the removal, so a lock that another waiter took over in the meantime stays."""
    lock = lock_path(home, main_tree)
    claim = read_claim(lock)
    if claim is None or claim.is_live() or read_claim(lock) != claim:
        return None
    lock.unlink(missing_ok=True)
    return f"the merge lock at {lock} was held by {claim.holder()}, which is gone, so it is cleared"


def try_take(home: Path, main_tree: Path, bead: str) -> bool:
    """Creates the lock file exclusively and writes the claim. The shared lock is read once more after that, and a
    process that took it in the meantime gets the repo's lock given back."""
    shared, lock = shared_lock_path(home), lock_path(home, main_tree)
    if live_claim(shared) is not None:
        return False
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(asdict(Claim(os.getpid(), bead, clock.now()))))
    if live_claim(shared) is not None:
        lock.unlink(missing_ok=True)
        return False
    return True


def waiting_files(lock: Path) -> list[Path]:
    return [Path(found) for found in sorted(glob.glob(f"{glob.escape(str(lock))}.waiting-*"))]


@contextmanager
def recorded_wait(lock: Path, bead: str) -> Iterator[None]:
    """Keeps the record of this process's wait while the block runs, and removes the records that killed processes
    left."""
    for left in waiting_files(lock):
        claim = read_claim(left)
        if claim is not None and not claim.is_live():
            left.unlink(missing_ok=True)
    name = f"{lock.name}.waiting-{os.getpid()}"
    home_files.write_in_home(lock.parent, name, json.dumps(asdict(Claim(os.getpid(), bead, clock.now()))))
    try:
        yield
    finally:
        (lock.parent / name).unlink(missing_ok=True)


def wait_and_take(home: Path, main_tree: Path, bead: str, say_on: TextIO) -> None:
    """Polls until the lock is taken, and says on `say_on` once for each holder that it waits, and for each dead
    holder's lock that it clears it."""
    announced: Claim | None = None
    while not try_take(home, main_tree, bead):
        cleared = clear_dead(home, main_tree)
        if cleared is not None:
            print(cleared, file=say_on, flush=True)
            continue
        blocked = blocking(home, main_tree)
        if blocked is not None and blocked[1] != announced:
            path, announced = blocked
            for_bead = f" for {announced.bead}" if announced.bead is not None else ""
            print(f"waiting for the merge lock at {path}, held by {announced.holder()}{for_bead} for "
                  f"{announced.held_for(clock.now())}", file=say_on, flush=True)
        time.sleep(POLL_SECONDS)


@contextmanager
def merge_locked(home: Path, main_tree: Path, bead: str, say_on: TextIO) -> Iterator[None]:
    """Holds the repo's merge lock for the block, for the bead or epic it merges. `main_tree` is the repo's main
    worktree. A caller that prints a JSON document on stdout passes stderr, because the document must have no other
    line in it."""
    lock = lock_path(home, main_tree)
    lock.parent.mkdir(parents=True, exist_ok=True)
    if not try_take(home, main_tree, bead):
        with recorded_wait(lock, bead):
            wait_and_take(home, main_tree, bead, say_on)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def named(bead: str, main_tree: Path) -> str:
    """The bead by its title with its id after it, or by its id alone when bd does not give it."""
    try:
        shown = bd_show(bead, main_tree)
    except CommandError:
        shown = None
    title = (shown or {}).get("title")
    return f"{title} ({bead})" if title else bead


def wait_of(beads: set[str], home: Path, main_tree: Path, now: int) -> str | None:
    """What holds up a merge of one of the beads, in words for the human: which bead or epic holds the merge lock and
    for how long. None when no live process waits to merge one of them, or nothing holds it up any more. It asks bd
    for the holder's title only when there is one to name."""
    waiting = [live_claim(path) for path in waiting_files(lock_path(home, main_tree))]
    if not any(claim is not None and claim.bead in beads for claim in waiting):
        return None
    blocked = blocking(home, main_tree)
    if blocked is None:
        return None
    _, claim = blocked
    if claim.bead is not None:
        who = f"{named(claim.bead, main_tree)}, {claim.holder()}"
    else:
        who = f"{claim.holder()} of a session on an older jidoka, which locks every repo and names no bead"
    return f"waiting for the merge lock, held for {claim.held_for(now)} by {who}"
