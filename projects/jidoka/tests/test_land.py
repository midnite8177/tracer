import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jidoka_fixture as fixture  # noqa: E402

PLUGIN = fixture.PROJECT / "plugin" / "jidoka"
LAUNCHER = PLUGIN / "bin" / "jidoka-run"
LAND = PLUGIN / "scripts" / "land.py"
sys.path.insert(0, str(PLUGIN / "scripts"))

import merge_lock  # noqa: E402

MESSAGE = "Add the greeting\n\nThe greeting is printed once at startup."
DIRTY_EXIT_CODE = 3
PARTLY_LANDED_EXIT_CODE = 4
FULL_SUITE_FAILED_EXIT_CODE = 5
LOCK_LINE_SECONDS = 30
LANDING_TIMEOUT_SECONDS = 120

RUNNER = """\
import sys
with open(sys.argv[1], "a", encoding="utf-8") as marker:
    marker.write("ran\\n")
print("runner output", sys.argv[2])
sys.exit(int(sys.argv[2]))
"""

SUITE_RUNNER = """\
import json, os, sys, time
from pathlib import Path
folder, suite = Path(sys.argv[1]), sys.argv[2]
tree = Path.cwd()
with open(folder / f"{tree.name}.log", "a", encoding="utf-8") as log:
    log.write(json.dumps({"suite": suite, "args": sys.argv[3:], "cwd": str(tree),
                          "files": sorted(os.listdir(tree))}) + "\\n")
while (folder / f"hold-{suite}-{tree.name}").exists():
    time.sleep(0.05)
code_file = folder / f"exit-{suite}-{tree.name}"
code = int(code_file.read_text(encoding="utf-8")) if code_file.exists() else 0
print(f"{suite} suite output {code}")
sys.exit(code)
"""


BD_WRAPPER = """\
import subprocess, sys
args = sys.argv[1:]
if args[:1] == [{subcommand!r}]:
    if {garbage!r}:
        print("this is not json")
        sys.exit(0)
    print("the wrapper refuses this call", file=sys.stderr)
    sys.exit(1)
sys.exit(subprocess.run([{bd!r}, *args]).returncode)
"""


@dataclass(frozen=True)
class Bead:
    id: str
    branch: str
    worktree: Path
    marker: Path


def git(repo: Path, *args: str) -> str:
    return fixture.run(["git", *args], repo).strip()


def first_line_within(stream, seconds: float) -> str | None:
    """Reads one line from the stream, or returns None when none arrives in time."""
    lines: list[str] = []
    reader = threading.Thread(target=lambda: lines.append(stream.readline()), daemon=True)
    reader.start()
    reader.join(seconds)
    return lines[0] if lines else None


class LandingCase(unittest.TestCase):
    """The shop repo, its repo settings, the fake bd first on the landing script's PATH, and the helpers of the landing
    tests; each subclass sets up its own."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name).resolve()
        cls.home = cls.root / "jidoka-home"
        cls.home.mkdir()
        (cls.home / "python").write_text(sys.executable + "\n", encoding="utf-8")
        cls.runner = cls.root / "runner.py"
        cls.runner.write_text(RUNNER, encoding="utf-8")
        cls.suite_runner = cls.root / "suite_runner.py"
        cls.suite_runner.write_text(SUITE_RUNNER, encoding="utf-8")
        cls.suite_runs = cls.root / "suite-runs"
        cls.suite_runs.mkdir()
        cls.bare_home = cls.root / "jidoka-home-without-settings"
        cls.bare_home.mkdir()
        (cls.bare_home / "python").write_text(sys.executable + "\n", encoding="utf-8")

        cls.repo = cls.root / "shop"
        fixture.init_repo(cls.repo)
        (cls.repo / "README.md").write_text("shop\n", encoding="utf-8")
        fixture.git_commit_all(cls.repo, "Start")
        git(cls.repo, "branch", "-M", "main")
        cls.bin = cls.root / "bin"
        cls.bd = str(fixture.add_fake_beads(cls.repo, cls.bin))
        cls.write_settings()
        cls.count = 0

    def setUp(self):
        self.bd_in_front: Path | None = None
        self.jidoka_home = self.home

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def suite_command(cls, suite: str) -> str:
        return f'"{sys.executable}" "{cls.suite_runner}" "{cls.suite_runs}" {suite}'

    @classmethod
    def apps(cls) -> list[dict]:
        return [
            {"name": "shop", "kind": "program", "way_in": "its command line", "build": None,
             "run": None, "test": cls.suite_command("shop"), "test_full": None, "test_target": "-k <name>",
             "hand_run": []},
            {"name": "kiosk", "kind": "library", "way_in": "its public API", "build": "true",
             "run": None, "test": cls.suite_command("kiosk"), "test_full": None, "test_target": "-k <name>",
             "hand_run": []},
        ]

    @classmethod
    def write_settings(cls) -> None:
        settings = {
            "lap_test_scope": "targeted",
            "worker_commands": [],
            "slot_use": None,
            "lap_limit": 3,
            "apps": cls.apps(),
        }
        fixture.write_repo_settings(cls.repo, cls.home, settings)

    def new_bead(self, tests_result: str | None) -> Bead:
        return self.new_bead_described(tests_result, "")

    def new_bead_described(self, tests_result: str | None, description: str) -> Bead:
        """A bead with a branch and a worktree that adds two files; tests_result None records no tests.

        The recorded command marks the bead's marker file each time it runs.
        """
        type(self).count += 1
        n = type(self).count
        created = json.loads(fixture.run([self.bd, "create", "--title", f"Greeting {n}", "--type=task",
                                          "--description", description, "--json"], self.repo))
        bead_id = created["id"]
        marker = self.root / f"marker-{n}"
        command = f'"{sys.executable}" "{self.runner}" "{marker}" 0'
        if tests_result is not None:
            fixture.run([self.bd, "update", bead_id,
                         "--set-metadata", f"tests.command={command}",
                         "--set-metadata", f"tests.base={git(self.repo, 'rev-parse', 'main')}",
                         "--set-metadata", f"tests.result={tests_result}"], self.repo)
        branch = f"bead-{n}"
        worktree = self.root / f"shop-{n}"
        git(self.repo, "worktree", "add", "-q", "-b", branch, str(worktree))
        for step in (1, 2):
            (worktree / f"greeting-{n}-{step}.txt").write_text(f"hello {step}\n", encoding="utf-8")
            fixture.git_commit_all(worktree, f"Work in progress {step}")
        return Bead(bead_id, branch, worktree, marker)

    def put_bd_in_front(self, subcommand: str, garbage: bool) -> None:
        """Puts a bd first on the PATH that passes every call to the fake bd except the subcommand named.

        That one call prints garbage when garbage is true and fails otherwise.
        """
        folder = self.root / f"bd-in-front-{type(self).count}-{subcommand}"
        folder.mkdir()
        wrapper = folder / "bd"
        fixture.write_executable(wrapper, f"#!{sys.executable}\n" +
                                 BD_WRAPPER.format(subcommand=subcommand, garbage=garbage, bd=self.bd))
        self.bd_in_front = folder

    def start_land(self, bead: Bead, message: str) -> subprocess.Popen:
        path = fixture.path_with(self.bin)
        if self.bd_in_front is not None:
            path = str(self.bd_in_front) + os.pathsep + path
        env = {**os.environ, "JIDOKA_HOME": str(self.jidoka_home), "PATH": path}
        inside_repo = bead.worktree if bead.worktree.exists() else self.repo
        command = fixture.launch_command(LAUNCHER, [
            str(LAND), "--repo", str(inside_repo), "--bead", bead.id, "--branch", bead.branch,
            "--worktree", str(bead.worktree), "--message", message, "--jidoka-home", str(self.jidoka_home)])
        return subprocess.Popen(command,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                env=env, cwd=self.root)

    def land(self, bead: Bead, message: str) -> subprocess.CompletedProcess:
        process = self.start_land(bead, message)
        out, err = process.communicate(timeout=LANDING_TIMEOUT_SECONDS)
        return subprocess.CompletedProcess(process.args, process.returncode, out, err)

    def clean_main_checkout(self) -> None:
        git(self.repo, "reset", "-q", "--hard", "HEAD")
        git(self.repo, "clean", "-fdq")

    def shown(self, bead_id: str) -> dict:
        return json.loads(fixture.run([self.bd, "show", bead_id, "--json"], self.repo))[0]

    def move_main(self, name: str, text: str) -> str:
        """Commits a file directly on main, as other work landing would, and returns main's new head."""
        (self.repo / name).write_text(text, encoding="utf-8")
        fixture.git_commit_all(self.repo, f"Add {name}")
        return git(self.repo, "rev-parse", "main")

    def tip(self, bead: Bead) -> str:
        return git(self.repo, "rev-parse", bead.branch)

    def assert_nothing_landed(self, bead: Bead, head: str) -> None:
        self.assertEqual(head, git(self.repo, "rev-parse", "main"))
        self.assertTrue(bead.worktree.is_dir())
        self.assertIn(bead.branch, git(self.repo, "branch", "--list"))
        self.assertEqual("open", self.shown(bead.id)["status"])
        self.assertFalse(merge_lock.lock_path(self.home, self.repo).exists())

    def main_count(self) -> int:
        return int(git(self.repo, "rev-list", "--count", "main"))

    def fail_suite(self, bead: Bead, suite: str, exit_code: int) -> None:
        (self.suite_runs / f"exit-{suite}-{bead.worktree.name}").write_text(str(exit_code), encoding="utf-8")

    def hold_suite(self, bead: Bead, suite: str) -> None:
        """Makes the suite run on in the bead's worktree until `let_suite_go`."""
        (self.suite_runs / f"hold-{suite}-{bead.worktree.name}").touch()

    def let_suite_go(self, bead: Bead, suite: str) -> None:
        (self.suite_runs / f"hold-{suite}-{bead.worktree.name}").unlink(missing_ok=True)

    def suite_runs_of(self, bead: Bead) -> list[dict]:
        log = self.suite_runs / f"{bead.worktree.name}.log"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


class LandingTests(LandingCase):
    def test_landing_puts_the_branch_on_main_as_one_commit_with_the_given_message(self):
        bead = self.new_bead("pass")
        before = self.main_count()

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(before + 1, self.main_count())
        self.assertEqual("", git(self.repo, "rev-list", "--merges", "main"))
        self.assertEqual(MESSAGE, git(self.repo, "log", "-1", "--format=%B", "main"))
        self.assertTrue((self.repo / f"greeting-{self.count}-1.txt").is_file())
        self.assertTrue((self.repo / f"greeting-{self.count}-2.txt").is_file())
        self.assertIn(git(self.repo, "rev-parse", "main"), done.stdout)

    def test_landing_commits_a_message_longer_than_windows_runs_on_a_command(self):
        bead = self.new_bead("pass")
        message = "\n".join(f"The pass {number} changed the greeting." for number in range(1500))
        self.assertGreater(len(message), 40_000)

        done = self.land(bead, message)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(message, git(self.repo, "log", "-1", "--format=%B", "main"))

    def test_landing_closes_the_bead_naming_the_commit_and_removes_its_worktree_and_branch(self):
        bead = self.new_bead("pass")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        shown = self.shown(bead.id)
        self.assertEqual("closed", shown["status"])
        self.assertEqual(f"{git(self.repo, 'rev-parse', 'main')}: Add the greeting", shown["close_reason"])
        self.assertFalse(bead.worktree.exists())
        self.assertNotIn(bead.branch, git(self.repo, "branch", "--list"))
        self.assertNotIn(str(bead.worktree), git(self.repo, "worktree", "list"))

    def test_landing_prints_only_the_sha_when_no_app_has_hand_run_tests(self):
        bead = self.new_bead("pass")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(git(self.repo, "rev-parse", "main"), done.stdout.splitlines()[-1])
        self.assertNotIn("Hand-run", done.stdout + done.stderr)

    def test_landing_names_no_skipped_app_when_every_app_has_a_test_command(self):
        bead = self.new_bead("pass")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertNotIn("No tests for", done.stdout + done.stderr)

    def test_a_branch_with_no_work_of_its_own_on_main_is_not_taken_for_a_landed_one(self):
        bead = self.new_bead("pass")
        git(bead.worktree, "reset", "--hard", "-q", "main")
        head = git(self.repo, "rev-parse", "main")

        done = self.land(bead, "Land nothing at all")

        self.assertNotEqual(0, done.returncode)
        self.assertEqual(head, git(self.repo, "rev-parse", "main"))
        self.assertEqual("open", self.shown(bead.id)["status"])


TRAILER = "Co-Authored-By: Claude <noreply@anthropic.com>"
ATTRIBUTED = f"{MESSAGE}\n\n{TRAILER}"


class AttributionTests(LandingCase):
    def keep_attribution(self, kept: bool) -> None:
        kept_home = self.root / f"jidoka-home-attribution-{self.count}"
        shutil.copytree(self.home, kept_home)
        [stored] = (kept_home / "repos").iterdir()
        settings = json.loads(stored.read_text(encoding="utf-8"))
        settings["commit_attribution"] = kept
        stored.write_text(json.dumps(settings), encoding="utf-8")
        self.jidoka_home = kept_home

    def test_a_repo_with_no_attribution_setting_lands_the_message_without_its_attribution_trailer(self):
        bead = self.new_bead("pass")

        done = self.land(bead, ATTRIBUTED)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(MESSAGE, git(self.repo, "log", "-1", "--format=%B", "main"))

    def test_a_repo_whose_settings_ask_for_attribution_lands_the_message_with_its_trailer(self):
        bead = self.new_bead("pass")
        self.keep_attribution(True)

        done = self.land(bead, ATTRIBUTED)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(ATTRIBUTED, git(self.repo, "log", "-1", "--format=%B", "main"))

    def test_a_repo_whose_settings_refuse_attribution_drops_every_trailer_and_keeps_the_rest_of_the_message(self):
        bead = self.new_bead("pass")
        self.keep_attribution(False)
        message = (f"{MESSAGE}\n\nReviewed-by: Sam <sam@example.com>\n"
                   f"co-authored-by: Ann <ann@example.com>\n{TRAILER}")

        done = self.land(bead, message)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(f"{MESSAGE}\n\nReviewed-by: Sam <sam@example.com>",
                         git(self.repo, "log", "-1", "--format=%B", "main"))


class RefusedMessageTests(LandingCase):
    def test_a_message_that_holds_the_beads_own_id_is_refused_before_anything_changes(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        tip = self.tip(bead)

        done = self.land(bead, f"Add the greeting for {bead.id}")

        self.assertNotEqual(0, done.returncode)
        self.assertIn(bead.id, done.stderr)
        self.assert_nothing_landed(bead, head)
        self.assertEqual(tip, self.tip(bead))

    def test_a_message_that_holds_the_id_of_another_bead_in_the_tracker_is_refused(self):
        bead = self.new_bead("pass")
        other = json.loads(fixture.run([self.bd, "create", "--title", "Another", "--type=task", "--json"],
                                       self.repo))["id"]
        head = git(self.repo, "rev-parse", "main")
        tip = self.tip(bead)

        done = self.land(bead, f"Follow up on {other}")

        self.assertNotEqual(0, done.returncode)
        self.assertIn(other, done.stderr)
        self.assert_nothing_landed(bead, head)
        self.assertEqual(tip, self.tip(bead))

    def test_a_message_that_holds_the_id_of_a_closed_bead_is_refused(self):
        bead = self.new_bead("pass")
        other = json.loads(fixture.run([self.bd, "create", "--title", "Finished", "--type=task", "--json"],
                                       self.repo))["id"]
        fixture.run([self.bd, "close", other, "--reason", "done"], self.repo)

        done = self.land(bead, f"Follow up on {other}")

        self.assertNotEqual(0, done.returncode)
        self.assertIn(other, done.stderr)

    def test_an_empty_message_is_refused_before_anything_changes(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")

        done = self.land(bead, "  \n")

        self.assertNotEqual(0, done.returncode)
        self.assertIn("message is empty", done.stderr)
        self.assert_nothing_landed(bead, head)


class AcceptedMessageTests(LandingCase):
    def test_a_message_with_a_word_shaped_like_an_id_that_is_not_a_bead_is_accepted(self):
        bead = self.new_bead("pass")
        prefix = bead.id.rsplit("-", 1)[0]

        done = self.land(bead, f"Fix the {prefix}-ui layout")

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(f"Fix the {prefix}-ui layout", git(self.repo, "log", "-1", "--format=%B", "main"))

    def test_a_message_whose_first_line_is_blank_closes_the_bead_with_its_first_written_line(self):
        bead = self.new_bead("pass")

        done = self.land(bead, "\n\nAdd the greeting\n\nMore detail.")

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(f"{git(self.repo, 'rev-parse', 'main')}: Add the greeting",
                         self.shown(bead.id)["close_reason"])

    def test_a_message_with_hyphenated_words_that_are_not_bead_ids_is_accepted(self):
        bead = self.new_bead("pass")

        done = self.land(bead, "Make the read-only flag work with a built-in default")

        self.assertEqual(0, done.returncode, done.stderr)


class RecordedTestsAndSettingsTests(LandingCase):
    def test_a_bead_with_no_recorded_tests_is_refused_and_main_is_unchanged(self):
        bead = self.new_bead(None)
        head = git(self.repo, "rev-parse", "main")
        tip = self.tip(bead)

        done = self.land(bead, MESSAGE)

        self.assertNotEqual(0, done.returncode)
        self.assertIn("no tests", done.stderr)
        self.assert_nothing_landed(bead, head)
        self.assertEqual(tip, self.tip(bead))

    def test_the_refusal_for_a_bead_with_no_recorded_tests_says_how_to_record_that_none_apply(self):
        bead = self.new_bead(None)

        done = self.land(bead, MESSAGE)

        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("--none", done.stderr)

    def test_a_bead_recorded_as_reaching_no_apps_tests_lands_after_the_full_suite(self):
        bead = self.new_bead(None)
        self.record_no_tests_apply(bead, "only the CI workflow and a README changed")
        head = git(self.repo, "rev-parse", "main")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertNotEqual(head, git(self.repo, "rev-parse", "main"))
        self.assertNotEqual([], self.suite_runs_of(bead))

    def test_a_bead_recorded_as_reaching_no_apps_tests_without_a_reason_is_refused(self):
        bead = self.new_bead(None)
        self.record_no_tests_apply(bead, "")
        head = git(self.repo, "rev-parse", "main")

        done = self.land(bead, MESSAGE)

        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("no reason", done.stderr)
        self.assert_nothing_landed(bead, head)

    def record_no_tests_apply(self, bead: Bead, reason: str) -> None:
        fixture.run([self.bd, "update", bead.id,
                     "--set-metadata", f"tests.base={git(self.repo, 'rev-parse', 'main')}",
                     "--set-metadata", "tests.result=none",
                     "--set-metadata", f"tests.reason={reason}"], self.repo)

    def test_a_bead_whose_recorded_tests_failed_is_refused_and_main_is_unchanged(self):
        bead = self.new_bead("fail")
        head = git(self.repo, "rev-parse", "main")
        tip = self.tip(bead)

        done = self.land(bead, MESSAGE)

        self.assertNotEqual(0, done.returncode)
        self.assertIn("did not pass", done.stderr)
        self.assert_nothing_landed(bead, head)
        self.assertEqual(tip, self.tip(bead))

    def test_a_repo_with_no_settings_is_refused_with_a_pointer_to_onboarding_and_nothing_lands(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        tip = self.tip(bead)
        self.jidoka_home = self.bare_home

        done = self.land(bead, MESSAGE)

        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("/jidoka:onboard", done.stderr)
        self.assertEqual([], self.suite_runs_of(bead))
        self.assert_nothing_landed(bead, head)
        self.assertEqual(tip, self.tip(bead))

    def use_a_home_whose_apps_have(self, changed: dict[int, dict]) -> None:
        """Changes the stored settings of the apps at the given positions in a copy of the home, as a person edits
        them without onboarding the repo again."""
        changed_home = self.root / f"jidoka-home-with-changed-apps-{self.count}"
        shutil.copytree(self.home, changed_home)
        [stored] = (changed_home / "repos").iterdir()
        settings = json.loads(stored.read_text(encoding="utf-8"))
        for position, changes in changed.items():
            settings["apps"][position].update(changes)
        stored.write_text(json.dumps(settings), encoding="utf-8")
        self.jidoka_home = changed_home

    NO_TESTS = {"test": None, "test_full": None, "test_target": None}

    def test_landing_runs_a_test_command_that_was_changed_in_the_settings_without_onboarding_again(self):
        bead = self.new_bead("pass")
        self.use_a_home_whose_apps_have({0: {"test": self.suite_command("shop-changed")}})

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["shop-changed", "kiosk"], [run["suite"] for run in self.suite_runs_of(bead)])

    def test_a_full_suite_command_that_runs_past_its_apps_seconds_limit_is_ended_and_nothing_lands(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        slow = f'"{sys.executable}" -c "import time; time.sleep(60)"'
        self.use_a_home_whose_apps_have({0: {"test": slow, "suite_seconds_limit": 1}})
        started = time.monotonic()

        done = self.land(bead, MESSAGE)

        self.assertEqual(FULL_SUITE_FAILED_EXIT_CODE, done.returncode, done.stderr)
        self.assertLess(time.monotonic() - started, LOCK_LINE_SECONDS)
        self.assertIn(slow, done.stderr)
        self.assert_nothing_landed(bead, head)

    def test_landing_names_an_app_whose_test_command_was_taken_out_of_the_settings_without_onboarding_again(self):
        bead = self.new_bead_described("pass", "The change is in the shop app.")
        self.use_a_home_whose_apps_have({0: self.NO_TESTS})

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("No tests for shop: it has no test command, so landing runs no suite for it.",
                      done.stdout.splitlines())
        self.assertEqual(["kiosk"], [run["suite"] for run in self.suite_runs_of(bead)])

    def test_landing_lists_a_hand_run_group_that_was_added_to_the_settings_without_onboarding_again(self):
        bead = self.new_bead("pass")
        group = {"name": "window tests", "exclusion": "--exclude windows", "command": "run the windows tests",
                 "reason": "they take keyboard focus"}
        self.use_a_home_whose_apps_have({0: {"hand_run": [group]}})

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["  shop, window tests: they take keyboard focus", "    run the windows tests"],
                         done.stdout.splitlines()[-2:])

    def test_settings_in_which_no_app_has_a_test_command_are_refused_with_a_pointer_to_onboarding(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        self.use_a_home_whose_apps_have({0: self.NO_TESTS, 1: self.NO_TESTS})

        done = self.land(bead, MESSAGE)

        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("no app", done.stderr)
        self.assertIn("/jidoka:onboard", done.stderr)
        self.assertEqual([], self.suite_runs_of(bead))
        self.assert_nothing_landed(bead, head)


class FullSuiteTests(LandingCase):
    def test_landing_runs_every_apps_full_suite_once_in_app_order_on_the_branch_rebased_on_main(self):
        bead = self.new_bead("pass")
        moved_file = f"other-{self.count}.txt"
        moved = self.move_main(moved_file, "other work\n")
        before = self.main_count()

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        runs = self.suite_runs_of(bead)
        self.assertEqual(["shop", "kiosk"], [run["suite"] for run in runs])
        for run in runs:
            self.assertEqual(str(bead.worktree), run["cwd"])
            self.assertIn(moved_file, run["files"])
            self.assertIn(f"greeting-{self.count}-1.txt", run["files"])
        self.assertEqual(before + 1, self.main_count())
        self.assertEqual(moved, git(self.repo, "rev-parse", "main~1"))
        self.assertEqual("", git(self.repo, "rev-list", "--merges", "main"))

    def test_the_full_suite_runs_even_when_main_has_not_moved_since_the_recorded_run(self):
        bead = self.new_bead("pass")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["shop", "kiosk"], [run["suite"] for run in self.suite_runs_of(bead)])

    def test_landing_does_not_run_the_recorded_targeted_command_again(self):
        bead = self.new_bead("pass")
        self.move_main(f"other-{self.count}.txt", "other work\n")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertFalse(bead.marker.exists())

    def test_when_one_apps_full_suite_fails_nothing_lands_and_the_refusal_names_its_command_and_output(self):
        bead = self.new_bead("pass")
        moved = self.move_main(f"other-{self.count}.txt", "other work\n")
        self.fail_suite(bead, "shop", 1)

        done = self.land(bead, MESSAGE)

        self.assertEqual(FULL_SUITE_FAILED_EXIT_CODE, done.returncode, done.stderr)
        self.assertEqual(["shop", "kiosk"], [run["suite"] for run in self.suite_runs_of(bead)])
        self.assertIn(self.suite_command("shop"), done.stderr)
        self.assertIn("shop suite output 1", done.stderr)
        self.assertNotIn(self.suite_command("kiosk"), done.stderr)
        self.assert_nothing_landed(bead, moved)

    def test_when_every_apps_full_suite_fails_the_refusal_names_each_failing_command_with_its_output(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        self.fail_suite(bead, "shop", 1)
        self.fail_suite(bead, "kiosk", 2)

        done = self.land(bead, MESSAGE)

        self.assertEqual(FULL_SUITE_FAILED_EXIT_CODE, done.returncode, done.stderr)
        for command, output in ((self.suite_command("shop"), "shop suite output 1"),
                                (self.suite_command("kiosk"), "kiosk suite output 2")):
            self.assertIn(command, done.stderr)
            self.assertIn(output, done.stderr)
        self.assert_nothing_landed(bead, head)


class ChosenSuiteTests(LandingCase):
    """Landing in a repo whose settings say which files each app owns. The kiosk depends on the shop, and the till on
    the kiosk."""

    @classmethod
    def apps(cls) -> list[dict]:
        shop, kiosk = super().apps()
        return [{**shop, "paths": ["shop/**"]},
                {**kiosk, "paths": ["kiosk/**"], "depends_on": ["shop"]},
                {**kiosk, "name": "till", "test": cls.suite_command("till"), "paths": ["till/**"],
                 "depends_on": ["kiosk"]},
                {**kiosk, "name": "editor", "test": cls.suite_command("editor"), "paths": ["editor/**"]}]

    @classmethod
    def write_settings(cls) -> None:
        fixture.write_repo_settings(cls.repo, cls.home, {
            "lap_test_scope": "targeted", "worker_commands": [], "slot_use": None, "lap_limit": 3,
            "apps": cls.apps(), "docs_only": ["**/*.md", "greeting-*.txt"]})

    def bead_that_changes(self, *paths: str) -> Bead:
        """A bead whose branch adds the paths, beside the greeting files, which are docs in this repo."""
        bead = self.new_bead("pass")
        for path in paths:
            file = bead.worktree / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(f"{bead.branch}\n", encoding="utf-8")
        if paths:
            fixture.git_commit_all(bead.worktree, "Change the apps")
        return bead

    def comments(self, bead: Bead) -> list[str]:
        return [each["text"] for each in json.loads(fixture.run([self.bd, "comments", bead.id, "--json"], self.repo))]

    def assert_landed_with(self, bead: Bead, suites: list[str], account: list[str]) -> None:
        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(suites, [run["suite"] for run in self.suite_runs_of(bead)])
        self.assertEqual([*account, *(f"running: {self.suite_command(suite)}" for suite in suites),
                          git(self.repo, "rev-parse", "main")], done.stdout.splitlines())
        self.assertEqual(["\n".join(account)], [text.rstrip("\n") for text in self.comments(bead)])

    def test_landing_runs_the_suites_of_the_apps_the_diff_reaches_and_of_their_dependents_and_records_the_choice(self):
        self.assert_landed_with(
            self.bead_that_changes(f"shop/a-{self.count}.py"), ["shop", "kiosk", "till"],
            ["Landing runs the suites of the apps the diff reaches.", "",
             "- Runs shop: the diff changes its files",
             "- Runs kiosk: it depends on shop",
             "- Runs till: it depends on shop",
             "- Skips editor: the diff changes no file of it or of an app it depends on"])

    def test_landing_runs_every_suite_when_a_changed_file_matches_no_app(self):
        unowned = f"build-{self.count}.props"
        self.assert_landed_with(
            self.bead_that_changes(f"editor/b-{self.count}.py", unowned),
            ["shop", "kiosk", "till", "editor"],
            [f"Landing runs every suite, because no app's paths match {unowned}.", "",
             "- Runs: shop, kiosk, till, editor"])

    def test_landing_runs_no_suite_for_a_diff_that_changes_only_docs(self):
        skipped = "the diff changes no file of it or of an app it depends on"
        self.assert_landed_with(
            self.bead_that_changes(f"shop/notes-{self.count}.md"), [],
            ["Landing runs no suite, because the diff reaches no app that has one.", "",
             *(f"- Skips {app}: {skipped}" for app in ("shop", "kiosk", "till", "editor"))])

    def test_files_that_main_gained_since_the_branch_left_it_reach_no_app(self):
        bead = self.bead_that_changes(f"editor/c-{self.count}.py")
        (self.repo / "shop").mkdir(exist_ok=True)
        self.move_main(f"shop/other-{self.count}.py", "other work\n")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["editor"], [run["suite"] for run in self.suite_runs_of(bead)])

    def test_a_file_moved_from_one_app_to_another_reaches_both(self):
        (self.repo / "shop").mkdir(exist_ok=True)
        moved = f"moved-{self.count}.py"
        self.move_main(f"shop/{moved}", "a file long enough for git to see the move\n")
        bead = self.bead_that_changes()
        (bead.worktree / "editor").mkdir(exist_ok=True)
        git(bead.worktree, "mv", f"shop/{moved}", f"editor/{moved}")
        fixture.git_commit_all(bead.worktree, "Move the file")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["shop", "kiosk", "till", "editor"], [run["suite"] for run in self.suite_runs_of(bead)])

    def test_a_chosen_suite_that_fails_lands_nothing(self):
        bead = self.bead_that_changes(f"shop/d-{self.count}.py")
        head = git(self.repo, "rev-parse", "main")
        self.fail_suite(bead, "till", 1)

        done = self.land(bead, MESSAGE)

        self.assertEqual(FULL_SUITE_FAILED_EXIT_CODE, done.returncode, done.stderr)
        self.assertIn("till suite output 1", done.stderr)
        self.assert_nothing_landed(bead, head)

    def test_a_choice_that_cannot_be_recorded_on_the_bead_stops_the_landing_before_any_suite_runs(self):
        bead = self.bead_that_changes(f"shop/e-{self.count}.py")
        head = git(self.repo, "rev-parse", "main")
        self.put_bd_in_front("comment", False)

        done = self.land(bead, MESSAGE)

        self.assertEqual(1, done.returncode, done.stderr)
        self.assertEqual([], self.suite_runs_of(bead))
        self.assert_nothing_landed(bead, head)


class HandRunTests(LandingCase):
    @classmethod
    def apps(cls) -> list[dict]:
        shop, kiosk = super().apps()
        shop["test_full"] = "--exclude windows"
        shop["test_target"] = "-k <name> --exclude windows"
        shop["hand_run"] = [{"name": "window tests", "exclusion": "--exclude windows",
                             "command": cls.marker_command("windows"), "reason": "they take keyboard focus"}]
        kiosk["test"] = f"{cls.suite_command('kiosk')} tests/"
        kiosk["hand_run"] = [{"name": "hardware scripts", "exclusion": "tests/",
                              "command": cls.marker_command("hardware"),
                              "reason": "they need the modem plugged in"}]
        return [shop, kiosk]

    @classmethod
    def marker_command(cls, group: str) -> str:
        return f'"{sys.executable}" "{cls.runner}" "{cls.root / f"hand-run-{group}"}" 0'

    def hand_run_listing(self) -> list[str]:
        return ["Hand-run tests, which landing never runs. Run each one yourself:",
                "  shop, window tests: they take keyboard focus",
                f"    {self.marker_command('windows')}",
                "  kiosk, hardware scripts: they need the modem plugged in",
                f"    {self.marker_command('hardware')}"]

    def assert_no_hand_run_group_ran(self) -> None:
        for group in ("windows", "hardware"):
            self.assertFalse((self.root / f"hand-run-{group}").exists(), group)

    def test_the_full_suite_runs_each_app_with_its_test_full_and_never_runs_a_hand_run_group(self):
        bead = self.new_bead("pass")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual([("shop", ["--exclude", "windows"]), ("kiosk", ["tests/"])],
                         [(run["suite"], run["args"]) for run in self.suite_runs_of(bead)])
        self.assert_no_hand_run_group_ran()

    def test_landing_lists_each_hand_run_group_with_its_app_reason_and_command_after_the_sha(self):
        bead = self.new_bead("pass")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        expected = [git(self.repo, "rev-parse", "main"), *self.hand_run_listing()]
        self.assertEqual(expected, done.stdout.splitlines()[-len(expected):])

    def test_a_failed_full_suite_lists_the_hand_run_groups_after_the_failing_output(self):
        bead = self.new_bead("pass")
        self.fail_suite(bead, "kiosk", 1)

        done = self.land(bead, MESSAGE)

        self.assertEqual(FULL_SUITE_FAILED_EXIT_CODE, done.returncode, done.stderr)
        lines = done.stderr.splitlines()
        self.assertEqual(self.hand_run_listing(), lines[-len(self.hand_run_listing()):])
        self.assertIn("kiosk suite output 1", lines[:-len(self.hand_run_listing())])
        self.assert_no_hand_run_group_ran()

    def test_a_partly_landed_bead_and_the_rerun_that_finds_it_on_main_both_list_the_hand_run_groups(self):
        bead = self.new_bead("pass")
        self.put_bd_in_front("close", garbage=False)

        first = self.land(bead, MESSAGE)

        self.assertEqual(PARTLY_LANDED_EXIT_CODE, first.returncode, first.stderr)
        first_lines = first.stderr.splitlines()
        self.assertEqual(self.hand_run_listing(), first_lines[-len(self.hand_run_listing()):])
        self.assertIn("bd close", "\n".join(first_lines[:-len(self.hand_run_listing())]))

        self.bd_in_front = None
        second = self.land(bead, MESSAGE)

        self.assertEqual(0, second.returncode, second.stderr)
        self.assertEqual(2, len(self.suite_runs_of(bead)))
        self.assertEqual([git(self.repo, "rev-parse", "main"), *self.hand_run_listing()], second.stdout.splitlines())

    def test_a_refused_landing_and_one_waiting_on_edits_list_no_hand_run_groups(self):
        refused = self.new_bead(None)
        waiting = self.new_bead("pass")
        (self.repo / f"greeting-{self.count}-1.txt").write_text("my own notes\n", encoding="utf-8")
        self.addCleanup(self.clean_main_checkout)

        for bead, exit_code in ((refused, 1), (waiting, DIRTY_EXIT_CODE)):
            with self.subTest(exit_code=exit_code):
                done = self.land(bead, MESSAGE)

                self.assertEqual(exit_code, done.returncode, done.stderr)
                self.assertNotIn("Hand-run", done.stdout + done.stderr)
                self.assertNotIn("window tests", done.stdout + done.stderr)


EVERY_SUITE_WITHOUT_PATHS = ["Landing runs every suite, because editor has no paths in the repo settings.", "",
                             "- Runs: shop, kiosk"]


class UntestedAppTests(LandingCase):
    @classmethod
    def apps(cls) -> list[dict]:
        shop, kiosk = super().apps()
        editor = {"name": "editor", "kind": "program", "way_in": "its windows", "build": "true", "run": None,
                  "test": None, "test_full": None, "test_target": None, "hand_run": []}
        return [editor, shop, {**editor, "name": "help-pages", "kind": "library"}, kiosk]

    def test_landing_names_each_untested_app_the_bead_names_before_the_full_suite_runs_the_other_apps(self):
        bead = self.new_bead_described("pass", "The change reaches the editor and the help-pages apps.")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["shop", "kiosk"], [run["suite"] for run in self.suite_runs_of(bead)])
        self.assertEqual(["No tests for editor: it has no test command, so landing runs no suite for it.",
                          "No tests for help-pages: it has no test command, so landing runs no suite for it.",
                          *EVERY_SUITE_WITHOUT_PATHS,
                          f"running: {self.suite_command('shop')}",
                          f"running: {self.suite_command('kiosk')}",
                          git(self.repo, "rev-parse", "main")], done.stdout.splitlines())

    def test_landing_names_no_untested_app_that_the_bead_leaves_alone(self):
        bead = self.new_bead_described("pass", "The change is in the editor app.")

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["No tests for editor: it has no test command, so landing runs no suite for it.",
                          *EVERY_SUITE_WITHOUT_PATHS,
                          f"running: {self.suite_command('shop')}",
                          f"running: {self.suite_command('kiosk')}",
                          git(self.repo, "rev-parse", "main")], done.stdout.splitlines())

    def test_landing_names_an_untested_app_that_only_a_task_of_the_landed_epic_names(self):
        bead = self.new_bead("pass")
        fixture.run([self.bd, "create", "--title", "Edit the page", "--type=task", "--parent", bead.id,
                     "--description", "The change is in the help-pages app.", "--json"], self.repo)

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["No tests for help-pages: it has no test command, so landing runs no suite for it.",
                          *EVERY_SUITE_WITHOUT_PATHS,
                          f"running: {self.suite_command('shop')}",
                          f"running: {self.suite_command('kiosk')}",
                          git(self.repo, "rev-parse", "main")], done.stdout.splitlines())


class MainCheckoutTests(LandingCase):
    def test_a_branch_that_conflicts_with_main_stops_the_landing_and_leaves_no_rebase_behind(self):
        bead = self.new_bead("pass")
        branch_head = git(bead.worktree, "rev-parse", "HEAD")
        moved = self.move_main(f"greeting-{self.count}-1.txt", "a different hello\n")

        done = self.land(bead, MESSAGE)

        self.assertNotEqual(0, done.returncode)
        self.assertIn("conflict", done.stderr)
        self.assert_nothing_landed(bead, moved)
        self.assertEqual(branch_head, git(bead.worktree, "rev-parse", "HEAD"))
        self.assertEqual("", git(bead.worktree, "status", "--porcelain"))

    def test_an_untracked_file_in_mains_checkout_that_the_bead_also_adds_stops_the_landing_and_is_named(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        tip = self.tip(bead)
        clashing = f"greeting-{self.count}-2.txt"
        (self.repo / clashing).write_text("my own notes\n", encoding="utf-8")
        self.addCleanup(self.clean_main_checkout)

        done = self.land(bead, MESSAGE)

        self.assertEqual(DIRTY_EXIT_CODE, done.returncode, done.stderr)
        self.assertIn(clashing, done.stdout)
        self.assertNotIn(f"greeting-{self.count}-1.txt", done.stdout)
        self.assert_nothing_landed(bead, head)
        self.assertEqual(tip, self.tip(bead))
        self.assertEqual("my own notes\n", (self.repo / clashing).read_text(encoding="utf-8"))

    def test_a_modified_tracked_file_in_mains_checkout_that_the_bead_changes_stops_the_landing(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        (bead.worktree / "README.md").write_text("shop, with a greeting\n", encoding="utf-8")
        fixture.git_commit_all(bead.worktree, "Change the readme")
        tip = self.tip(bead)
        (self.repo / "README.md").write_text("shop, edited by hand\n", encoding="utf-8")
        self.addCleanup(self.clean_main_checkout)

        done = self.land(bead, MESSAGE)

        self.assertEqual(DIRTY_EXIT_CODE, done.returncode, done.stderr)
        self.assertIn("README.md", done.stdout)
        self.assert_nothing_landed(bead, head)
        self.assertEqual(tip, self.tip(bead))
        self.assertEqual("shop, edited by hand\n", (self.repo / "README.md").read_text(encoding="utf-8"))

    def test_a_staged_rename_in_mains_checkout_of_a_file_the_bead_changes_stops_the_landing(self):
        legacy = f"legacy-{self.count + 1}.txt"
        self.move_main(legacy, "old text\n")
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        (bead.worktree / legacy).write_text("new text\n", encoding="utf-8")
        fixture.git_commit_all(bead.worktree, "Change the legacy file")
        tip = self.tip(bead)
        git(self.repo, "mv", legacy, f"renamed-{self.count}.txt")
        self.addCleanup(self.clean_main_checkout)

        done = self.land(bead, MESSAGE)

        self.assertEqual(DIRTY_EXIT_CODE, done.returncode, done.stderr)
        self.assertIn(legacy, done.stdout)
        self.assert_nothing_landed(bead, head)
        self.assertEqual(tip, self.tip(bead))

    def test_uncommitted_edits_to_files_the_bead_does_not_change_do_not_stop_the_landing(self):
        bead = self.new_bead("pass")
        (self.repo / "README.md").write_text("shop, edited by hand\n", encoding="utf-8")
        (self.repo / f"scratch-{self.count}.txt").write_text("notes\n", encoding="utf-8")
        self.addCleanup(self.clean_main_checkout)

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("shop, edited by hand\n", (self.repo / "README.md").read_text(encoding="utf-8"))
        self.assertTrue((self.repo / f"scratch-{self.count}.txt").is_file())
        self.assertTrue((self.repo / f"greeting-{self.count}-1.txt").is_file())


class MergeLockAndRecoveryTests(LandingCase):
    def test_a_second_landing_waits_on_the_merge_lock_until_the_first_finishes(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        lock = merge_lock.lock_path(self.home, self.repo)
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(f"{os.getpid()}\n", encoding="utf-8")
        self.addCleanup(lambda: lock.unlink(missing_ok=True))

        process = self.start_land(bead, MESSAGE)
        try:
            line = first_line_within(process.stdout, LOCK_LINE_SECONDS)
            self.assertIsNotNone(line, "the landing printed nothing while the lock was held")
            self.assertIn("waiting for the merge lock", line)
            self.assertIn(str(os.getpid()), line)
            self.assertIsNone(process.poll())
            self.assertEqual(head, git(self.repo, "rev-parse", "main"))
            lock.unlink()
            out, err = process.communicate(timeout=LANDING_TIMEOUT_SECONDS)
        finally:
            process.kill()
            process.communicate()

        self.assertEqual(0, process.returncode, err)
        self.assertNotEqual(head, git(self.repo, "rev-parse", "main"))
        self.assertFalse(lock.exists())

    def test_a_landing_takes_over_a_merge_lock_whose_holder_is_gone(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        lock = merge_lock.lock_path(self.home, self.repo)
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(f"{gone.pid}\n", encoding="utf-8")
        self.addCleanup(lambda: lock.unlink(missing_ok=True))

        done = self.land(bead, MESSAGE)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn(f"held by process {gone.pid}, which is gone", done.stdout)
        self.assertNotEqual(head, git(self.repo, "rev-parse", "main"))
        self.assertFalse(lock.exists())

    def test_when_closing_the_bead_fails_main_has_the_commit_and_a_rerun_finishes_the_closing(self):
        bead = self.new_bead("pass")
        before = self.main_count()
        self.put_bd_in_front("close", garbage=False)

        first = self.land(bead, MESSAGE)

        sha = git(self.repo, "rev-parse", "main")
        self.assertEqual(PARTLY_LANDED_EXIT_CODE, first.returncode, first.stderr)
        self.assertEqual(before + 1, self.main_count())
        self.assertIn(sha, first.stdout)
        self.assertIn("bd close", first.stderr)
        self.assertEqual("open", self.shown(bead.id)["status"])
        self.assertFalse(merge_lock.lock_path(self.home, self.repo).exists())

        self.bd_in_front = None
        second = self.land(bead, MESSAGE)

        self.assertEqual(0, second.returncode, second.stderr)
        self.assertEqual(before + 1, self.main_count())
        self.assertEqual(sha, git(self.repo, "rev-parse", "main"))
        self.assertIn(sha, second.stdout)
        shown = self.shown(bead.id)
        self.assertEqual("closed", shown["status"])
        self.assertEqual(f"{sha}: Add the greeting", shown["close_reason"])
        self.assertFalse(bead.worktree.exists())
        self.assertNotIn(bead.branch, git(self.repo, "branch", "--list"))

    def test_output_from_bd_that_is_not_json_stops_the_landing_with_a_clear_message(self):
        bead = self.new_bead("pass")
        head = git(self.repo, "rev-parse", "main")
        tip = self.tip(bead)
        self.put_bd_in_front("show", garbage=True)

        done = self.land(bead, MESSAGE)

        self.assertEqual(1, done.returncode)
        self.assertIn("land:", done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assert_nothing_landed(bead, head)
        self.assertEqual(tip, self.tip(bead))


if __name__ == "__main__":
    unittest.main()
