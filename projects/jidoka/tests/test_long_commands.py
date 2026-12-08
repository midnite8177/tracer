import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jidoka_fixture as fixture  # noqa: E402

sys.path.insert(0, str(fixture.PROJECT / "plugin" / "jidoka" / "scripts"))

import commands  # noqa: E402

WINDOWS_LIMIT = 32767
SUPPLEMENTARY = "\N{GRINNING FACE}"


def units_of(command: list[str]) -> int:
    """The length of the command line in UTF-16 code units with its closing NUL, which is what Windows holds to its
    limit."""
    return len(subprocess.list2cmdline(command).encode("utf-16-le")) // 2 + 1


class CommandLengthTests(unittest.TestCase):
    """The command runner holds every command to the line length Windows runs, on whatever platform the test runs."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def command_of_units(self, units: int, supplementary: int) -> list[str]:
        """A command of `units` UTF-16 code units with its closing NUL, whose last argument ends in that many
        characters outside the basic plane, each of them two units."""
        start = [sys.executable, "-c", "pass"]
        characters = units - 1 - supplementary
        padding = characters - len(subprocess.list2cmdline(start)) - 1 - supplementary
        command = [*start, "x" * padding + SUPPLEMENTARY * supplementary]
        self.assertEqual(units, units_of(command))
        return command

    def test_a_command_over_the_limit_windows_runs_is_refused_naming_the_command_and_not_its_text(self):
        with self.assertRaises(commands.CommandError) as refused:
            commands.run(["bd", "comment", "shop-1", "x" * WINDOWS_LIMIT], self.folder, None)

        message = str(refused.exception)
        self.assertIn("bd comment shop-1", message)
        self.assertNotIn("x" * 100, message)

    def test_a_command_one_unit_over_the_limit_is_refused(self):
        command = self.command_of_units(WINDOWS_LIMIT + 1, 0)

        with self.assertRaises(commands.CommandError):
            commands.capture(command, self.folder, None)

    def test_a_command_whose_line_and_closing_nul_are_exactly_as_long_as_windows_runs_is_run(self):
        command = self.command_of_units(WINDOWS_LIMIT, 0)
        self.assertEqual(WINDOWS_LIMIT - 1, len(subprocess.list2cmdline(command)))

        done = commands.capture(command, self.folder, None)

        self.assertEqual(0, done.returncode, done.stderr)

    def test_a_character_outside_the_basic_plane_counts_as_two_units_at_the_limit(self):
        over = self.command_of_units(WINDOWS_LIMIT + 1, 1000)
        exact = self.command_of_units(WINDOWS_LIMIT, 1000)

        with self.assertRaises(commands.CommandError):
            commands.capture(over, self.folder, None)
        done = commands.capture(exact, self.folder, None)
        self.assertEqual(0, done.returncode, done.stderr)

    def test_the_length_is_the_one_windows_sees_with_the_quotes_it_needs(self):
        spaced = ["x y"] * (WINDOWS_LIMIT // 6)

        with self.assertRaises(commands.CommandError):
            commands.capture(["git", "log", *spaced], self.folder, None)


class LongTextTests(unittest.TestCase):
    """A comment longer than Windows runs on a command reaches bd whole, through a file."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.repo = cls.root / "shop"
        fixture.init_repo(cls.repo)
        (cls.repo / "README.md").write_text("shop\n", encoding="utf-8")
        fixture.git_commit_all(cls.repo, "Start")
        cls.bin = cls.root / "bin"
        fixture.add_fake_beads(cls.repo, cls.bin)
        cls.env = {**os.environ, "PATH": fixture.path_with(cls.bin), "BEADS_ACTOR": "jidoka"}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_a_comment_of_a_hundred_thousand_characters_is_posted_whole(self):
        created = fixture.fake_beads_call(self.repo, ["create", "--title", "Epic", "--type", "epic", "--json"],
                                          "jidoka")
        epic = json.loads(created)["id"]
        comment = "\n".join(f"Assumption {number}: the till keeps the receipt." for number in range(2500))
        self.assertGreater(len(comment), 100_000)

        commands.comment_from_file(epic, comment, self.repo, self.env)

        posted = json.loads(fixture.fake_beads_call(self.repo, ["comments", epic, "--json"], "jidoka"))
        self.assertEqual([comment], [each["text"] for each in posted])


if __name__ == "__main__":
    unittest.main()
