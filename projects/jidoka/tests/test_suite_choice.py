import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jidoka_fixture as fixture  # noqa: E402

sys.path.insert(0, str(fixture.PROJECT / "plugin" / "jidoka" / "scripts"))
from settings_reader import Settings, settings_of  # noqa: E402
from suite_choice import SuiteChoice, choose_suites, matches  # noqa: E402


def stored_app(name: str, **changes) -> dict:
    return {"name": name, "kind": "program", "way_in": None, "build": "make", "run": None, "test": f"test {name}",
            "test_full": None, "test_target": None, "hand_run": [], "paths": [f"{name}/**"], **changes}


def settings_with(*apps: dict, docs_only: list[str]) -> Settings:
    return settings_of({"apps": list(apps), "docs_only": docs_only}, Path("settings.json"))


def apps_run(choice: SuiteChoice) -> list[str]:
    return [command.app for command in choice.commands]


class MatchesTests(unittest.TestCase):
    def test_a_star_matches_within_one_part_of_a_path(self):
        self.assertTrue(matches("src/a.py", "src/*.py"))
        self.assertFalse(matches("src/deep/a.py", "src/*.py"))
        self.assertFalse(matches("src/a.py", "*.py"))

    def test_two_stars_match_any_number_of_parts(self):
        for path in ("README.md", "docs/a.md", "docs/deep/a.md"):
            with self.subTest(path=path):
                self.assertTrue(matches(path, "**/*.md"))
        self.assertTrue(matches("src/a/b/tests/x.py", "src/**/tests/*.py"))
        self.assertTrue(matches("src/tests/x.py", "src/**/tests/*.py"))

    def test_a_folder_glob_matches_every_file_below_the_folder_and_no_folder_that_starts_with_its_name(self):
        self.assertTrue(matches("shop/deep/.hidden", "shop/**"))
        self.assertFalse(matches("shop-ui/a.py", "shop/**"))
        self.assertFalse(matches("shop", "shop/**"))

    def test_letter_case_counts(self):
        self.assertFalse(matches("Shop/a.py", "shop/**"))


class ChooseSuitesTests(unittest.TestCase):
    def test_a_dependency_is_followed_through_an_app_with_no_test_command(self):
        settings = settings_with(stored_app("core"), stored_app("glue", test=None, depends_on=["core"]),
                                 stored_app("shop", depends_on=["glue"]), docs_only=[])

        choice = choose_suites(settings, {"core/a.py"})

        self.assertEqual(["core", "shop"], apps_run(choice))
        self.assertIn("- Skips glue: it depends on core, but it has no test command", choice.account)

    def test_an_app_does_not_run_for_a_change_to_one_that_depends_on_it(self):
        settings = settings_with(stored_app("core"), stored_app("shop", depends_on=["core"]), docs_only=[])

        self.assertEqual(["shop"], apps_run(choose_suites(settings, {"shop/a.py"})))

    def test_apps_that_depend_on_each_other_both_run_for_a_change_to_either(self):
        settings = settings_with(stored_app("a", depends_on=["b"]), stored_app("b", depends_on=["a"]),
                                 stored_app("c"), docs_only=[])

        for path in ("a/x.py", "b/x.py"):
            with self.subTest(path=path):
                self.assertEqual(["a", "b"], apps_run(choose_suites(settings, {path})))

    def test_a_file_that_two_apps_own_reaches_both(self):
        settings = settings_with(stored_app("a", paths=["a/**", "shared/**"]),
                                 stored_app("b", paths=["b/**", "shared/**"]), stored_app("c"), docs_only=[])

        self.assertEqual(["a", "b"], apps_run(choose_suites(settings, {"shared/x.py"})))

    def test_a_docs_only_file_needs_no_suite_even_when_an_app_owns_it(self):
        settings = settings_with(stored_app("a"), stored_app("b"), docs_only=["**/*.md"])

        self.assertEqual(["b"], apps_run(choose_suites(settings, {"a/notes.md", "README.md", "b/x.py"})))

    def test_every_suite_runs_while_any_app_has_no_paths(self):
        settings = settings_with(stored_app("a"), stored_app("b", paths=None), docs_only=["**/*.md"])

        for path in ("a/x.py", "README.md"):
            with self.subTest(path=path):
                choice = choose_suites(settings, {path})

                self.assertEqual(["a", "b"], apps_run(choice))
                self.assertIn("because b has no paths in the repo settings", choice.account)

    def test_every_suite_runs_when_an_edit_by_hand_left_an_app_the_writer_would_refuse(self):
        for wrong in ({"depends_on": "a"}, {"depends_on": ["ghost"]}, {"paths": ["/abs"]}):
            with self.subTest(wrong=wrong):
                settings = settings_with(stored_app("a"), stored_app("b", **wrong), docs_only=[])

                self.assertEqual(["a", "b"], apps_run(choose_suites(settings, {"a/x.py"})))

    def test_the_account_names_five_unowned_files_and_counts_the_rest(self):
        settings = settings_with(stored_app("a"), docs_only=[])

        choice = choose_suites(settings, {f"f{number}" for number in range(7)})

        self.assertIn("no app's paths match f0, f1, f2, f3, f4 and 2 more.", choice.account)


if __name__ == "__main__":
    unittest.main()
