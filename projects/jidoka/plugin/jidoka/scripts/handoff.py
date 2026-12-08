#!/usr/bin/env python3
"""Hands an epic to the factory, once the epic passes the checks of its form.

Run it from inside any checkout of the repo. The epic's tasks are its
children that are neither closed nor epics.

`check <epic>` makes the checks and writes nothing. It prints the epic, the
name of its epic branch and its tasks as one JSON object, each task with
its title, status, the text of its Seams section and of its Demo section,
`missing`, the sections among "demo" and "seams" that its description lacks,
the track the rule below proposes, `why`, the reasons for that track,
`holdouts`, how many holdouts name it, and `specs`, the acceptance specs it
makes pass, as specs.py records them. It prints `spec_task` too, the id of
the epic's spec task, or an empty string. It prints `unrun_notes` too: each
sentence of the epic's description or of an open task's description that asks to
run a command after a task or the epic lands, as `source` (the bead that holds
it), `note` and `what_happens`, which says that the factory runs no command
then and will not run it. Such a note never stops the handoff, and `take`
prints `unrun_notes` as well. `check` prints `bench` too: the `id` and `title`
of each open task labeled bench, which the factory never takes, so no lap opens
for it and the epic parks with a question once only such tasks are left. The
human and the skill agree an area for each task from its Seams, and propose a
Demo and a Seams section for each task that lacks one. It also prints `presets`, the factory rules of the
bug-epic and improvement-epic presets, for the human to choose from, and
`budget`, the budget it proposes (budget_proposal.py): `proposed`, whole
dollars, `per_epic` (the epic's own stages, once), `per_task`, `tasks` and
`basis`: `ledger` when the repo's ledger gave both dollars, `fixed` when fixed
figures did, `mixed` when each gave one.

The track rule: a task is proposed on the simple track when no holdout names
it, its Seams section holds one line or one bullet, and the rest of its
description names no public API or type. Any other task is proposed on the
full track, with every reason that applies. The epic's spec task is always
proposed on the full track, because its lap alone changes the code beneath the
acceptance specs. A holdout that names a task
stands for the behavior a holdout or user would see.

`take <epic> --area <task>=<area> ... [--track <task>=<track> ...] [--preset
<preset>] [--budget <dollars>]` makes the same checks, and also refuses a task with no area, an
--area or --track that names a bead that is not one of the epic's tasks, and
a track that is neither simple nor full. Each --track flips the proposed
track of one task. Then it writes, with BEADS_ACTOR set to the repo's git
user.name: `lap.track` and `lap.area=<area>` in each task's metadata,
the epic branch's name as the epic's `factory.branch` metadata, the epic
branch itself, cut from main's head, one comment on the epic that holds the
task table and links the handoff page, and last the factory label. An epic
without the label has not been handed off, and a rerun of `take` finishes the
job: it reuses the branch the epic records and posts no second table. Before
it writes anything to a bead, handoff_page.py writes the page,
`<jidoka-home>/pages/<repo>/handoff-<epic>.html`, with the task table and the
epic's factory rules, preset included. A rerun replaces the page, and a page
that cannot be written refuses the handoff. With --preset, rules.py's
write sets the preset's factory rules just before the label, one comment for
each setting that changes. With --budget, the same writer sets the epic's
`budget` rule after the preset's, and a budget that is not a number of
dollars above zero refuses the handoff. Without it the epic keeps the machine
settings' default budget. Once the epic carries the label, pack_store.py
packs the repo's beads store, keeping every bead and every commit; a pack
that fails leaves the handoff done. It prints the epic, the branch, the
commit the branch is at, the page's path, `store`, which holds `packed` and
either the store's size in bytes `before` and `after` the pack or `why` it
failed, and the tasks as one JSON object. It starts nothing.

The checks, each refusal saying what to do, all reported at once:
  the epic or one of its tasks waits on an open bead outside the epic;
  the epic holds an epic;
  the epic has no tasks;
  an app that a task's title or description names, or that a holdout is of,
  has no test command, or the repo has no full suite;
  a repo settings command names a repo path that does not exist;
  a holdout names a task outside the epic;
  the epic already carries the factory label;
  an app that has holdouts or acceptance specs has no way in;
  the epic's spec has no Out of Scope section, or an empty one.
It also refuses a title with no letters or digits to name the epic branch
from, an epic branch that exists and that the epic does not record, and a
repo with no main branch.

The home is --jidoka-home, else $JIDOKA_HOME, else ~/.jidoka.

Exit codes:
  0  success.
  1  it refused, or a git or bd command failed, with the reason on stderr.
  2  a usage error.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import budget_proposal
import handoff_page
import holdouts
import lap_record
import pack_store
import routes
import settings_reader
import rules
import specs
import unrun_notes
from bench import slug
from commands import (COMMAND_TIMEOUT_SECONDS, FACTORY_LABEL, MAIN_REF, CommandError, bd_comments, comment_from_file,
                      env_as_git_user, head_of, keeping_reads, labels_of, run)
from epic_branch import branch_head
from epic_reader import BRANCH_KEY, Epic, EpicReadError, Rerun, Task, epic_of, problems_while_held
from lap_record import FULL_TRACK, SIMPLE_TRACK

BRANCH_PREFIX = "epic/"
TRACKS = (SIMPLE_TRACK, FULL_TRACK)
TABLE_HEADING = "Handoff:"
BUDGET_RULE = "budget"
OUT_OF_SCOPE_SECTION = re.compile(r"^#{1,6}[ \t]*Out[ \t]+of[ \t]+Scope[ \t]*:?[ \t]*(?:\n|\Z)(.*?)(?=^#{1,2}[ \t]|\Z)",
                                  re.MULTILINE | re.DOTALL | re.IGNORECASE)
OUT_OF_SCOPE_LINE = re.compile(r"\bOut[ \t]+of[ \t]+scope(?:\*\*)?[ \t]*:(?:\*\*)?[ \t]*\S", re.IGNORECASE)
SPEC_TASK_REASON = "it is the spec task, whose lap alone changes the code beneath the acceptance specs"
STOCK_DEMO = re.compile(r"The (?:epic|code in .+?) no longer has this problem, and the tests that reach it pass\.?")
STOCK_SEAMS = re.compile(r"The (?:epic|code in .+?), through the tests that reach it\.?")
SEAM_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
PUBLIC_API = re.compile(r"\bpublic[ \t]+(?:APIs?|types?|interfaces?|members?|class(?:es)?|methods?)\b",
                        re.IGNORECASE)


class HandoffError(Exception):
    """A reason the script writes nothing more, worded for the person who reads stderr."""


RERUN = Rerun(on_the_holding_epic="Hand off the epic that holds it")


def section_of(description: str, name: str) -> str:
    """The text of the description's `## <name>` section, or an empty string when it has none."""
    found = re.search(rf"^##[ \t]*{re.escape(name)}[ \t]*\n(.*?)(?=^##[ \t]|\Z)", description,
                      re.MULTILINE | re.DOTALL)
    return found.group(1).strip() if found else ""


def written_section_of(task: Task, name: str, stock: re.Pattern[str]) -> str:
    """The text of the section, or an empty string when it has none or holds only the stock line that names a file or
    the epic, which a person has not written or agreed to."""
    text = section_of(task.description, name)
    return "" if stock.fullmatch(text) else text


def seams_of(task: Task) -> str:
    return written_section_of(task, "Seams", STOCK_SEAMS)


def demo_of(task: Task) -> str:
    return written_section_of(task, "Demo", STOCK_DEMO)


def missing_of(task: Task) -> list[str]:
    """The sections among "demo" and "seams" that the task's description lacks."""
    return [name for name, text in (("demo", demo_of(task)), ("seams", seams_of(task))) if not text]


@dataclass(frozen=True)
class Proposal:
    """The track the rule gives a task, with every reason it gives it."""
    track: str
    why: str


def planned_branch(epic: Epic, main_tree: Path) -> tuple[str, list[str]]:
    """The epic branch's name, and the reasons it cannot be cut."""
    if epic.branch:
        return epic.branch, []
    name = slug(str(epic.shown.get("title") or ""))
    if not name:
        return "", [f"the title of {epic.id} has no letters or digits to name its epic branch from. "
                    "Retitle the epic"]
    branch = f"{BRANCH_PREFIX}{name}"
    if branch_head(branch, main_tree) is not None:
        return branch, [f"the branch {branch} already exists and {epic.id} does not record it. "
                        "Retitle the epic or delete the branch"]
    return branch, []


def no_task_problems(epic: Epic) -> list[str]:
    if epic.tasks:
        return []
    return [f"{epic.id} holds no open tasks. Add its tasks with bd create --parent {epic.id}, then hand it off"]


def out_of_scope_problems(epic: Epic) -> list[str]:
    """The spec is the epic's description, and it must say what the epic leaves out."""
    spec = str(epic.shown.get("description") or "")
    heading = OUT_OF_SCOPE_SECTION.search(spec)
    if OUT_OF_SCOPE_LINE.search(spec) is not None:
        return []
    if heading is None:
        return [f"the spec of {epic.id} has no Out of Scope section. Add one that says what the epic leaves "
                f"out, with bd update {epic.id} --description"]
    if not heading.group(1).strip():
        return [f"the Out of Scope section of the spec of {epic.id} is empty. Say what the epic leaves out, "
                f"with bd update {epic.id} --description"]
    return []


def command_path_problems(settings: settings_reader.Settings, main_tree: Path) -> list[str]:
    """Each repo settings command that names a repo path missing from the main tree, such as one left behind by a
    renamed project."""
    return [f"{missing.owner} {missing.command!r} names {missing.path}, which does not exist in the repo. "
            f"Run {routes.slash_command('onboard')} to record the command again"
            for missing in settings.missing_command_paths(main_tree)]


def problems_of(epic: Epic, branch_problems: list[str], home: Path, main_tree: Path) -> list[str]:
    """Every reason the epic cannot go to the factory, in the order of the checks."""
    settings = settings_reader.read_settings(home, main_tree)
    problems = [*problems_while_held(epic, settings), *command_path_problems(settings, main_tree),
                *no_task_problems(epic), *out_of_scope_problems(epic)]
    if FACTORY_LABEL in labels_of(epic.shown):
        problems.append(f"{epic.id} already carries the {FACTORY_LABEL} label, so the factory holds it. Start "
                        f"it with {routes.slash_command('factory')} {epic.id}")
    if head_of(MAIN_REF, main_tree) is None:
        problems.append("the repo has no main branch to cut the epic branch from")
    return problems + branch_problems


def refuse(epic: Epic, problems: list[str]) -> None:
    if problems:
        raise HandoffError(f"{epic.id} cannot go to the factory, and nothing was written:\n"
                           + "\n".join(f"  {problem}" for problem in problems))


def areas_of(given: list[str], epic: Epic) -> tuple[dict[str, str], list[str]]:
    """The area of each task from the --area arguments, and the problems with them."""
    task_ids = [task.id for task in epic.tasks]
    areas: dict[str, str] = {}
    problems = []
    for argument in given:
        bead, _, area = argument.partition("=")
        bead, area = bead.strip(), area.strip()
        if bead not in task_ids:
            problems.append(f"--area {argument} names {bead or 'no bead'}, which is not a task of {epic.id}. "
                            "Give areas only to the epic's tasks")
        elif area:
            areas[bead] = area
    problems += [f"{task} has no area. Pass --area {task}=<area>" for task in task_ids if task not in areas]
    return areas, problems


def holdout_counts(epic: Epic) -> dict[str, int]:
    """How many of the epic's holdouts name each task. Holdouts that cannot be read count as none, and
    problems_while_held already reports them."""
    try:
        named = [task for holdout in holdouts.of_epic(epic.shown) for task in holdout.tasks]
    except holdouts.HoldoutsError:
        return {}
    return {task: named.count(task) for task in set(named)}


def seam_count(seams: str) -> int:
    """A seam is one line or one bullet of a Seams section."""
    return sum(1 for line in seams.splitlines() if SEAM_BULLET.sub("", line).strip())


def propose(task: Task, held: int, is_spec_task: bool) -> Proposal:
    """The track the rule gives a task. The rule is the same for every task, so that a script can check it."""
    reasons = []
    if is_spec_task:
        reasons.append(SPEC_TASK_REASON)
    if held:
        reasons.append(f"named by {held} holdout{'' if held == 1 else 's'}")
    task_seams = seams_of(task)
    if PUBLIC_API.search(task.description.replace(task_seams, "")):
        reasons.append("its text names a public API or type")
    seams = seam_count(task_seams)
    if seams == 0:
        reasons.append("no Seams line")
    elif seams > 1:
        reasons.append(f"its Seams line names {seams} seams")
    if reasons:
        return Proposal(FULL_TRACK, "; ".join(reasons))
    return Proposal(SIMPLE_TRACK, "no holdouts, one seam, no public API or type")


def proposals_of(epic: Epic) -> dict[str, Proposal]:
    held, spec_task = holdout_counts(epic), specs.spec_task_of(epic.shown)
    return {task.id: propose(task, held.get(task.id, 0), task.id == spec_task) for task in epic.tasks}


def specs_by_task(epic: Epic) -> dict[str, list[str]]:
    """The acceptance specs each open task of the epic makes pass; a task that makes none has no entry."""
    open_ids = {task.id for task in epic.tasks}
    return {str(bead["id"]): names for bead in epic.task_beads
            if str(bead["id"]) in open_ids and (names := specs.specs_of(bead))}


def tracks_of(given: list[str], epic: Epic, proposed: dict[str, Proposal]) -> tuple[dict[str, Proposal], list[str]]:
    """Each task's track after the human's --track flips, and the problems with the flips."""
    tracks = dict(proposed)
    problems = []
    for argument in given:
        bead, _, track = argument.partition("=")
        bead, track = bead.strip(), track.strip()
        if bead not in proposed:
            problems.append(f"--track {argument} names {bead or 'no bead'}, which is not a task of {epic.id}. "
                            "Flip the tracks of the epic's tasks only")
        elif track not in TRACKS:
            problems.append(f"--track {argument} gives the track {track or 'nothing'}. "
                            f"Use {SIMPLE_TRACK} or {FULL_TRACK}")
        elif track != proposed[bead].track:
            tracks[bead] = Proposal(track, f"flipped by the human from {proposed[bead].track}: "
                                           f"{proposed[bead].why}")
    return tracks, problems


def cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def table(page: handoff_page.HandoffPage, page_file: Path) -> str:
    """The comment that holds the page's task rows as a plain-text table, and links the page."""
    rows = [f"| {cell(f'{row.task} {row.title}')} | {row.track} | {cell(row.why)} | {cell(row.area)} | "
            f"{row.holdouts} | {cell(', '.join(row.specs))} | {row.state} |" for row in page.rows]
    return "\n".join([f"{TABLE_HEADING} the factory takes {page.epic} on the epic branch {page.branch}.", "",
                      "| Task | Track | Why | Area | Holdouts | Specs | State |", "|---|---|---|---|---|---|---|", *rows, "",
                      f"Page: {page_file.as_uri()}"])


def whole_when_whole(dollars: float) -> int | float:
    """A budget of whole dollars as an int, so that the rule reads 300 and not 300.0."""
    return int(dollars) if dollars.is_integer() else dollars


@dataclass(frozen=True)
class RulesWanted:
    """The factory rules the human asked the handoff for: a preset and a budget in dollars, each None when the human
    gave none."""
    preset: str | None
    budget: float | None

    @property
    def is_empty(self) -> bool:
        return self.preset is None and self.budget is None

    def problems(self) -> list[str]:
        """The reasons the human's budget cannot be written; none when the human gave no budget."""
        if self.budget is None or rules.is_dollars(self.budget):
            return []
        return [f"--budget {self.budget} is not a number of dollars above zero. Give the budget in dollars"]

    def planned(self, epic: Epic) -> rules.Rules:
        """The epic's factory rules once the handoff has written the preset, then the budget, over the ones the epic
        holds."""
        held = rules.of_epic(epic.shown)
        chosen = rules.PRESETS[self.preset] if self.preset is not None else rules.Preset({}, "")
        settings = {**held.settings, **chosen.settings}
        if self.budget is not None:
            settings[BUDGET_RULE] = whole_when_whole(self.budget)
        return rules.Rules(settings, chosen.guidance or held.guidance)

    def write(self, epic: str, home: Path, main_tree: Path) -> None:
        """Writes the preset's rules, then the budget, through the rules writer. No handoff rule sets a lap_limit, so
        the repo's limit stands for the whole ceiling."""
        if self.is_empty:
            return
        repo_limit = settings_reader.read_settings(home, main_tree).lap_limit
        if self.preset is not None:
            rules.write_preset(epic, self.preset, repo_limit, main_tree)
        if self.budget is not None:
            rules.write_settings(epic, {BUDGET_RULE: whole_when_whole(self.budget)},
                                 rules.LapCeiling(repo_limit, repo_limit), main_tree)


def page_of(epic: Epic, branch: str, areas: dict[str, str], tracks: dict[str, Proposal], held: dict[str, int],
            planned: rules.Rules) -> handoff_page.HandoffPage:
    made_to_pass = specs_by_task(epic)
    rows = tuple(handoff_page.Row(task.id, task.title, tracks[task.id].track, tracks[task.id].why, areas[task.id],
                                  held.get(task.id, 0), tuple(made_to_pass.get(task.id, [])), task.status)
                 for task in epic.tasks)
    settings = tuple((name, rules.encode(value)) for name, value in sorted(planned.settings.items()))
    return handoff_page.HandoffPage(epic.id, str(epic.shown.get("title") or ""), branch, rows, settings,
                                    planned.guidance)


def write_page(page: handoff_page.HandoffPage, home: Path, main_tree: Path) -> Path:
    try:
        return handoff_page.write(page, home, main_tree)
    except OSError as error:
        raise HandoffError(f"the handoff page could not be written, and nothing else was: {error}") from error


def has_table(epic: Epic, main_tree: Path) -> bool:
    return any(str(comment.get("text") or "").startswith(TABLE_HEADING)
               for comment in bd_comments(epic.id, main_tree))


def check(bead: str, home: Path, main_tree: Path) -> dict:
    epic = epic_of(bead, main_tree, RERUN)
    branch, branch_problems = planned_branch(epic, main_tree)
    refuse(epic, problems_of(epic, branch_problems, home, main_tree))
    proposed, held, made_to_pass = proposals_of(epic), holdout_counts(epic), specs_by_task(epic)
    return {"epic": epic.id, "title": str(epic.shown.get("title") or ""), "branch": branch,
            "spec_task": specs.spec_task_of(epic.shown),
            "unrun_notes": [note.fields() for note in unrun_notes.notes_of(epic)],
            "bench": [{"id": task.id, "title": task.title} for task in epic.bench_tasks],
            "tasks": [{"id": task.id, "title": task.title, "status": task.status,
                       "seams": seams_of(task), "demo": demo_of(task), "missing": missing_of(task),
                       "track": proposed[task.id].track, "why": proposed[task.id].why,
                       "holdouts": held.get(task.id, 0), "specs": made_to_pass.get(task.id, [])}
                      for task in epic.tasks],
            "budget": budget_proposal.propose(len(epic.tasks), home, main_tree).fields(),
            "presets": {name: preset.fields() for name, preset in rules.PRESETS.items()}}


def take(bead: str, given_areas: list[str], given_tracks: list[str], wanted: RulesWanted, home: Path,
         main_tree: Path) -> dict:
    epic = epic_of(bead, main_tree, RERUN)
    branch, branch_problems = planned_branch(epic, main_tree)
    areas, area_problems = areas_of(given_areas, epic)
    tracks, track_problems = tracks_of(given_tracks, epic, proposals_of(epic))
    refuse(epic, problems_of(epic, branch_problems, home, main_tree) + area_problems + track_problems
           + wanted.problems())
    content = page_of(epic, branch, areas, tracks, holdout_counts(epic), wanted.planned(epic))
    page = write_page(content, home, main_tree)
    env = env_as_git_user(main_tree)
    for task in epic.tasks:
        run(["bd", "update", task.id, *lap_record.assigning(tracks[task.id].track, areas[task.id])], main_tree, env)
    run(["bd", "update", epic.id, "--set-metadata", f"{BRANCH_KEY}={branch}"], main_tree, env)
    if branch_head(branch, main_tree) is None:
        run(["git", "branch", branch, MAIN_REF], main_tree, None)
    if not has_table(epic, main_tree):
        comment_from_file(epic.id, table(content, page), main_tree, env)
    wanted.write(epic.id, home, main_tree)
    run(["bd", "label", "add", epic.id, FACTORY_LABEL], main_tree, env)
    return {"epic": epic.id, "branch": branch, "start": branch_head(branch, main_tree),
            "page": str(page), "store": packed_store(main_tree),
            "unrun_notes": [note.fields() for note in unrun_notes.notes_of(epic)],
            "tasks": [{"id": row.task, "title": row.title, "track": row.track, "why": row.why, "area": row.area,
                       "holdouts": row.holdouts, "specs": list(row.specs), "status": row.state}
                      for row in content.rows]}


def packed_store(main_tree: Path) -> dict:
    """A pack that fails costs only bd's speed, so it is reported and never undoes the handoff."""
    try:
        return {"packed": True, **pack_store.pack_store(main_tree).fields()}
    except CommandError as error:
        return {"packed": False, "why": str(error)}


def main(argv: list[str]) -> int:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("epic")
    shared.add_argument("--jidoka-home", help="the folder that holds jidoka's per-machine state")
    parser = argparse.ArgumentParser(prog="handoff.py", description="Check an epic's form, or hand it to the "
                                                                    "factory.")
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("check", parents=[shared], help="make the checks and print the epic's tasks")
    taking = modes.add_parser("take", parents=[shared], help="make the checks and hand the epic to the factory")
    taking.add_argument("--area", action="append", default=[], metavar="TASK=AREA",
                        help="the area of one task; give one for every task")
    taking.add_argument("--track", action="append", default=[], metavar="TASK=TRACK",
                        help="flip the proposed track of one task to simple or full")
    taking.add_argument("--preset", choices=sorted(rules.PRESETS),
                        help="the factory rules to give the epic; leave it out to give none")
    taking.add_argument("--budget", type=float, metavar="DOLLARS",
                        help="the epic's budget, in dollars at list price; leave it out to keep the machine's "
                             "default")
    args = parser.parse_args(argv)

    try:
        main_tree = settings_reader.main_worktree(Path.cwd(), COMMAND_TIMEOUT_SECONDS)
        home = settings_reader.jidoka_home(args.jidoka_home)
        with keeping_reads():
            if args.mode == "check":
                printed = check(args.epic, home, main_tree)
            else:
                printed = take(args.epic, args.area, args.track, RulesWanted(args.preset, args.budget), home,
                               main_tree)
    except (HandoffError, EpicReadError, CommandError, settings_reader.SettingsError, holdouts.HoldoutsError,
            rules.RulesError, specs.SpecsError, OSError) as error:
        print(f"handoff: {error}", file=sys.stderr)
        return 1
    print(json.dumps(printed))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
