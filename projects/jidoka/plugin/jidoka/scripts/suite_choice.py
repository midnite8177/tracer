"""Chooses the suites a landing runs from the paths its diff changes.

The diff reaches an app when it changes a file that one of the app's `paths` globs matches. Landing runs the suite of
every app the diff reaches and of every app that depends on one, directly or through another app. A file that a
`docs_only` glob of the repo settings matches reaches no app, even when an app's globs match it too.

The choice is every suite when the settings cannot tell what a changed file reaches: an app has no `paths`, an app's
entry holds something the writer refuses, an app depends on one the settings lack, or a changed file matches no glob.

In a glob, `*`, `?` and `[...]` match within one part of a path, and a part that is `**` matches any number of parts.
A glob that ends in `/**` matches every file below that folder. Letter case counts.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase

from settings_reader import App, Settings, SuiteCommand

FILES_NAMED = 5


@dataclass(frozen=True)
class SuiteChoice:
    """The suites a landing runs, and the account of which run, which do not and why, as Markdown."""
    commands: tuple[SuiteCommand, ...]
    account: str


def matches(path: str, glob: str) -> bool:
    return parts_match(path.split("/"), glob.split("/"))


def parts_match(parts: Sequence[str], globs: Sequence[str]) -> bool:
    if not globs:
        return not parts
    if globs[0] == "**":
        if len(globs) == 1:
            return bool(parts)
        return any(parts_match(parts[skipped:], globs[1:]) for skipped in range(len(parts)))
    return bool(parts) and fnmatchcase(parts[0], globs[0]) and parts_match(parts[1:], globs[1:])


def matches_any(path: str, globs: Iterable[str]) -> bool:
    return any(matches(path, glob) for glob in globs)


def named_files(files: Sequence[str]) -> str:
    shown = ", ".join(files[:FILES_NAMED])
    left = len(files) - FILES_NAMED
    return f"{shown} and {left} more" if left > 0 else shown


def settings_gap(settings: Settings) -> str | None:
    """Why the settings cannot tell which apps a changed file reaches, or None when they can."""
    known = {app.name for app in settings.apps}
    for app in settings.apps:
        problems = settings.app_problems.get(app.name, ())
        if problems:
            return f"the repo settings for {app.name} have a problem: {problems[0]}"
        if not app.paths:
            return f"{app.name} has no paths in the repo settings"
        missing = [name for name in app.depends_on if name not in known]
        if missing:
            return f"{app.name} depends on {', '.join(missing)}, which the repo settings lack"
    return None


def dependencies_of(app: App, apps: Mapping[str, App]) -> set[str]:
    """The names of every app that this one depends on, directly or through another app."""
    found: set[str] = set()
    waiting = list(app.depends_on)
    while waiting:
        name = waiting.pop()
        if name not in found:
            found.add(name)
            waiting += apps[name].depends_on
    return found


def every_suite(settings: Settings, reason: str) -> SuiteChoice:
    commands = settings.full_suite()
    return SuiteChoice(commands, f"Landing runs every suite, because {reason}.\n\n"
                                 f"- Runs: {', '.join(command.app for command in commands)}")


def choose_suites(settings: Settings, changed: Iterable[str]) -> SuiteChoice:
    """The suites to run for a diff that changes these paths, each relative to the repo root with forward slashes."""
    gap = settings_gap(settings)
    if gap is not None:
        return every_suite(settings, gap)
    files = [path for path in sorted(changed) if not matches_any(path, settings.docs_only)]
    unowned = [path for path in files if not any(matches_any(path, app.paths) for app in settings.apps)]
    if unowned:
        return every_suite(settings, f"no app's paths match {named_files(unowned)}")
    reached = {app.name for app in settings.apps if any(matches_any(path, app.paths) for path in files)}
    return suites_reached(settings, reached)


def suites_reached(settings: Settings, reached: set[str]) -> SuiteChoice:
    """The suites of the reached apps and of the apps that depend on them, in app order."""
    apps = {app.name: app for app in settings.apps}
    suites = {command.app: command for command in settings.full_suite()}
    commands, lines = [], []
    for app in settings.apps:
        needed = [name for name in apps if name in reached and name in dependencies_of(app, apps)]
        if app.name in reached:
            reason = "the diff changes its files"
        elif needed:
            reason = f"it depends on {', '.join(needed)}"
        else:
            lines.append(f"- Skips {app.name}: the diff changes no file of it or of an app it depends on")
            continue
        if app.name in suites:
            commands.append(suites[app.name])
            lines.append(f"- Runs {app.name}: {reason}")
        else:
            lines.append(f"- Skips {app.name}: {reason}, but it has no test command")
    opening = ("Landing runs the suites of the apps the diff reaches." if commands
               else "Landing runs no suite, because the diff reaches no app that has one.")
    return SuiteChoice(tuple(commands), "\n".join([opening, "", *lines]))
