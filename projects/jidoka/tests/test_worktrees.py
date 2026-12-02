import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jidoka_fixture as fixture  # noqa: E402

sys.path.insert(0, str(fixture.PROJECT / "plugin" / "jidoka" / "scripts"))

import bench  # noqa: E402
import worktrees  # noqa: E402
from commands import CommandError  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return fixture.run(["git", *args], repo).strip()


class WorktreeCase(unittest.TestCase):
    """A shop repo whose tracked `vendor/tills` folder is a submodule, and a home with no private docs."""

    def allow_local_submodule_paths(self) -> None:
        """Git refuses a submodule whose url is a local path unless the file transport is allowed, and the scripts
        under test run git with the environment of this process, so its config variables say so until the test
        ends."""
        allowed = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "protocol.file.allow",
                   "GIT_CONFIG_VALUE_0": "always"}
        before = {name: os.environ.get(name) for name in allowed}
        os.environ.update(allowed)
        self.addCleanup(self.restore_environment, before)

    @staticmethod
    def restore_environment(before: dict[str, str | None]) -> None:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def setUp(self):
        self.allow_local_submodule_paths()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()

        self.library = self.root / "tills"
        fixture.init_repo(self.library)
        (self.library / "till.txt").write_text("till\n", encoding="utf-8")
        fixture.git_commit_all(self.library, "Start")

        self.repo = self.root / "shop"
        fixture.init_repo(self.repo)
        (self.repo / "README.md").write_text("shop\n", encoding="utf-8")
        fixture.git_commit_all(self.repo, "Start")
        git(self.repo, "branch", "-M", "main")
        git(self.repo, "submodule", "add", "-q", str(self.library), "vendor/tills")
        fixture.git_commit_all(self.repo, "Add the tills submodule")


class BenchWorktreeTests(WorktreeCase):
    def test_a_new_worktree_has_the_files_of_the_submodule(self):
        path = self.repo / ".worktrees" / "receipt"

        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertEqual("till\n", (path / "vendor" / "tills" / "till.txt").read_text(encoding="utf-8"))

    def test_a_worktree_for_an_existing_branch_has_the_files_of_the_submodule(self):
        git(self.repo, "branch", "bench/receipt", "main")
        path = self.repo / ".worktrees" / "receipt"

        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertEqual("till\n", (path / "vendor" / "tills" / "till.txt").read_text(encoding="utf-8"))

    def test_a_submodule_that_cannot_be_fetched_leaves_no_worktree_behind(self):
        shutil.rmtree(self.library)
        path = self.repo / ".worktrees" / "receipt"

        with self.assertRaises(CommandError):
            bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertFalse(path.exists())
        self.assertNotIn(path.resolve(), bench.worktree_branches(self.repo))


class DetachedWorktreeTests(WorktreeCase):
    def test_a_detached_worktree_has_the_files_of_the_submodule(self):
        path = self.root / "pass-worktree"

        worktrees.cut_detached(path, "main", self.home, self.repo)

        self.assertEqual("till\n", (path / "vendor" / "tills" / "till.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
