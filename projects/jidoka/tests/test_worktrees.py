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


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class WorktreeCase(unittest.TestCase):
    """A shop repo whose tracked `vendor/tills` folder is a submodule that holds a submodule of its own, `lib/drawer`,
    both checked out in the shop's main checkout, and a home with no private docs."""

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

        self.drawers = self.root / "drawers"
        fixture.init_repo(self.drawers)
        (self.drawers / "drawer.txt").write_text("drawer\n", encoding="utf-8")
        fixture.git_commit_all(self.drawers, "Start")

        self.library = self.root / "tills"
        fixture.init_repo(self.library)
        (self.library / "till.txt").write_text("till\n", encoding="utf-8")
        fixture.git_commit_all(self.library, "Start")
        git(self.library, "submodule", "add", "-q", str(self.drawers), "lib/drawer")
        fixture.git_commit_all(self.library, "Add the drawers submodule")

        self.repo = self.root / "shop"
        fixture.init_repo(self.repo)
        (self.repo / "README.md").write_text("shop\n", encoding="utf-8")
        fixture.git_commit_all(self.repo, "Start")
        git(self.repo, "branch", "-M", "main")
        git(self.repo, "submodule", "add", "-q", str(self.library), "vendor/tills")
        fixture.git_commit_all(self.repo, "Add the tills submodule")
        git(self.repo, "submodule", "update", "--init", "--recursive", "-q")

    def lose_the_remotes(self) -> None:
        shutil.rmtree(self.library)
        shutil.rmtree(self.drawers)

    def record_a_till_commit_that_the_main_checkout_lacks(self) -> None:
        """Commits `new-till.txt` in the library and makes the shop record that commit for `vendor/tills`, without
        fetching it into the shop's own checkout of the submodule."""
        (self.library / "new-till.txt").write_text("new till\n", encoding="utf-8")
        fixture.git_commit_all(self.library, "Add a till")
        commit = git(self.library, "rev-parse", "HEAD")
        git(self.repo, "update-index", "--cacheinfo", f"160000,{commit},vendor/tills")
        git(self.repo, "commit", "-q", "-m", "Record the new till")


class BenchWorktreeTests(WorktreeCase):
    def test_a_new_worktree_has_the_files_of_the_submodule(self):
        path = self.repo / ".worktrees" / "receipt"

        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertEqual("till\n", read(path / "vendor" / "tills" / "till.txt"))

    def test_a_worktree_for_an_existing_branch_has_the_files_of_the_submodule(self):
        git(self.repo, "branch", "bench/receipt", "main")
        path = self.repo / ".worktrees" / "receipt"

        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertEqual("till\n", read(path / "vendor" / "tills" / "till.txt"))

    def test_a_new_worktree_has_the_files_of_the_nested_submodule(self):
        path = self.repo / ".worktrees" / "receipt"

        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertEqual("drawer\n", read(path / "vendor" / "tills" / "lib" / "drawer" / "drawer.txt"))

    def test_a_worktree_needs_no_remote_when_the_main_checkout_holds_the_commits(self):
        self.lose_the_remotes()
        path = self.repo / ".worktrees" / "receipt"

        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertEqual("till\n", read(path / "vendor" / "tills" / "till.txt"))
        self.assertEqual("drawer\n", read(path / "vendor" / "tills" / "lib" / "drawer" / "drawer.txt"))

    def test_the_submodules_of_a_worktree_take_their_objects_from_the_main_checkouts(self):
        path = self.repo / ".worktrees" / "receipt"

        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        for folder in ("vendor/tills", "vendor/tills/lib/drawer"):
            main_objects = Path(git(self.repo / folder, "rev-parse", "--absolute-git-dir")) / "objects"
            held = Path(git(path / folder, "rev-parse", "--absolute-git-dir")) / "objects" / "info" / "alternates"
            self.assertEqual(str(main_objects), read(held).strip(), folder)

    def test_the_submodules_of_a_worktree_still_name_their_remotes(self):
        path = self.repo / ".worktrees" / "receipt"

        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertEqual(str(self.library), git(path / "vendor" / "tills", "remote", "get-url", "origin"))
        self.assertEqual(str(self.drawers),
                         git(path / "vendor" / "tills" / "lib" / "drawer", "remote", "get-url", "origin"))

    def test_a_commit_that_the_main_checkout_lacks_is_fetched_from_the_remote(self):
        self.record_a_till_commit_that_the_main_checkout_lacks()
        path = self.repo / ".worktrees" / "receipt"

        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertEqual("new till\n", read(path / "vendor" / "tills" / "new-till.txt"))
        self.assertEqual("drawer\n", read(path / "vendor" / "tills" / "lib" / "drawer" / "drawer.txt"))

    def test_a_commit_that_neither_the_main_checkout_nor_the_remote_holds_leaves_no_worktree_behind(self):
        self.record_a_till_commit_that_the_main_checkout_lacks()
        self.lose_the_remotes()
        path = self.repo / ".worktrees" / "receipt"

        with self.assertRaises(CommandError):
            bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertFalse(path.exists())
        self.assertNotIn(path.resolve(), bench.worktree_branches(self.repo))

    def test_a_refusal_names_the_worktree_and_the_submodule_step(self):
        self.record_a_till_commit_that_the_main_checkout_lacks()
        self.lose_the_remotes()
        path = self.repo / ".worktrees" / "receipt"

        with self.assertRaises(CommandError) as refused:
            bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        self.assertIn(str(path), str(refused.exception))
        self.assertIn("git submodule update", str(refused.exception))

    def test_removing_a_worktree_leaves_the_submodules_of_the_main_checkout_whole(self):
        path = self.repo / ".worktrees" / "receipt"
        bench.make_worktree(bench.Workspace("bench/receipt", path, "main"), self.repo)

        worktrees.remove_worktree(path, self.repo)

        self.assertEqual("till\n", read(self.repo / "vendor" / "tills" / "till.txt"))
        self.assertEqual("drawer\n", read(self.repo / "vendor" / "tills" / "lib" / "drawer" / "drawer.txt"))
        git(self.repo / "vendor" / "tills", "fsck", "--no-dangling")
        git(self.repo / "vendor" / "tills" / "lib" / "drawer", "fsck", "--no-dangling")


class DetachedWorktreeTests(WorktreeCase):
    def test_a_detached_worktree_has_the_files_of_the_submodule(self):
        path = self.root / "pass-worktree"

        worktrees.cut_detached(path, "main", self.home, self.repo)

        self.assertEqual("till\n", read(path / "vendor" / "tills" / "till.txt"))

    def test_a_detached_worktree_has_the_files_of_the_nested_submodule_without_a_remote(self):
        self.lose_the_remotes()
        path = self.root / "pass-worktree"

        worktrees.cut_detached(path, "main", self.home, self.repo)

        self.assertEqual("drawer\n", read(path / "vendor" / "tills" / "lib" / "drawer" / "drawer.txt"))


if __name__ == "__main__":
    unittest.main()
