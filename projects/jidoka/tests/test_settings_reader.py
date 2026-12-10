import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jidoka_fixture as fixture  # noqa: E402

sys.path.insert(0, str(fixture.PROJECT / "plugin" / "jidoka" / "scripts"))
from settings_reader import (APP_KEYS, DEFAULT_SUITE_SECONDS_LIMIT, DOC_PATH_KEYS,  # noqa: E402
                             VALIDATION_SLACK_SECONDS, App, HandRun,
                             HandRunGroup, Settings, SettingsError, SuiteCommand, apps_of, find_settings,
                             problems_of_app, problems_in, read_settings, read_stored, repo_paths_in, require_stored,
                             settings_of, settings_path, submodule_seconds_limit, without_attribution_trailers)
from commands import COMMAND_TIMEOUT_SECONDS  # noqa: E402


def stored_app(**changes) -> dict:
    app = {"name": "tool", "kind": "program", "way_in": "run tool", "build": "make", "run": "./tool",
           "test": "pytest", "test_full": "-q", "test_target": "-k", "hand_run": [], "acceptance": "specs",
           "spec_command": "pytest specs", "spec_target": "-k <spec>", "spec_seconds_limit": 12.5,
           "suite_seconds_limit": 3600, "paths": ["tool/**"], "depends_on": []}
    return {**app, **changes}


class AppsOfTests(unittest.TestCase):
    def test_gives_every_field_of_an_app_the_settings_hold(self):
        group = {"name": "slow", "exclusion": "-m slow", "command": "pytest -m slow", "reason": "it takes minutes"}
        settings = {"apps": [stored_app(depends_on=["other"], hand_run=[group], spec_list="pytest specs --collect-only -q")]}

        self.assertEqual(
            [App(name="tool", kind="program", build="make", run="./tool", test="pytest", test_full="-q",
                 test_target="-k", way_in="run tool", acceptance="specs",
                 spec_command="pytest specs", spec_target="-k <spec>", spec_list="pytest specs --collect-only -q",
                 spec_seconds_limit=12.5,
                 suite_seconds_limit=3600.0, paths=("tool/**",), depends_on=("other",),
                 hand_run=(HandRun(name="slow", exclusion="-m slow", command="pytest -m slow",
                                   reason="it takes minutes"),))],
            apps_of(settings))

    def test_gives_none_for_what_an_app_has_not_and_no_hand_run_groups(self):
        settings = {"apps": [stored_app(build=None, run=None, test=None, test_full=None, test_target=None,
                                        way_in=None, acceptance=None, spec_command=None,
                                        spec_target=None, spec_seconds_limit=None,
                                        suite_seconds_limit=None, paths=None, depends_on=None)]}

        self.assertEqual(
            [App(name="tool", kind="program", build=None, run=None, test=None, test_full=None, test_target=None,
                 way_in=None, acceptance=None, spec_command=None, spec_target=None, spec_list=None,
                 spec_seconds_limit=None, suite_seconds_limit=None, paths=(), depends_on=(), hand_run=())],
            apps_of(settings))

    def test_reads_what_an_app_holds_wrongly_as_what_it_lacks(self):
        group = {"name": "slow", "exclusion": 5, "command": None}
        settings = {"apps": [{"name": 5, "kind": 5, "build": " ", "run": [], "spec_seconds_limit": "slow",
                              "suite_seconds_limit": True, "paths": ["/abs"], "depends_on": "tool", "hand_run": [group, "stray"]},
                             {"hand_run": "slow"}]}

        self.assertEqual(
            [App(name="5", kind=None, build=None, run=None, test=None, test_full=None, test_target=None,
                 way_in=None, acceptance=None, spec_command=None, spec_target=None, spec_list=None,
                 spec_seconds_limit=None, suite_seconds_limit=None, paths=(), depends_on=(),
                 hand_run=(HandRun(name="slow", exclusion="5", command="", reason=""),)),
             App(name="", kind=None, build=None, run=None, test=None, test_full=None, test_target=None,
                 way_in=None, acceptance=None, spec_command=None, spec_target=None, spec_list=None,
                 spec_seconds_limit=None, suite_seconds_limit=None, paths=(), depends_on=(), hand_run=())],
            apps_of(settings))

    def test_keeps_the_order_of_the_apps_and_leaves_out_an_entry_that_is_not_an_object(self):
        settings = {"apps": [stored_app(name="b"), "stray", stored_app(name="a")]}

        self.assertEqual(["b", "a"], [app.name for app in apps_of(settings)])

    def test_gives_no_apps_when_the_settings_list_none(self):
        self.assertEqual([], apps_of({}))
        self.assertEqual([], apps_of({"apps": "none"}))


class AppCommandTests(unittest.TestCase):
    def app(self, **changes) -> App:
        [app] = apps_of({"apps": [stored_app(**changes)]})
        return app

    def test_the_full_suite_command_is_the_test_command_followed_by_test_full(self):
        self.assertEqual("pytest -q", self.app().full_suite_command)

    def test_the_full_suite_command_is_the_test_command_alone_when_test_full_is_none(self):
        self.assertEqual("pytest", self.app(test_full=None).full_suite_command)

    def test_the_targeted_command_is_the_test_command_followed_by_test_target(self):
        self.assertEqual("pytest -k", self.app().targeted_command)

    def test_the_targeted_command_is_the_test_command_alone_when_test_target_is_none(self):
        self.assertEqual("pytest", self.app(test_target=None).targeted_command)

    def test_an_app_with_no_test_command_has_neither_command(self):
        app = self.app(test=None, test_full=None, test_target=None)

        self.assertIsNone(app.full_suite_command)
        self.assertIsNone(app.targeted_command)
        self.assertIsNone(app.targeted_command_for("Total"))

    def test_the_command_for_a_filter_follows_the_test_command_with_the_test_target_holding_the_filter_quoted(self):
        app = self.app(test_target="-k <name> -q")

        self.assertEqual("pytest -k 'A or B' -q", app.targeted_command_for("A or B"))

    def test_the_command_for_a_filter_ignores_the_filter_when_the_test_takes_none(self):
        self.assertEqual("pytest", self.app(test_target=None).targeted_command_for("Total"))
        self.assertEqual("pytest -x", self.app(test_target="-x").targeted_command_for("Total"))

    def test_the_command_for_a_filter_refuses_a_test_target_with_two_placeholders(self):
        with self.assertRaisesRegex(SettingsError, "test_target of app 'tool' is '-k <a> <b>', which needs at most "
                                                   "one <...> placeholder for the filter and has 2"):
            self.app(test_target="-k <a> <b>").targeted_command_for("Total")


def stored_settings(**changes) -> dict:
    settings = {"lap_test_scope": "targeted", "worker_commands": [], "slot_use": None, "lap_limit": 1,
                "apps": [stored_app()]}
    return {**settings, **changes}


NO_TESTS = "an app with no test command has null for test, test_target and test_full, and [] for hand_run"
IN_THE_REPO = "a path inside the repo, relative to its root"
GLOBS = "a list of globs relative to the repo root, such as src/**"


def problems_of_entry(**changes) -> list[str]:
    """The problems of one app entry, held beside a sound app so the repo still has a build and a full suite."""
    return problems_in(stored_settings(apps=[stored_app(**changes), stored_app(name="other")]))


class ProblemsInTests(unittest.TestCase):
    def test_settings_whose_keys_all_hold_what_they_need_have_no_problems(self):
        self.assertEqual([], problems_in(stored_settings()))
        every_key = stored_settings(
            glossary="GLOSSARY.md", adrs="docs/adr", glossary_and_adrs="private",
            rule_conflicts=[{"repo_rule": "a rule", "written_in": "CLAUDE.md", "overrules": "another"}],
            lizard_limits={"ccn": 10, "length": 50, "arguments": 4}, commit_attribution=True,
            submodule_seconds_limit=600, docs_only=["**/*.md"])
        self.assertEqual([], problems_in(every_key))

    def test_names_each_key_the_writer_must_be_given_and_the_settings_lack(self):
        self.assertEqual(["lap_test_scope is missing", "worker_commands is missing", "slot_use is missing",
                          "lap_limit is missing", "apps is missing"], problems_in({}))

    def test_names_the_keys_jidoka_does_not_know_in_order(self):
        self.assertEqual(["the settings have keys jidoka does not know: alpha, zeta"],
                         problems_in(stored_settings(zeta=1, alpha=2)))

    def test_says_what_each_key_must_hold_in_the_order_of_the_keys(self):
        wrong = stored_settings(lap_test_scope="some", worker_commands="make", slot_use=5, lap_limit=0, apps=[],
                                glossary="/abs", adrs="../up", glossary_and_adrs="shared", rule_conflicts="none",
                                lizard_limits=3, commit_attribution="yes", submodule_seconds_limit=0,
                                docs_only="*.md")

        self.assertEqual(["lap_test_scope must be one of targeted, full",
                          "worker_commands must be a list of commands",
                          "slot_use must be text or null",
                          "lap_limit must be a whole number above zero",
                          "apps must be a list that holds at least one app",
                          f"glossary must be {IN_THE_REPO}",
                          f"adrs must be {IN_THE_REPO}",
                          "glossary_and_adrs must be one of committed, private",
                          "rule_conflicts must be a list of conflicts",
                          "lizard_limits must be an object with ccn, length, arguments",
                          "commit_attribution must be true or false",
                          "submodule_seconds_limit must be a number of seconds above zero or null",
                          f"docs_only must be {GLOBS}"],
                         problems_in(wrong))

    def test_says_what_is_wrong_with_each_rule_conflict(self):
        stray = {"repo_rule": "a rule", "written_in": "/abs", "extra": 1}

        self.assertEqual(["rule_conflicts[0] is not a JSON object",
                          "rule_conflicts[1] has keys jidoka does not know: extra",
                          "rule_conflicts[1] has no overrules",
                          "rule_conflicts[1] has a written_in that is not a path inside the repo, relative to "
                          "its root"],
                         problems_in(stored_settings(rule_conflicts=["stray", stray])))

    def test_says_what_is_wrong_with_the_lizard_limits(self):
        limits = {"ccn": 0, "length": 5, "extra": 1}

        self.assertEqual(["lizard_limits has keys jidoka does not know: extra",
                          "lizard_limits needs a whole number above zero for ccn",
                          "lizard_limits needs a whole number above zero for arguments"],
                         problems_in(stored_settings(lizard_limits=limits)))

    def test_says_when_the_apps_repeat_a_name_or_none_has_a_build_or_a_test_command(self):
        bare = {"build": None, "test": None, "test_full": None, "test_target": None}

        self.assertEqual(["more than one app is named a",
                          "no app has a build command, so the repo has no build",
                          "no app has a test command, so the repo has no full suite"],
                         problems_in(stored_settings(apps=[stored_app(name="a", **bare),
                                                           stored_app(name="a", **bare)])))

    def test_says_an_app_entry_that_is_not_an_object_is_not_one(self):
        self.assertEqual(["apps[0] is not a JSON object",
                          "no app has a build command, so the repo has no build",
                          "no app has a test command, so the repo has no full suite"],
                         problems_in(stored_settings(apps=["stray"])))

    def test_says_what_an_empty_app_entry_lacks_in_the_order_of_the_keys(self):
        self.assertEqual(["apps[0] has no name",
                          "apps[0] has kind None; it must be one of program, library",
                          "apps[0] has no way_in; use null when it has none",
                          "apps[0] has no build; use null when it has none",
                          "apps[0] has no run; use null when it has none",
                          "apps[0] has no test; use null when the app has no test command",
                          "apps[0] has no test_target; use null when the app has no test command or its test "
                          "takes no filter",
                          "apps[0] has no test_full; use null when the full suite is the test command alone",
                          "apps[0] has no hand_run; use [] when every test runs in the full suite",
                          "no app has a build command, so the repo has no build",
                          "no app has a test command, so the repo has no full suite"],
                         problems_in(stored_settings(apps=[{}])))

    def test_says_what_an_app_key_holds_wrongly_in_the_order_of_the_keys(self):
        self.assertEqual(["app 'tool' has keys jidoka does not know: bogus",
                          "app 'tool' has kind 'gadget'; it must be one of program, library",
                          "app 'tool' has a way_in that is neither a command nor null",
                          "app 'tool' has a build that is neither a command nor null",
                          "app 'tool' has a run that is neither a command nor null",
                          "app 'tool' has an acceptance that is neither a folder inside the repo nor null",
                          "app 'tool' has a spec_seconds_limit that is neither a number of seconds above zero "
                          "nor null",
                          "app 'tool' has a suite_seconds_limit that is neither a number of seconds above zero "
                          "nor null"],
                         problems_of_entry(bogus=1, kind="gadget", way_in=5, build=" ", run=[],
                                           acceptance="/abs", spec_seconds_limit=0, suite_seconds_limit="slow"))

    def test_says_what_a_test_command_key_holds_wrongly_in_the_order_of_the_keys(self):
        self.assertEqual(["app 'tool' has a test that is neither text nor null",
                          "app 'tool' has a test_target that is neither text nor null",
                          "app 'tool' has a test_full that is neither arguments nor null"],
                         problems_of_entry(test=5, test_target=6, test_full=7))

    def test_says_a_test_target_or_test_full_needs_a_test_command(self):
        self.assertEqual([f"app 'tool' has a test_target but no test command; {NO_TESTS}",
                          f"app 'tool' has a test_full but no test command; {NO_TESTS}"],
                         problems_of_entry(test=None, test_target="-k", test_full="-q"))

    def test_says_hand_run_groups_need_a_test_command(self):
        group = {"name": "slow", "exclusion": "-m slow", "command": "pytest -m slow", "reason": "it is slow"}

        self.assertEqual([f"app 'tool' has hand_run groups but no test command; {NO_TESTS}"],
                         problems_of_entry(test=None, test_target=None, test_full=None, hand_run=[group]))

    def test_says_a_spec_list_needs_a_spec_command_and_must_be_a_command(self):
        self.assertEqual([], problems_of_entry(spec_list="pytest specs --collect-only -q"))
        self.assertEqual(["app 'tool' has a spec_list but no spec_command",
                          "app 'tool' has a spec_target but no spec_command"],
                         problems_of_entry(spec_command=None, spec_list="pytest specs --collect-only -q"))
        self.assertEqual(["app 'tool' has a spec_list that is neither a command nor null"],
                         problems_of_entry(spec_list=5))

    def test_says_what_is_wrong_with_the_spec_command_and_spec_target_together(self):
        self.assertEqual(["app 'tool' has a spec_command but no acceptance folder",
                          "app 'tool' has a spec_command but does not say how to target a spec"],
                         problems_of_entry(acceptance=None, spec_target=None))
        self.assertEqual(["app 'tool' has a spec_target but no spec_command"],
                         problems_of_entry(spec_command=None))
        self.assertEqual(["app 'tool' has a spec_command that is neither a command nor null",
                          "app 'tool' has a spec_target that is neither text nor null"],
                         problems_of_entry(spec_command=5, spec_target=6, acceptance=None))
        self.assertEqual(["app 'tool' has a spec_command that is neither a command nor null"],
                         problems_of_entry(spec_command=5))

    def test_says_an_apps_paths_must_be_globs_that_can_match_a_path_of_the_repo(self):
        self.assertEqual([], problems_of_entry(paths=["tool/**", "*.sln"]))
        self.assertEqual([], problems_of_entry(paths=None))
        for paths in ("tool/**", [], [5], ["/abs/**"], ["../up/**"], ["./tool/**"], ["tool/"], [""]):
            with self.subTest(paths=paths):
                self.assertEqual([f"app 'tool' has paths that are neither {GLOBS} nor null"],
                                 problems_of_entry(paths=paths))

    def test_says_an_app_must_depend_on_other_apps_that_the_settings_hold(self):
        self.assertEqual([], problems_of_entry(depends_on=["other"]))
        self.assertEqual([], problems_of_entry(depends_on=None))
        self.assertEqual(["app 'tool' depends on itself", "app 'tool' depends on 'ghost', and no app has that name"],
                         problems_of_entry(depends_on=["tool", "ghost"]))
        for names in ("other", [5], [""]):
            with self.subTest(names=names):
                self.assertEqual(["app 'tool' has a depends_on that is neither a list of app names nor null"],
                                 problems_of_entry(depends_on=names))

    def test_two_apps_may_depend_on_each_other(self):
        self.assertEqual([], problems_in(stored_settings(apps=[stored_app(name="a", depends_on=["b"]),
                                                               stored_app(name="b", depends_on=["a"])])))

    def test_says_what_is_wrong_with_the_hand_run_groups_of_an_app(self):
        group = {"name": "slow", "exclusion": "-m slow", "command": "pytest -m slow", "reason": "it is slow",
                 "extra": 1}

        self.assertEqual(
            ["app 'tool' has a hand_run[0] that is not a JSON object",
             "app 'tool' has a hand_run group 'slow' with keys jidoka does not know: extra",
             "app 'tool' has a hand_run group hand_run[2] with no name",
             "app 'tool' has a hand_run group hand_run[2] with no exclusion",
             "app 'tool' has a hand_run group hand_run[2] with no command",
             "app 'tool' has a hand_run group hand_run[2] with no reason",
             "app 'tool' has a hand_run group 'slow' whose exclusion '-m slow' is not in the full-suite command, "
             "'pytest -q', so that command runs the group",
             "app 'tool' has a hand_run group 'slow' whose exclusion '-m slow' is not in the targeted command, "
             "'pytest -k', so that command runs the group"],
            problems_of_entry(hand_run=["stray", group, {}]))
        self.assertEqual(["app 'tool' has a hand_run that is not a list of groups"],
                         problems_of_entry(hand_run="slow"))

    def test_does_not_check_where_an_exclusion_is_when_the_test_commands_are_wrong(self):
        group = {"name": "slow", "exclusion": "-m slow", "command": "pytest -m slow", "reason": "it is slow"}

        self.assertEqual(["app 'tool' has a test_full that is neither arguments nor null"],
                         problems_of_entry(test_full=7, hand_run=[group]))

    def test_a_key_s_own_check_leaves_what_it_holds_against_other_keys_to_the_rules(self):
        entry = stored_app(test=None, test_target=None, test_full="-q", acceptance=None)

        self.assertEqual([], APP_KEYS["test_full"].check("app 'tool'", "test_full", entry))
        self.assertEqual([], APP_KEYS["spec_command"].check("app 'tool'", "spec_command", entry))
        self.assertEqual([f"app 'tool' has a test_full but no test command; {NO_TESTS}",
                          "app 'tool' has a spec_command but no acceptance folder"],
                         problems_of_app({"apps": [entry]}, "tool"))

    def test_a_test_target_with_two_placeholders_is_refused_at_write_time(self):
        stored = {"lap_test_scope": "targeted", "worker_commands": [], "slot_use": None, "lap_limit": 1,
                  "apps": [stored_app(test_target="-k <a> <b>")]}

        self.assertIn("the test_target of app 'tool' is '-k <a> <b>', which needs at most one <...> placeholder "
                      "for the filter and has 2", problems_in(stored))

    def test_a_test_target_with_one_placeholder_or_none_is_accepted(self):
        for target in ("-k <name>", "-x", None):
            with self.subTest(target=target):
                problems = problems_of_app({"apps": [stored_app(test_target=target)]}, "tool")
                self.assertEqual([], problems)


class RepoPathsInTests(unittest.TestCase):
    def test_a_plain_relative_path_is_named(self):
        self.assertEqual(["projects/till/Till.csproj"], repo_paths_in("dotnet run projects/till/Till.csproj"))

    def test_the_value_of_an_option_is_named_joined_with_an_equals_sign_or_after_a_space(self):
        self.assertEqual(["projects/old/Till.csproj", "projects/new/Till.csproj"],
                         repo_paths_in("dotnet run --project=projects/old/Till.csproj --project projects/new/Till.csproj"))

    def test_the_destination_of_an_output_option_or_a_redirect_is_not_named(self):
        for command in ("dotnet build -o artifacts/bin", "dotnet build --output artifacts/bin",
                        "dotnet build --output=artifacts/bin", "make test > out/log.txt",
                        "make test 2>> out/err.txt"):
            with self.subTest(command=command):
                self.assertEqual([], repo_paths_in(command))

    def test_a_url_a_glob_a_variable_and_an_assignment_are_not_named(self):
        self.assertEqual([], repo_paths_in("TMPDIR=/tmp run --url http://x/y -k 'a/b*' $HOME/x --opt=a=b/c"))


class ProblemsOfAppTests(unittest.TestCase):
    def test_gives_the_problems_of_the_first_app_that_has_the_name(self):
        settings = {"apps": ["stray", stored_app(name="a"), stored_app(name="tool", test_full=5)]}

        self.assertEqual(["app 'tool' has a test_full that is neither arguments nor null"],
                         problems_of_app(settings, "tool"))

    def test_gives_none_for_an_app_the_settings_do_not_hold(self):
        self.assertEqual([], problems_of_app({"apps": [stored_app()]}, "other"))
        self.assertEqual([], problems_of_app({}, "tool"))


SETTINGS_FILE = Path("repos/shop.json")


def settings_with(**stored) -> Settings:
    return settings_of(stored, SETTINGS_FILE)


class AppNamedTests(unittest.TestCase):
    def test_gives_the_first_app_that_has_the_name(self):
        settings = settings_with(apps=[stored_app(name="a"), stored_app(name="tool")])

        self.assertEqual(settings.apps[1], settings.app_named("tool"))

    def test_finds_no_app_for_a_name_no_app_has_without_refusing(self):
        settings = settings_with(apps=[stored_app(name="a")])

        self.assertEqual((settings.apps[0], None), (settings.find_app("a"), settings.find_app("tool")))

    def test_refuses_a_name_no_app_has_and_lists_the_apps(self):
        settings = settings_with(apps=[stored_app(name="a"), stored_app(name="b")])

        with self.assertRaisesRegex(SettingsError, "no app named 'tool'; the apps are a, b"):
            settings.app_named("tool")

    def test_refuses_an_app_whose_entry_has_a_problem_the_write_refuses(self):
        settings = settings_with(apps=[stored_app(test_full=5)])

        with self.assertRaisesRegex(SettingsError, "app 'tool' are incomplete: .*test_full that is neither"):
            settings.app_named("tool")


class SettingsFieldsTests(unittest.TestCase):
    GROUP = {"app": "tool", "name": "slow", "reason": "it takes minutes", "command": "pytest -m slow"}
    HAND_RUN = {"name": "slow", "exclusion": "-m slow", "command": "pytest -m slow", "reason": "it takes minutes"}

    def test_gives_the_fields_the_stored_object_holds(self):
        settings = settings_with(apps=[stored_app(hand_run=[self.HAND_RUN]),
                                       stored_app(name="docs", test=None, test_full=None, test_target=None)],
                                 worker_commands=["make build"], slot_use="PORT 5000 plus slot",
                                 lap_limit=3, glossary_and_adrs="private", glossary="GLOSSARY.md",
                                 adrs="docs/adr", lizard_limits={"ccn": 10, "length": 50, "arguments": 4})

        self.assertEqual(["tool", "docs"], [app.name for app in settings.apps])
        self.assertEqual(("make build",), settings.worker_commands)
        self.assertEqual("PORT 5000 plus slot", settings.slot_use)
        self.assertEqual(3, settings.lap_limit)
        self.assertEqual({"ccn": 10, "length": 50, "arguments": 4}, settings.lizard_limits)
        self.assertEqual(("GLOSSARY.md", "docs/adr"), settings.private_docs)
        self.assertEqual(SETTINGS_FILE, settings.path)

    def test_gives_empty_values_for_what_the_stored_object_leaves_out(self):
        settings = settings_with(apps=[stored_app()])

        self.assertEqual((), settings.worker_commands)
        self.assertIsNone(settings.slot_use)
        self.assertEqual(0, settings.lap_limit)
        self.assertEqual({"ccn": 15, "length": 80, "arguments": 6}, settings.lizard_limits)
        self.assertEqual((), settings.private_docs)

    def test_the_private_docs_are_the_paths_of_the_keys_the_table_marks_as_private_paths(self):
        settings = settings_with(apps=[stored_app()], glossary_and_adrs="private", glossary="notes/GLOSSARY.md",
                                 adrs="notes/adr")

        self.assertEqual(["glossary", "adrs"], DOC_PATH_KEYS)
        self.assertEqual(("notes/GLOSSARY.md", "notes/adr"), settings.private_docs)

    def test_commits_carry_no_attribution_trailers_unless_the_settings_say_so(self):
        self.assertTrue(settings_with(commit_attribution=True).commit_attribution)
        for stored in ({}, {"commit_attribution": False}, {"commit_attribution": "yes"}, {"commit_attribution": 1}):
            with self.subTest(stored=stored):
                self.assertFalse(settings_with(**stored).commit_attribution)

    def test_the_submodule_checkout_has_the_limit_the_settings_give_and_none_when_they_give_none_or_a_wrong_one(self):
        self.assertEqual(600.0, settings_with(submodule_seconds_limit=600).submodule_seconds_limit)
        for stored in ({}, {"submodule_seconds_limit": None}, {"submodule_seconds_limit": 0},
                       {"submodule_seconds_limit": "ten"}, {"submodule_seconds_limit": True}):
            with self.subTest(stored=stored):
                self.assertIsNone(settings_with(**stored).submodule_seconds_limit)

    def test_gives_the_docs_only_globs_and_none_when_the_settings_hold_none_or_hold_them_wrongly(self):
        self.assertEqual(("**/*.md",), settings_with(docs_only=["**/*.md"]).docs_only)
        for stored in ({}, {"docs_only": "**/*.md"}, {"docs_only": ["**/*.md", "/abs"]}):
            with self.subTest(stored=stored):
                self.assertEqual((), settings_with(**stored).docs_only)

    def test_takes_a_lizard_limit_the_settings_hold_wrongly_as_its_default(self):
        settings = settings_with(lizard_limits={"ccn": "ten", "length": 0, "arguments": 4})

        self.assertEqual({"ccn": 15, "length": 80, "arguments": 4}, settings.lizard_limits)

    def test_takes_a_lap_limit_that_is_not_a_whole_number_above_zero_as_none(self):
        for limit in (0, -1, 2.5, True, "3"):
            with self.subTest(limit=limit):
                self.assertEqual(0, settings_with(lap_limit=limit).lap_limit)

    def test_keeps_only_the_worker_commands_that_are_text(self):
        self.assertEqual(("make", "make lint"), settings_with(worker_commands=["make", 3, "make lint"]).worker_commands)

    def test_refuses_a_full_suite_when_no_app_has_a_test_command_in_words_that_point_at_onboarding(self):
        settings = settings_with(apps=[stored_app(test=None, test_full=None, test_target=None)])

        with self.assertRaisesRegex(SettingsError, f"no app in {re.escape(str(SETTINGS_FILE))} has a test command.*onboard"):
            settings.full_suite()

    def test_works_the_derived_lists_out_from_the_apps_and_ignores_the_ones_an_older_write_stored(self):
        settings = settings_with(
            apps=[stored_app(name="first", test="pytest", test_full="-q", hand_run=[self.HAND_RUN]),
                  stored_app(name="docs", test=None, test_full=None, test_target=None),
                  stored_app(name="last", test="make test", test_full=None)],
            full_suite=["stale"], untested_apps=["stale"], hand_run=[self.GROUP])

        self.assertEqual((SuiteCommand("first", "pytest -q", 3600.0), SuiteCommand("last", "make test", 3600.0)),
                         settings.full_suite())
        self.assertEqual(("docs",), settings.untested_apps())
        self.assertEqual((HandRunGroup("first", "slow", "it takes minutes", "pytest -m slow"),), settings.hand_run())

    def test_names_an_untested_app_only_when_a_text_holds_its_name_as_a_whole_word(self):
        settings = settings_with(apps=[stored_app(name="jidoka", test=None, test_full=None, test_target=None),
                                       stored_app(name="docs", test=None, test_full=None, test_target=None),
                                       stored_app(name="shop")])

        self.assertEqual(("jidoka",), settings.untested_apps_named_in(["Fix projects/jidoka/plugin", "shop only"]))
        self.assertEqual(("docs",), settings.untested_apps_named_in(["The Docs app"]))
        self.assertEqual((), settings.untested_apps_named_in(["Change jidoka-ui and the shop", "docsite"]))

    def test_gives_each_full_suite_command_the_time_it_may_run_and_the_default_to_an_app_with_none(self):
        settings = settings_with(
            apps=[stored_app(name="slow", suite_seconds_limit=3600),
                  stored_app(name="plain", suite_seconds_limit=None),
                  stored_app(name="docs", test=None, test_full=None, test_target=None, suite_seconds_limit=None)])

        self.assertEqual([("slow", 3600.0), ("plain", DEFAULT_SUITE_SECONDS_LIMIT)],
                         [(each.app, each.seconds_limit) for each in settings.full_suite()])

    def test_the_validation_wait_is_every_suite_limit_and_every_spec_limit_plus_the_slack(self):
        settings = settings_with(
            apps=[stored_app(name="slow", suite_seconds_limit=3600, spec_seconds_limit=100, acceptance="specs"),
                  stored_app(name="plain", suite_seconds_limit=None, spec_seconds_limit=None, acceptance=None),
                  stored_app(name="docs", test=None, test_full=None, test_target=None, suite_seconds_limit=None,
                             spec_seconds_limit=7, acceptance=None)])

        self.assertEqual(3600 + DEFAULT_SUITE_SECONDS_LIMIT + 100 + VALIDATION_SLACK_SECONDS,
                         settings.validation_wait_seconds())

    def test_a_landing_message_keeps_its_attribution_trailers_only_when_the_settings_say_so(self):
        message = "Add the till\n\nCo-Authored-By: Someone <someone@example.com>\n"

        self.assertEqual(message, settings_with(commit_attribution=True).commit_message(message))
        self.assertEqual("Add the till", settings_with().commit_message(message))

    def test_a_trailer_block_of_only_attribution_lines_goes_with_the_blank_line_before_it(self):
        self.assertEqual("Add the till",
                         without_attribution_trailers("Add the till\n\nco-authored-by: A\nCO-AUTHORED-BY: B\n"))

    def test_a_trailer_block_that_holds_other_lines_keeps_them(self):
        self.assertEqual("Add the till\n\nSigned-off-by: A",
                         without_attribution_trailers("Add the till\n\nSigned-off-by: A\nCo-Authored-By: B"))

    def test_gives_no_hand_run_groups_and_no_untested_apps_when_every_app_is_tested_and_runs_whole(self):
        settings = settings_with(apps=[stored_app()])

        self.assertEqual((), settings.hand_run())
        self.assertEqual((), settings.untested_apps())


class StoredSettingsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "home"
        self.main_tree = Path(folder.name) / "shop"

    def store(self, text: str) -> None:
        path = settings_path(self.home, self.main_tree)
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")

    def test_reading_the_stored_object_of_a_repo_with_no_settings_gives_an_empty_object(self):
        self.assertEqual({}, read_stored(self.home, self.main_tree))

    def test_reading_the_stored_object_gives_what_is_stored_for_the_main_tree(self):
        self.store('{"lap_limit": 3}')

        self.assertEqual({"lap_limit": 3}, read_stored(self.home, self.main_tree))

    def test_reading_settings_gives_the_fields_of_what_is_stored_for_the_main_tree(self):
        self.store('{"lap_limit": 3}')

        settings = read_settings(self.home, self.main_tree)

        self.assertEqual(3, settings.lap_limit)
        self.assertEqual(settings_path(self.home, self.main_tree), settings.path)

    def test_finding_the_settings_of_a_repo_with_none_gives_none_and_of_one_with_some_gives_their_fields(self):
        self.assertIsNone(find_settings(self.home, self.main_tree))

        self.store('{"lap_limit": 3}')

        self.assertEqual(3, find_settings(self.home, self.main_tree).lap_limit)

    def test_the_submodule_checkout_of_a_repo_with_no_limit_in_its_settings_has_the_limit_of_any_other_git_call(self):
        self.assertEqual(float(COMMAND_TIMEOUT_SECONDS), submodule_seconds_limit(self.home, self.main_tree))

        self.store('{"lap_limit": 3}')

        self.assertEqual(float(COMMAND_TIMEOUT_SECONDS), submodule_seconds_limit(self.home, self.main_tree))

    def test_the_submodule_checkout_has_the_limit_the_stored_settings_give(self):
        self.store('{"lap_limit": 3, "submodule_seconds_limit": 600}')

        self.assertEqual(600.0, submodule_seconds_limit(self.home, self.main_tree))

    def test_a_repo_with_no_settings_is_refused_in_the_one_wording_that_points_at_onboarding(self):
        wording = f"no settings for {self.main_tree} in {self.home / 'repos'}. Run /jidoka:onboard to record them"
        for read in (read_settings, require_stored):
            with self.subTest(read=read.__name__), self.assertRaises(SettingsError) as refused:
                read(self.home, self.main_tree)
            self.assertEqual(wording, str(refused.exception))

    def test_a_settings_file_that_holds_an_empty_object_is_refused_in_the_same_words(self):
        self.store("{}")

        with self.assertRaisesRegex(SettingsError, "^no settings for .*Run /jidoka:onboard to record them$"):
            read_settings(self.home, self.main_tree)


if __name__ == "__main__":
    unittest.main()
