"""Reads the settings jidoka keeps for one repo on this machine, and holds the schema they are stored under.

The settings live in <jidoka-home>/repos/<key>.json, where the key comes from the path of the repo's main
worktree, so every worktree of the repo finds the same file. The home is --jidoka-home, else $JIDOKA_HOME, else
~/.jidoka.

A script that needs a repo's settings asks for them here by the main worktree. `read_settings` gives one `Settings`
value, whose fields are checked once, and refuses with the one wording every caller shares when the repo has none;
`find_settings` gives None instead, for the scripts that work in a repo before it is onboarded. Only the writer,
repo_settings.py, works on the stored object itself (`read_stored`). The module also holds the
whole schema of the stored settings, in two tables at its end: `REPO_KEYS` for the keys of the settings and
`APP_KEYS` for the keys of an app. A key's entry holds its check, its default and how it is read, so a new key is one
entry, and the one field it adds to `Settings`; the import fails when the entries' readings and the fields of
`Settings` do not match one to one. `APP_RULES` holds the checks that read across the keys of one app. The tables
drive the checks (`problems_in`) that the writer applies before it stores anything and the readers rely on, and the
reading of `Settings` and `App`. The hand-run groups keep their own keys. `slot_variables` is the one
rule for the variables a worker may set by the settings' `slot_use`, which the app process script and the lap mod share.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass, fields
from pathlib import Path, PurePosixPath

import commands as runners
import routes
import target_placeholder

GIT_TIMEOUT_SECONDS = 30
SUBMODULE_SECONDS_LIMIT = "submodule_seconds_limit"
DEFAULT_SUITE_SECONDS_LIMIT = 1800.0
VALIDATION_SLACK_SECONDS = 600
GLOSSARY_AND_ADRS = "glossary_and_adrs"
COMMITTED, PRIVATE = "committed", "private"
LIZARD_LIMITS = "lizard_limits"
LIZARD_METRICS = ("ccn", "length", "arguments")
DEFAULT_LIZARD_LIMITS = {"ccn": 15, "length": 80, "arguments": 6}
HAND_RUN_KEYS = ["name", "exclusion", "command", "reason"]
NO_TESTS = "an app with no test command has null for test, test_target and test_full, and [] for hand_run"
TEST_SCOPES = ["targeted", "full"]
APP_KINDS = ["program", "library"]
BUILT_IN_COMMANDS_FILE = "built_in_commands.json"
RULE_CONFLICTS = "rule_conflicts"
COMMIT_ATTRIBUTION = "commit_attribution"
DOCS_ONLY = "docs_only"
A_LIST_OF_GLOBS = "a list of globs relative to the repo root, such as src/**"
RULE_CONFLICT_KEYS = ["repo_rule", "written_in", "overrules"]
WORD = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
NOT_A_PLAIN_PATH = re.compile(r"[*?\[\]{}<>$~=:|&;()]|\.\.")
OUTPUT_OPTIONS = frozenset({"-o", "--output", "--out", "--outdir", "--out-dir", "--output-dir", "--outputdir",
                            "--results-directory", "--artifacts-path", "--dest", "--destdir"})
REDIRECT = re.compile(r"\d*>>?")
ATTRIBUTION_TRAILER = re.compile(r"\s*co-authored-by:", re.IGNORECASE)
LOADING_NAMES = ("PATH", "SHELL", "HOME", "IFS", "ENV")
LOADING_PREFIXES = ("LD_", "DYLD_", "BASH_", "PYTHON", "NODE_", "RUBY", "PERL", "JAVA", "_JAVA", "JIDOKA_")


class SettingsError(Exception):
    """A reason a script stops on the repo settings, worded for the person who reads stderr."""


@dataclass(frozen=True)
class HandRun:
    """One group of an app's tests that the full suite leaves out, as the stored settings hold it."""
    name: str
    exclusion: str
    command: str
    reason: str


@dataclass(frozen=True)
class SuiteCommand:
    """One command of the full suite, the app whose tests it runs, and the seconds it may run before a run of it is
    ended."""
    app: str
    command: str
    seconds_limit: float


@dataclass(frozen=True)
class HandRunGroup:
    """A group of an app's tests that the full suite leaves out, with the app's name and the command the human runs
    it with."""
    app: str
    name: str
    reason: str
    command: str


@dataclass(frozen=True)
class App:
    """One app of the repo as the stored settings hold it. A field is None when the app has none of it, and
    hand_run is empty when every test of the app runs in the full suite. spec_command runs every acceptance spec of
    the app, and spec_target follows it to run one, with one <...> placeholder for the spec's name. spec_list prints
    the name of each spec the app holds, one to a line, which spec_command cannot do. spec_seconds_limit
    is how many seconds a validation's run of the app's specs may take before acceptance shows the slowest specs and
    a design finding names the protocol driver. suite_seconds_limit is how many seconds a run of the app's full-suite
    command may take before validation ends it and reports it timed out; None means the default. paths holds the globs
    of the files the app owns, empty when the settings do not say, and depends_on the names of the apps it depends on;
    suite_choice.py reads both to choose the suites a landing runs."""
    name: str
    kind: str | None
    build: str | None
    run: str | None
    test: str | None
    test_full: str | None
    test_target: str | None
    way_in: str | None
    acceptance: str | None
    spec_command: str | None
    spec_target: str | None
    spec_list: str | None
    spec_seconds_limit: float | None
    suite_seconds_limit: float | None
    paths: tuple[str, ...]
    depends_on: tuple[str, ...]
    hand_run: tuple[HandRun, ...]

    @property
    def full_suite_command(self) -> str | None:
        """The test command followed by test_full when there is one; None for an app with no test command."""
        if self.test is None:
            return None
        return self.test if self.test_full is None else f"{self.test} {self.test_full}"

    @property
    def targeted_command(self) -> str | None:
        """The test command followed by the test_target, its placeholder left in; the test command alone for an app
        whose test takes no filter and so has no test_target; None for an app with no test command."""
        if self.test is None:
            return None
        return self.test if self.test_target is None else f"{self.test} {self.test_target}"

    def targeted_command_for(self, test_filter: str) -> str | None:
        """The command that runs the tests the filter selects: the test command followed by the test_target with the
        filter in its one placeholder, quoted for the shell. An app whose test takes no filter, with no test_target or
        one with no placeholder, gets its targeted command as it is, and the filter is ignored. None for an app with no
        test command; raises SettingsError for a test_target with more than one placeholder."""
        command, target = self.targeted_command, self.test_target
        if command is None or target is None:
            return command
        count = placeholder_count(target)
        if count > 1:
            raise SettingsError(too_many_placeholders(f"the test_target of app {self.name!r}", target, count))
        if count == 0:
            return command
        return f"{self.test} {target_placeholder.filled(target, test_filter)}"


@dataclass(frozen=True)
class MissingPath:
    """A repo path that a stored command names and that does not exist. owner says whose command it is, such as
    "the run command of the app shop"."""
    owner: str
    command: str
    path: str


@dataclass(frozen=True)
class Settings:
    """The settings stored for one repo on this machine, checked once as they were read. worker_commands is empty
    and lap_limit is 0 when the repo has none. The full suite, the untested apps and the hand-run groups are worked
    out from the apps each time they are asked for, so a change to an app's test command reaches every script at
    once. commit_attribution is True only when the settings say so, so a repo with no such setting drops the
    attribution trailers from the commits it lands. submodule_seconds_limit is how long a new worktree's submodule
    checkout may run, or None for the limit of any other git call. docs_only holds the globs of the files whose change
    needs no suite at landing."""
    path: Path
    apps: tuple[App, ...]
    app_problems: dict[str, tuple[str, ...]]
    worker_commands: tuple[str, ...]
    slot_use: str | None
    lap_limit: int
    lizard_limits: dict[str, int]
    private_docs: tuple[str, ...]
    commit_attribution: bool
    submodule_seconds_limit: float | None
    docs_only: tuple[str, ...]

    def find_app(self, name: str) -> App | None:
        """The first app that has the name, or None when none has it."""
        return next((app for app in self.apps if app.name == name), None)

    def app_named(self, name: str) -> App:
        """The first app that has the name; raises SettingsError when none has it or its entry has a problem the
        write refuses."""
        found = self.find_app(name)
        if found is None:
            raise SettingsError(f"the repo settings have no app named {name!r}; "
                                f"the apps are {', '.join(app.name for app in self.apps)}")
        problems = self.app_problems.get(name, ())
        if problems:
            raise SettingsError(f"the repo settings for app {name!r} are incomplete: {'; '.join(problems)}. "
                                f"Run {routes.slash_command('onboard')} to record them")
        return found

    def full_suite(self) -> tuple[SuiteCommand, ...]:
        """The full-suite command of every app that has a test command, with the app and the seconds it may run (the
        app's `suite_seconds_limit`, else the default), in app order; raises SettingsError when no app has one."""
        commands = tuple(SuiteCommand(app.name, command, app.suite_seconds_limit or DEFAULT_SUITE_SECONDS_LIMIT)
                         for app in self.apps if (command := app.full_suite_command) is not None)
        if not commands:
            raise SettingsError(f"no app in {self.path} has a test command, so the repo has no full suite. "
                                f"Run {routes.slash_command('onboard')} to record one")
        return commands

    def validation_wait_seconds(self) -> float:
        """The longest a call that runs validation may take: every full-suite command's limit and every app's
        `spec_seconds_limit` summed, plus the time that worktrees, merges and records take. A host ends a foreground
        call long before this, so the caller runs it in the background with a timeout of this long."""
        specs = sum(app.spec_seconds_limit or 0 for app in self.apps if app.acceptance is not None)
        return sum(command.seconds_limit for command in self.full_suite()) + specs + VALIDATION_SLACK_SECONDS

    def commit_message(self, message: str) -> str:
        """The message a landing commits, as given when the repo keeps attribution trailers, else without them."""
        return message if self.commit_attribution else without_attribution_trailers(message)

    def untested_apps(self) -> tuple[str, ...]:
        """The names of the apps with no test command, in app order."""
        return tuple(app.name for app in self.apps if app.test is None)

    def untested_apps_named_in(self, texts: Iterable[str]) -> tuple[str, ...]:
        """The apps with no test command whose name one of the texts holds as a whole word, in app order. A bead
        names the apps its work changes in its title and description, and an app's entry may hold no paths to match a
        diff against."""
        return names_held_by(self.untested_apps(), texts)

    def missing_command_paths(self, repo: Path) -> tuple[MissingPath, ...]:
        """Every repo path that a command of the settings names and that does not exist in the repo, with the
        command, in settings order: each app's build, run, test, test_full, test_target, spec_command, spec_target
        and hand-run commands, then the worker commands. An app's way_in is prose, so it is not read."""
        named = [(f"the {key} command of the app {app.name}", command)
                 for app in self.apps for key, command in app_command_fields(app) if command is not None]
        named += [(f"the hand-run command of the app {app.name}", group.command)
                  for app in self.apps for group in app.hand_run]
        named += [("the worker command", command) for command in self.worker_commands]
        return tuple(MissingPath(owner, command, path) for owner, command in named
                     for path in repo_paths_in(command) if not (repo / path).exists())

    def hand_run(self) -> tuple[HandRunGroup, ...]:
        """The hand-run groups of every app, in app order, each with the app's name."""
        return tuple(HandRunGroup(app.name, group.name, group.reason, group.command)
                     for app in self.apps for group in app.hand_run)


def without_attribution_trailers(message: str) -> str:
    """The message without the Co-Authored-By lines of its last paragraph, the trailer block, whatever their case.

    A paragraph that held only such lines goes with them, and so does the blank line before it.
    """
    lines = message.rstrip().splitlines()
    start = len(lines)
    while start > 0 and lines[start - 1].strip():
        start -= 1
    block = [line for line in lines[start:] if not ATTRIBUTION_TRAILER.match(line)]
    if start == 0 or block:
        return "\n".join([*lines[:start], *block])
    return "\n".join(lines[:start]).rstrip()


def placeholder_count(target: str) -> int:
    return len(target_placeholder.PLACEHOLDER.findall(target))


def too_many_placeholders(owner: str, target: str, count: int) -> str:
    return f"{owner} is {target!r}, which needs at most one <...> placeholder for the filter and has {count}"


def names_held_by(names: Iterable[str], texts: Iterable[str]) -> tuple[str, ...]:
    """The names that one of the texts holds as a whole word, ignoring case, in the order of the names. A hyphen
    joins words, so an app named jidoka is not named by the text jidoka-ui."""
    held = [text.lower() for text in texts]
    return tuple(name for name in names
                 if any(re.search(rf"(?<![\w-]){re.escape(name.lower())}(?![\w-])", text) for text in held))


def app_command_fields(app: App) -> list[tuple[str, str | None]]:
    """The fields of an app that hold command words, each with its key."""
    return [("build", app.build), ("run", app.run), ("test", app.test), ("test_full", app.test_full),
            ("test_target", app.test_target), ("spec_command", app.spec_command),
            ("spec_target", app.spec_target), ("spec_list", app.spec_list)]


def is_plain_repo_path(word: str) -> bool:
    return "/" in word and "://" not in word and not NOT_A_PLAIN_PATH.search(word) and is_repo_path(word)


def repo_paths_in(command: str) -> list[str]:
    """The words of a command that read as a path inside the repo: a relative word with a slash in it and no URL,
    placeholder, glob, variable or assignment, which a person would not write as a plain path. The value of an
    option counts, whether it follows the option as `--project=path` or as `--project path`. A destination the
    command writes, which a clean checkout lacks, does not: the value of an output option such as `-o` and the word
    after a redirect."""
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    found: list[str] = []
    destination_follows = False
    for word in words:
        was_destination, destination_follows = destination_follows, False
        if word.startswith("-"):
            option, joined, value = word.partition("=")
            destination_follows = option in OUTPUT_OPTIONS and not joined
            candidate = value if joined and option not in OUTPUT_OPTIONS else ""
        elif REDIRECT.fullmatch(word):
            destination_follows, candidate = True, ""
        else:
            candidate = "" if was_destination else word
        if candidate and is_plain_repo_path(candidate):
            found.append(candidate)
    return found


def is_loading_name(name: str) -> bool:
    return name in LOADING_NAMES or name.startswith(LOADING_PREFIXES)


def slot_variables(settings: Settings) -> set[str]:
    """The names a worker may set for its slot, with `--env` of the app process script or in front of a listed
    command: the words of the settings' `slot_use`, in capitals, less the names that change how a program is found or
    loaded. A name matches exactly, so lower case is no name."""
    words = WORD.findall(settings.slot_use) if settings.slot_use is not None else []
    return {word.upper() for word in words if not is_loading_name(word.upper())}


def jidoka_home(flag: str | None) -> Path:
    named = flag or os.environ.get("JIDOKA_HOME") or "~/.jidoka"
    return Path(named).expanduser().resolve()


def main_worktree(folder: Path, timeout_seconds: float) -> Path:
    """The common dir is the main worktree's .git, and git may print it relative to the folder."""
    try:
        done = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=folder, capture_output=True,
                              text=True, encoding="utf-8", timeout=timeout_seconds)
    except (OSError, subprocess.SubprocessError) as error:
        raise SettingsError(f"git could not run in {folder}: {error}") from error
    common = done.stdout.strip()
    if done.returncode != 0 or not common:
        raise SettingsError(f"{folder} is not inside a git repo")
    return (folder / common).resolve().parent


def settings_path(home: Path, main_tree: Path) -> Path:
    digest = hashlib.sha256(str(main_tree).encode("utf-8")).hexdigest()[:8]
    return home / "repos" / f"{main_tree.name}-{digest}.json"


def load(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise SettingsError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise SettingsError(f"{path} does not hold a JSON object")
    return data


def read_stored(home: Path, main_tree: Path) -> dict:
    """The object stored for the main worktree, as the writer merges into it; empty when the repo has none."""
    return load(settings_path(home, main_tree))


def require_stored(home: Path, main_tree: Path) -> dict:
    """The object stored for the main worktree; raises SettingsError, pointing at onboarding, when the repo has
    none."""
    path = settings_path(home, main_tree)
    stored = load(path)
    if not stored:
        raise SettingsError(f"no settings for {main_tree} in {path.parent}. Run {routes.slash_command('onboard')} to record them")
    return stored


def read_settings(home: Path, main_tree: Path) -> Settings:
    """The settings stored for the main worktree; raises SettingsError, pointing at onboarding, when the repo has
    none."""
    return settings_of(require_stored(home, main_tree), settings_path(home, main_tree))


def find_settings(home: Path, main_tree: Path) -> Settings | None:
    """The settings stored for the main worktree, or None when the repo has none."""
    path = settings_path(home, main_tree)
    stored = load(path)
    return settings_of(stored, path) if stored else None


def submodule_seconds_limit(home: Path, main_tree: Path) -> float:
    """How long a new worktree's submodule checkout may run: the repo settings' `submodule_seconds_limit`, else the
    limit of any other git call, which is also the limit of a repo with no settings."""
    settings = find_settings(home, main_tree)
    if settings is None or settings.submodule_seconds_limit is None:
        return float(runners.COMMAND_TIMEOUT_SECONDS)
    return settings.submodule_seconds_limit


def built_in_commands(home: Path) -> list[str]:
    """The commands the human added to the built-in list on this machine; none when the file is missing."""
    path = home / BUILT_IN_COMMANDS_FILE
    if not path.is_file():
        return []
    try:
        commands = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise SettingsError(f"{path} is not valid JSON: {error}") from error
    if not (isinstance(commands, list) and all(map(is_text, commands))):
        raise SettingsError(f"{path} does not hold a list of commands")
    return commands


def is_text(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def list_of(value: object) -> list:
    return value if isinstance(value, list) else []


def text_or_null(value: object) -> bool:
    return value is None or is_text(value)


def is_repo_path(value: object) -> bool:
    if not is_text(value):
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and ".." not in path.parts and str(path) != "."


def is_repo_glob(value: object) -> bool:
    """True for a glob that can match a path as git prints it, which never starts with ./ or ends in a slash."""
    return is_repo_path(value) and not value.startswith("./") and not value.endswith("/")


def is_list_of_globs(value: object) -> bool:
    return isinstance(value, list) and all(map(is_repo_glob, value))


def globs_of(value: object) -> tuple[str, ...]:
    return tuple(value) if is_list_of_globs(value) else ()


def names_of(value: object) -> tuple[str, ...]:
    return tuple(each for each in list_of(value) if is_text(each))


def text_of(value: object) -> str | None:
    return value if is_text(value) else None


def is_positive_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def limit_of(value: object) -> float | None:
    return float(value) if is_positive_number(value) else None


def name_of(value: object) -> str | None:
    return str(value) if value else None


def hand_run_of(listed: object) -> tuple[HandRun, ...] | None:
    if not isinstance(listed, list):
        return None
    return tuple(HandRun(*(str(group.get(key) or "") for key in HAND_RUN_KEYS))
                 for group in listed if isinstance(group, dict))


def app_of(entry: dict) -> App:
    """The App a stored entry holds, each field read by its key's entry in APP_KEYS."""
    return App(**{key: spec.field_of(entry.get(key)) for key, spec in APP_KEYS.items()})


def apps_of(settings: dict) -> list[App]:
    """The apps of stored settings, in the order the settings list them. Settings with no apps give none, and an
    entry that is not a JSON object is left out."""
    listed = settings.get("apps")
    return [app_of(entry) for entry in (listed if isinstance(listed, list) else []) if isinstance(entry, dict)]


def problems_of_app(settings: dict, name: str) -> list[str]:
    """The problems of the first app of the settings that has the name, as the write refuses them; none when no
    app has the name."""
    listed = settings.get("apps")
    for index, entry in enumerate(listed if isinstance(listed, list) else []):
        if isinstance(entry, dict) and entry.get("name") == name:
            return app_problems(index, entry)
    return []


def is_positive_whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def lizard_limits_of(stored: dict) -> dict[str, int]:
    """The limit of every lizard measure. It is the stored one when that is a whole number above zero, else the default."""
    held = stored.get(LIZARD_LIMITS)
    held = held if isinstance(held, dict) else {}
    return {metric: held[metric] if is_positive_whole(held.get(metric)) else DEFAULT_LIZARD_LIMITS[metric]
            for metric in LIZARD_METRICS}


def private_doc_paths(stored: dict) -> tuple[str, ...]:
    """The glossary and ADR paths the settings keep out of git; none when they are committed."""
    if stored.get(GLOSSARY_AND_ADRS) != PRIVATE:
        return ()
    return tuple(stored[key] for key in DOC_PATH_KEYS if is_repo_path(stored.get(key)))


def held_apps(stored: dict) -> tuple[App, ...]:
    return tuple(apps_of(stored))


def held_app_problems(stored: dict) -> dict[str, tuple[str, ...]]:
    return {app.name: tuple(problems_of_app(stored, app.name)) for app in apps_of(stored)}


def settings_of(stored: dict, path: Path) -> Settings:
    """Checks the stored object once and gives its fields, each read by its key's entry in REPO_KEYS. What the
    settings lack or hold wrongly becomes the field's empty value, so a script refuses only on what it needs."""
    read = {reading.field: reading.read(stored) for spec in REPO_KEYS.values() for reading in spec.readings}
    return Settings(path=path, **read)


def app_problems(index: int, app: object) -> list[str]:
    """The problems of one entry of the apps list: its name and the keys jidoka does not know first, since they say
    which entry the rest are about, then each key's own, in the order of APP_KEYS, then each rule of APP_RULES, which
    reads across keys."""
    if not isinstance(app, dict):
        return [f"apps[{index}] is not a JSON object"]
    name = app.get("name")
    label = f"app {name!r}" if is_text(name) else f"apps[{index}]"
    found = {key: spec.check(label, key, app) for key, spec in APP_KEYS.items()}
    problems = list(found["name"])
    unknown = sorted(set(app) - set(APP_KEYS))
    if unknown:
        problems.append(f"{label} has keys jidoka does not know: {', '.join(unknown)}")
    for key in APP_KEYS:
        if key != "name":
            problems += found[key]
    for rule_name, rule in APP_RULES.items():
        found[rule_name] = rule(label, app, found)
        problems += found[rule_name]
    return problems


def name_problems(label: str, key: str, app: dict) -> list[str]:
    return [] if is_text(app.get(key)) else [f"{label} has no name"]


def kind_problems(label: str, key: str, app: dict) -> list[str]:
    kind = app.get(key)
    return [] if kind in APP_KINDS else [f"{label} has kind {kind!r}; it must be one of {', '.join(APP_KINDS)}"]


def given_text_or_null(null_when: str, neither: str) -> AppCheck:
    """A check for a key the entry must carry, with text or null in it. null_when finishes "use null when" in the
    wording for a missing key, and neither names what the text should have been, as in "neither a command nor
    null"."""
    def check(label: str, key: str, app: dict) -> list[str]:
        if key not in app:
            return [f"{label} has no {key}; use null when {null_when}"]
        if not text_or_null(app[key]):
            return [f"{label} has a {key} that is neither {neither} nor null"]
        return []
    return check


def acceptance_problems(label: str, key: str, app: dict) -> list[str]:
    acceptance = app.get(key)
    if acceptance is None or is_repo_path(acceptance):
        return []
    return [f"{label} has an acceptance that is neither a folder inside the repo nor null"]


def spec_command_problems(label: str, key: str, app: dict) -> list[str]:
    return [] if text_or_null(app.get(key)) else [f"{label} has a {key} that is neither a command nor null"]


def spec_target_problems(label: str, key: str, app: dict) -> list[str]:
    return [] if text_or_null(app.get(key)) else [f"{label} has a {key} that is neither text nor null"]


def seconds_limit_problems(label: str, key: str, app: dict) -> list[str]:
    limit = app.get(key)
    if limit is None or is_positive_number(limit):
        return []
    return [f"{label} has a {key} that is neither a number of seconds above zero nor null"]


def paths_problems(label: str, key: str, app: dict) -> list[str]:
    paths = app.get(key)
    if paths is None or (paths and is_list_of_globs(paths)):
        return []
    return [f"{label} has {key} that are neither {A_LIST_OF_GLOBS} nor null"]


def depends_on_problems(label: str, key: str, app: dict) -> list[str]:
    names = app.get(key)
    if names is None or (isinstance(names, list) and all(map(is_text, names))):
        return []
    return [f"{label} has a {key} that is neither a list of app names nor null"]


TEST_KEYS = ("test", "test_target", "test_full")
TEST_COMMANDS_RULE = "test_commands"


def hand_run_key_problems(label: str, key: str, app: dict) -> list[str]:
    """The problems of the hand_run key and of the shape of its groups, whatever the test commands hold."""
    if key not in app:
        return [f"{label} has no hand_run; use [] when every test runs in the full suite"]
    groups = app[key]
    if not isinstance(groups, list):
        return [f"{label} has a hand_run that is not a list of groups"]
    problems = []
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            problems.append(f"{label} has a hand_run[{index}] that is not a JSON object")
            continue
        group_label = hand_run_group_label(label, index, group)
        unknown = sorted(set(group) - set(HAND_RUN_KEYS))
        if unknown:
            problems.append(f"{group_label} with keys jidoka does not know: {', '.join(unknown)}")
        problems += [f"{group_label} with no {each}" for each in HAND_RUN_KEYS if not is_text(group.get(each))]
    return problems


def hand_run_group_label(label: str, index: int, group: dict) -> str:
    name = group.get("name")
    return f"{label} has a hand_run group " + (repr(name) if is_text(name) else f"hand_run[{index}]")


def test_commands_problems(label: str, app: dict, found: dict[str, list[str]]) -> list[str]:
    """The problems of test, test_target and test_full together, once each holds text or null."""
    if any(found[key] for key in TEST_KEYS):
        return []
    if app["test"] is not None:
        count = placeholder_count(app["test_target"] or "")
        if count > 1:
            return [too_many_placeholders(f"the test_target of {label}", app["test_target"], count)]
        return []
    return [f"{label} has a {other} but no test command; {NO_TESTS}"
            for other in ("test_target", "test_full") if app[other] is not None]


def spec_problems(label: str, app: dict, found: dict[str, list[str]]) -> list[str]:
    """The problems of spec_command, spec_target and spec_list together, once each holds text or null. Each may be left
    out, which means null; an app may have an acceptance folder and no spec_command, and a run of its specs refuses it."""
    if found["spec_command"] or found["spec_target"] or found["spec_list"]:
        return []
    command, target = app.get("spec_command"), app.get("spec_target")
    problems = []
    if app.get("spec_list") is not None and command is None:
        problems.append(f"{label} has a spec_list but no spec_command")
    if command is not None and app.get("acceptance") is None:
        problems.append(f"{label} has a spec_command but no acceptance folder")
    if command is not None and target is None:
        problems.append(f"{label} has a spec_command but does not say how to target a spec")
    if command is None and target is not None:
        problems.append(f"{label} has a spec_target but no spec_command")
    return problems


def hand_run_command_problems(label: str, app: dict, found: dict[str, list[str]]) -> list[str]:
    """The problems of the hand-run groups against the test commands, once the commands and the list of groups are
    sound: groups with no test command, and an exclusion that a command lacks."""
    groups = app.get("hand_run")
    if not isinstance(groups, list) or not groups or any(found[key] for key in (*TEST_KEYS, TEST_COMMANDS_RULE)):
        return []
    if app["test"] is None:
        return [f"{label} has hand_run groups but no test command; {NO_TESTS}"]
    commands = app_commands(app_of(app))
    return [f"{hand_run_group_label(label, index, group)} whose exclusion {group['exclusion']!r} is not in the "
            f"{kind}, {command!r}, so that command runs the group"
            for index, group in enumerate(groups) if isinstance(group, dict) and is_text(group.get("exclusion"))
            for kind, command in commands if group["exclusion"] not in command]


def app_commands(app: App) -> list[tuple[str, str]]:
    """The app's full-suite command and its targeted command, the placeholder left in, each named, for the
    commands it has."""
    named = [("full-suite command", app.full_suite_command), ("targeted command", app.targeted_command)]
    return [(kind, command) for kind, command in named if command is not None]


def problems_in(settings: dict) -> list[str]:
    """The problems of settings the writer is about to store, with the defaults filled in; none when they are whole."""
    problems = [f"{key} is missing" for key in GIVEN_KEYS if key not in settings]
    unknown = sorted(set(settings) - set(REPO_KEYS))
    if unknown:
        problems.append(f"the settings have keys jidoka does not know: {', '.join(unknown)}")
    for key, spec in REPO_KEYS.items():
        if key in settings:
            problems += spec.check(key, settings[key])
    return problems


def must_be(accepts: Callable[[object], bool], wording: str) -> RepoCheck:
    """A check that gives "<key> must be <wording>" for each value that `accepts` rejects."""
    def check(key: str, value: object) -> list[str]:
        return [] if accepts(value) else [f"{key} must be {wording}"]
    return check


def is_list_of_commands(value: object) -> bool:
    return isinstance(value, list) and all(map(is_text, value))


def lizard_limits_problems(limits: object) -> list[str]:
    if not isinstance(limits, dict):
        return [f"{LIZARD_LIMITS} must be an object with {', '.join(LIZARD_METRICS)}"]
    unknown = sorted(set(limits) - set(LIZARD_METRICS))
    problems = [f"{LIZARD_LIMITS} has keys jidoka does not know: {', '.join(unknown)}"] if unknown else []
    for metric in LIZARD_METRICS:
        value = limits.get(metric)
        if not is_positive_whole(value):
            problems.append(f"{LIZARD_LIMITS} needs a whole number above zero for {metric}")
    return problems


def rule_conflicts_problems(conflicts: object) -> list[str]:
    if not isinstance(conflicts, list):
        return [f"{RULE_CONFLICTS} must be a list of conflicts"]
    problems = []
    for index, conflict in enumerate(conflicts):
        label = f"{RULE_CONFLICTS}[{index}]"
        if not isinstance(conflict, dict):
            problems.append(f"{label} is not a JSON object")
            continue
        unknown = sorted(set(conflict) - set(RULE_CONFLICT_KEYS))
        if unknown:
            problems.append(f"{label} has keys jidoka does not know: {', '.join(unknown)}")
        problems += [f"{label} has no {key}" for key in RULE_CONFLICT_KEYS if not is_text(conflict.get(key))]
        if is_text(conflict.get("written_in")) and not is_repo_path(conflict["written_in"]):
            problems.append(f"{label} has a written_in that is not a path inside the repo, relative to its root")
    return problems


def apps_problems(apps: object) -> list[str]:
    if not isinstance(apps, list) or not apps:
        return ["apps must be a list that holds at least one app"]
    problems = []
    for index, app in enumerate(apps):
        problems += app_problems(index, app)
    names = [app.get("name") for app in apps if isinstance(app, dict)]
    repeated = sorted({name for name in names if isinstance(name, str) and names.count(name) > 1})
    if repeated:
        problems.append(f"more than one app is named {', '.join(repeated)}")
    problems += dependency_problems([app for app in apps if isinstance(app, dict)])
    if not any(isinstance(app, dict) and is_text(app.get("build")) for app in apps):
        problems.append("no app has a build command, so the repo has no build")
    if not any(isinstance(app, dict) and is_text(app.get("test")) for app in apps):
        problems.append("no app has a test command, so the repo has no full suite")
    return problems


def dependency_problems(apps: list[dict]) -> list[str]:
    """The names under depends_on that are the app's own or no app's. Two apps may depend on each other."""
    known = {name for app in apps if is_text(name := app.get("name"))}
    problems = []
    for app in apps:
        for name in names_of(app.get("depends_on")):
            if name == app.get("name"):
                problems.append(f"app {name!r} depends on itself")
            elif name not in known:
                problems.append(f"app {app.get('name')!r} depends on {name!r}, and no app has that name")
    return problems


RepoCheck = Callable[[str, object], list[str]]
AppCheck = Callable[[str, str, dict], list[str]]
AppRule = Callable[[str, dict, dict[str, list[str]]], list[str]]
GIVEN = object()


@dataclass(frozen=True)
class Reading:
    """One field of Settings and how the stored object gives it. read takes the whole stored object, because a field
    can depend on more than one key."""
    field: str
    read: Callable[[dict], object]


@dataclass(frozen=True)
class RepoKey:
    """Everything the settings reader knows of one key of the stored repo settings. check takes the key and the
    value stored under it and gives the problems that the writer refuses it for, worded for the person who reads
    them. default is what the writer stores when the human gives none, or GIVEN for a key the human must give.
    readings are the fields of Settings that the key feeds, none for a key that only the writer and the checks use.
    private_path is true for a key that holds a path which `glossary_and_adrs` can keep out of git."""
    check: RepoCheck
    default: object
    readings: tuple[Reading, ...]
    private_path: bool


@dataclass(frozen=True)
class AppKey:
    """Everything the settings reader knows of one key of an app entry. check takes the app's label, the key and
    the whole entry, and gives the problems that the writer refuses the key for, from the key alone; what keys hold
    against each other is a rule of APP_RULES. read gives the App's field from the stored value, or None when the value is missing or wrong, and default
    is the field then."""
    check: AppCheck
    default: object
    read: Callable[[object], object]

    def field_of(self, stored: object) -> object:
        read = self.read(stored)
        return self.default if read is None else read


IS_A_REPO_PATH = must_be(is_repo_path, "a path inside the repo, relative to its root")


# The keys are in the order their problems are told and the writer stores them: those the human must give, then
# those with a default.
REPO_KEYS: dict[str, RepoKey] = {
    "lap_test_scope": RepoKey(must_be(lambda value: value in TEST_SCOPES, f"one of {', '.join(TEST_SCOPES)}"),
                              GIVEN, (), False),
    "worker_commands": RepoKey(must_be(is_list_of_commands, "a list of commands"), GIVEN,
                               (Reading("worker_commands",
                                        lambda stored: tuple(each for each in list_of(stored.get("worker_commands"))
                                                             if isinstance(each, str))),), False),
    "slot_use": RepoKey(must_be(text_or_null, "text or null"), GIVEN,
                        (Reading("slot_use", lambda stored: text_of(stored.get("slot_use"))),), False),
    "lap_limit": RepoKey(must_be(is_positive_whole, "a whole number above zero"), GIVEN,
                         (Reading("lap_limit", lambda stored: stored["lap_limit"]
                                  if is_positive_whole(stored.get("lap_limit")) else 0),), False),
    "apps": RepoKey(lambda key, value: apps_problems(value), GIVEN,
                    (Reading("apps", held_apps), Reading("app_problems", held_app_problems)), False),
    "glossary": RepoKey(IS_A_REPO_PATH, "GLOSSARY.md", (), True),
    "adrs": RepoKey(IS_A_REPO_PATH, "docs/adr", (), True),
    GLOSSARY_AND_ADRS: RepoKey(must_be(lambda value: value in (COMMITTED, PRIVATE), f"one of {COMMITTED}, {PRIVATE}"),
                               COMMITTED, (Reading("private_docs", private_doc_paths),), False),
    RULE_CONFLICTS: RepoKey(lambda key, value: rule_conflicts_problems(value), [], (), False),
    LIZARD_LIMITS: RepoKey(lambda key, value: lizard_limits_problems(value), DEFAULT_LIZARD_LIMITS,
                           (Reading("lizard_limits", lizard_limits_of),), False),
    COMMIT_ATTRIBUTION: RepoKey(must_be(lambda value: isinstance(value, bool), "true or false"), False,
                                (Reading("commit_attribution",
                                         lambda stored: stored.get(COMMIT_ATTRIBUTION) is True),), False),
    SUBMODULE_SECONDS_LIMIT: RepoKey(must_be(lambda value: value is None or is_positive_number(value),
                                             "a number of seconds above zero or null"), None,
                                     (Reading("submodule_seconds_limit",
                                              lambda stored: limit_of(stored.get(SUBMODULE_SECONDS_LIMIT))),),
                                     False),
    DOCS_ONLY: RepoKey(must_be(is_list_of_globs, A_LIST_OF_GLOBS), [],
                       (Reading("docs_only", lambda stored: globs_of(stored.get(DOCS_ONLY))),), False),
}
GIVEN_KEYS = [key for key, spec in REPO_KEYS.items() if spec.default is GIVEN]
DEFAULTS = {key: spec.default for key, spec in REPO_KEYS.items() if spec.default is not GIVEN}
DOC_PATH_KEYS = [key for key, spec in REPO_KEYS.items() if spec.private_path]
DOCS_DEFAULTS = {key: DEFAULTS[key] for key in (*DOC_PATH_KEYS, GLOSSARY_AND_ADRS)}


def require_readings_to_match_settings() -> None:
    """Settings gets one field for each reading of REPO_KEYS, and path besides, so a typo in a reading's field or a
    field no key feeds stops the import, not the first read."""
    read = sorted(reading.field for spec in REPO_KEYS.values() for reading in spec.readings)
    held = sorted(each.name for each in fields(Settings) if each.name != "path")
    if read != held:
        raise RuntimeError(f"the readings of REPO_KEYS {read} are not the fields of Settings {held}")


require_readings_to_match_settings()

# The keys are in the order their problems are told.
APP_KEYS: dict[str, AppKey] = {
    "name": AppKey(name_problems, "", name_of),
    "kind": AppKey(kind_problems, None, text_of),
    "way_in": AppKey(given_text_or_null("it has none", "a command"), None, text_of),
    "build": AppKey(given_text_or_null("it has none", "a command"), None, text_of),
    "run": AppKey(given_text_or_null("it has none", "a command"), None, text_of),
    "acceptance": AppKey(acceptance_problems, None, text_of),
    "spec_command": AppKey(spec_command_problems, None, text_of),
    "spec_target": AppKey(spec_target_problems, None, text_of),
    "spec_list": AppKey(spec_command_problems, None, text_of),
    "spec_seconds_limit": AppKey(seconds_limit_problems, None, limit_of),
    "suite_seconds_limit": AppKey(seconds_limit_problems, None, limit_of),
    "paths": AppKey(paths_problems, (), globs_of),
    "depends_on": AppKey(depends_on_problems, (), names_of),
    "test": AppKey(given_text_or_null("the app has no test command", "text"), None, text_of),
    "test_target": AppKey(given_text_or_null("the app has no test command or its test takes no filter", "text"),
                          None, text_of),
    "test_full": AppKey(given_text_or_null("the full suite is the test command alone", "arguments"), None, text_of),
    "hand_run": AppKey(hand_run_key_problems, (), hand_run_of),
}

# The rules that read across the keys of one entry, in the order their problems are told, after every key's own. A
# rule takes the label, the entry and the problems found so far for each key and each earlier rule, and skips what a
# key's own check already refused.
APP_RULES: dict[str, AppRule] = {
    TEST_COMMANDS_RULE: test_commands_problems,
    "spec": spec_problems,
    "hand_run_commands": hand_run_command_problems,
}
