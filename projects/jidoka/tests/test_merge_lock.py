import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_land
from test_land import LANDING_TIMEOUT_SECONDS, LOCK_LINE_SECONDS, MESSAGE, PLUGIN, Bead, first_line_within, git

sys.path.insert(0, str(PLUGIN / "scripts"))

import merge_lock  # noqa: E402

POLL_SECONDS = 0.05
LONG_AGO_SECONDS = 3600


class AnotherRepo(test_land.LandingCase):
    """A second repo of the same name in a folder of its own, whose settings lie in the first repo's jidoka home."""

    @classmethod
    def in_home(cls, home: Path) -> "AnotherRepo":
        cls.setUpClass()
        cls.home = home
        cls.write_settings()
        other = cls()
        other.setUp()
        return other


class MergeLockCase(test_land.LandingCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.clear_locks)

    def clear_locks(self) -> None:
        for left in (self.home / "locks").glob("*"):
            left.unlink()

    def lock(self) -> Path:
        return merge_lock.lock_path(self.home, self.repo)

    def write_lock(self, path: Path, text: str) -> None:
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def gone_pid(self) -> int:
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        return gone.pid

    def landing(self, case: test_land.LandingCase, bead: Bead) -> subprocess.Popen:
        process = case.start_land(bead, MESSAGE)
        self.addCleanup(self.end, process)
        return process

    @staticmethod
    def end(process: subprocess.Popen) -> None:
        process.kill()
        process.communicate()

    def assert_lands(self, process: subprocess.Popen) -> None:
        _, err = process.communicate(timeout=LANDING_TIMEOUT_SECONDS)
        self.assertEqual(0, process.returncode, err)

    def landing_held_open_in_its_suite(self, bead: Bead) -> subprocess.Popen:
        self.hold_suite(bead, "shop")
        self.addCleanup(self.let_suite_go, bead, "shop")
        process = self.landing(self, bead)
        deadline = time.monotonic() + LOCK_LINE_SECONDS
        while not self.suite_runs_of(bead):
            self.assertIsNone(process.poll(), "the landing ended before its suite ran")
            self.assertLess(time.monotonic(), deadline, "the landing's suite never started")
            time.sleep(POLL_SECONDS)
        return process


class TwoRepoTests(MergeLockCase):
    def setUp(self):
        super().setUp()
        self.other = AnotherRepo.in_home(self.home)
        self.addCleanup(AnotherRepo.tearDownClass)

    def test_a_repo_lands_while_a_landing_of_another_repo_runs_its_suite(self):
        held = self.new_bead("pass")
        holding = self.landing_held_open_in_its_suite(held)

        done = self.other.land(self.other.new_bead("pass"), MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertNotIn("waiting for the merge lock", done.stdout)
        self.assertIsNone(holding.poll())
        self.let_suite_go(held, "shop")
        self.assert_lands(holding)

    def test_a_landing_clears_its_own_repos_dead_lock_and_leaves_the_live_lock_of_another_repo(self):
        gone = self.gone_pid()
        self.write_lock(self.lock(), json.dumps({"pid": gone, "bead": "shop-dead", "since": 1}))
        others = merge_lock.lock_path(self.home, self.other.repo)
        live = json.dumps({"pid": os.getpid(), "bead": "shop-live", "since": int(time.time())})
        self.write_lock(others, live)

        done = self.land(self.new_bead("pass"), MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn(f"held by process {gone}, which is gone", done.stdout)
        self.assertFalse(self.lock().exists())
        self.assertEqual(live, others.read_text(encoding="utf-8"))


class OneRepoTests(MergeLockCase):
    def test_two_landings_started_from_different_worktrees_of_a_repo_run_one_after_the_other(self):
        first, second = self.new_bead("pass"), self.new_bead("pass")
        holding = self.landing_held_open_in_its_suite(first)

        waiting = self.landing(self, second)
        line = first_line_within(waiting.stdout, LOCK_LINE_SECONDS) or ""

        self.assertIn("waiting for the merge lock", line)
        self.assertIn(first.id, line)
        self.assertEqual([], self.suite_runs_of(second))
        self.let_suite_go(first, "shop")
        self.assert_lands(holding)
        self.assert_lands(waiting)
        self.assertIn(f"greeting-{self.count - 1}-1.txt", self.suite_runs_of(second)[0]["files"])

    def test_the_lock_names_the_bead_that_lands_and_the_second_it_took_the_lock(self):
        bead = self.new_bead("pass")
        before = int(time.time())
        self.landing_held_open_in_its_suite(bead)

        claim = merge_lock.read_claim(self.lock())

        self.assertEqual(bead.id, claim.bead)
        self.assertTrue(claim.is_live())
        self.assertTrue(before <= claim.since <= int(time.time()), claim)

    def test_a_landing_waits_while_a_live_process_holds_the_lock_of_older_versions(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        shared = merge_lock.shared_lock_path(self.home)
        self.write_lock(shared, f"{os.getpid()}\n")

        process = self.landing(self, bead)
        line = first_line_within(process.stdout, LOCK_LINE_SECONDS) or ""

        self.assertIn(f"waiting for the merge lock at {shared}", line)
        self.assertIn(str(os.getpid()), line)
        self.assertIsNone(process.poll())
        self.assertFalse(self.lock().exists())
        self.assertEqual(head, git(self.repo, "rev-parse", "main"))
        shared.unlink()
        self.assert_lands(process)
        self.assertNotEqual(head, git(self.repo, "rev-parse", "main"))

    def test_the_lock_of_older_versions_stops_no_landing_and_stays_when_its_holder_is_gone(self):
        shared = merge_lock.shared_lock_path(self.home)
        left = f"{self.gone_pid()}\n"
        self.write_lock(shared, left)

        done = self.land(self.new_bead("pass"), MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(left, shared.read_text(encoding="utf-8"))

    def test_a_lock_with_no_readable_process_id_is_cleared_only_once_it_is_old(self):
        self.write_lock(self.lock(), "")
        self.assertIsNone(merge_lock.clear_dead(self.home, self.repo))
        long_ago = time.time() - LONG_AGO_SECONDS
        os.utime(self.lock(), (long_ago, long_ago))

        cleared = merge_lock.clear_dead(self.home, self.repo)

        self.assertIn("a process that recorded no id", cleared or "")
        self.assertFalse(self.lock().exists())

    def test_a_wait_that_ends_leaves_no_record_of_itself(self):
        self.write_lock(self.lock(), json.dumps({"pid": os.getpid(), "bead": "shop-live", "since": 1}))
        process = self.landing(self, self.new_bead("pass"))
        first_line_within(process.stdout, LOCK_LINE_SECONDS)
        self.assertEqual(1, len(merge_lock.waiting_files(self.lock())))

        self.lock().unlink()
        self.assert_lands(process)

        self.assertEqual([], merge_lock.waiting_files(self.lock()))


if __name__ == "__main__":
    unittest.main()
