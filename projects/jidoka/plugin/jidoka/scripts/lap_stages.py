"""What the scheduler does with a lap when its worker's stage ends.

Each function takes one way a stage ended, such as a failed build, a Spec check that sent the diff back or a
finished build, and returns the laps that go back to a worker: an empty list when the lap parked, blocked or
merged. Interrupting a lap is here too, beside parking it. The scheduler picks the function from the worker's outcome
and prints the next moves after it. Everything these functions write on a lap they write with BEADS_ACTOR set to
jidoka, and the output of the tests and the gate goes to stderr.

The outcomes of a worker's stage, for a task on the simple track, whose lap starts at the build:
  done       the build finished, with the app and the filter the builder named, which are recorded on the task. The
             scheduler stages everything the build left in the lap's worktree, apart from the scratch folder, and
             commits it as one commit whose message is the task's title, under the repo's git user, or for a bug the
             `commit_subject` the build's notes give, and a bug's build that gives none that is usable is a try; a
             build that left no changes makes no commit, but a bug's lap that already holds a commit of its own, as
             a resumed lap does, gives that commit the subject. It runs that app's targeted tests with that filter, through
             targeted_tests.py, on the lap's head rebased onto the epic branch, and again after a fresh rebase when
             the epic branch moved during the run. A pass runs the acceptance specs the task makes pass, on the app the
             task records for them, green on that head, and records the run for the gate (spec_runs.py); a spec that
             is not green is a try. A pass of both goes to the merge gate, merge_gate.py. When the gate finds the
             epic branch moved since the run, the tests run again, and that is not a try. A `done` also files the
             discovered work placed `epic` and `outside` before it commits, and a `blocks` finding on a `done` is a
             try. It posts the assumptions and public API changes in the `build-notes.json` the build left in the
             scratch folder on the task before it commits, as build_notes.py describes, and an unusable report is a
             try.
  failed     the worker failed. `--why` carries the worker's own reason into the try's comment and the park's.
  cut off    the worker ended for a reason outside its work; the lap goes back to the stage, and that is not a try.
             A stage that runs past its wall clock ends cut off whatever the worker reported. The cutoff that reaches
             caps.CUTOFF_CAP parks the task.
  send back  a check sent the lap's diff back to the build. It is not a try; the send-back that reaches
             caps.SEND_BACK_CAP, from the checks together, parks the task.
  question   the worker needs a decision. The worker left a question report in the lap's scratch folder, and park.py
             posts it on the task and parks the task. The lap keeps its tries, and its slot and area are free for the
             next ready task. A missing or unusable report is a try instead.
  no change  the build found that its task needs no change. The worker left a reason in `no-change.json` in the lap's
             scratch folder, no_change.py reads it, and no_change_needed closes the task with it, records the lap's
             stage as `no change` and clears the lap's worktree and branch away as a merge does. No try is counted,
             and the epic goes on. A missing or
             unusable report, or a lap that holds work, is a try instead. Only the build takes it.
  blocked    the worker cannot finish without work it discovered. It left a discovered-work report in the lap's
             scratch folder, and discovered.py files each finding, linked discovered-from to the task, and ends the
             lap blocked. A missing or unusable report, or one with no `blocks` finding, is a try instead.

A failed worker, a red targeted run, a filter the targeted tests refuse or that runs no tests, and a lap the merge
gate finds with no commit the epic branch lacks are each a try: `lap.tries` goes up by one, a comment says why, and
the lap goes back to the stage. The try that reaches caps.TRY_CAP parks the task. The failure that reaches
TEST_FAILURES_TO_MOVE in a simple lap's own build, counted in `lap.testfailures`, also sets `lap.track` to `full` and
posts a comment that begins `Moved to the full track` and names the evidence. No other cause moves a task, and a full
task never moves back. Every cap that parks a task names itself in the comment. A refusal of the merge gate parks the
task too, naming its check. A parked task has `lap.stage` parked, status open, no assignee, the human label and a
comment saying why; its worktree and branch stay, and its slot and area are free.

A task on the full track has more stages: the research brief (`research`), the build, the targeted tests, the app check
(`app-check`, only when a holdout names the task), the Spec check (`spec-check`), then the merge gate.
  research   `done` posts the brief the worker left in `research-brief.md` in the scratch folder on the task as a
             `research brief:` comment and sends the lap to the build. A missing or empty brief is a try of the
             research.
  build      a `done` runs the targeted tests as above. A pass sends the lap, with a comment, to the app check when a
             holdout names the task, and else to the Spec check, instead of the merge gate.
  app-check  the worker reads the holdouts that name the task, runs the app on the lap's slot and tests it from
             outside, and leaves `app-check.json` in the scratch folder, as app_check.py describes. Every holdout
             green sends the lap to the Spec check. A red one sends the lap back to the build with no try, with the
             holdout's number, its verdict and what a user saw, never a step. A report that is missing or unusable is
             a try of the app check.
  spec-check the worker left its outcome block in `spec-check.json` in the scratch folder, and the report names the
             outcome. `pass` sends the lap to the merge gate with the targeted run it holds; the tests run again only
             when the epic branch moved since, and the lap goes back to the build when they then fail. `send back`
             posts the block's findings on the task, keeps them in `lap.findings` and sends the lap to the build,
             with no try. `cannot judge` parks the task with the block's reason, and no try is counted. A block that
             is missing or unusable is a try of the Spec check. Any `done` there is refused.

Newer work on the epic branch calls the merge worker instead of counting a try: a conflict while rebasing the lap onto
the epic branch, naming the files, whether the rebase is the one before the targeted tests or the one that opens the
lap, or targeted tests that fail on a lap the rebase brought newer work into. The lap
goes to the stage `merge` with a comment, its tries unchanged, and `lap.mergewhy` and `lap.mergebase` (the epic
branch's head then) in the task's metadata. The merge worker rebases the lap onto the epic branch in the lap's
worktree, resolves the conflicts, and fixes what the merge broke. The call records in `lap.mergethen` where the lap
goes once the worker reconciled it: the targeted tests for a lap whose build had finished, the build for a lap that
opened at the merge, whose build never finished. A report on a lap at the merge takes the outcomes of the build, with
these differences. `done` means the worker reconciled the lap: a worktree left in the middle of a rebase, or a lap
head that lacks `lap.mergebase`, is a merge try. Otherwise a lap that goes to the targeted tests has what the worker
left folded into its own commit and runs the targeted tests and the merge gate as for a build, and a conflict or red
tests that newer work causes again call the merge worker, with no try; a lap that goes to the build is sent there with
no try, and the build reads the answer to its question and finishes the task. `failed` is a merge try. A merge try raises
`lap.mergetries` by one and calls the merge worker again; the one that reaches caps.MERGE_TRY_CAP parks the task.
"""
from __future__ import annotations

import contextlib
import sys
from dataclasses import dataclass
from pathlib import Path

import app_check
import build_notes
import caps
import discovered
import holdouts
import lap_record
import merge_gate
import no_change
import park
import run_specs
import settings_reader
import spec_check
import spec_commands
import spec_runs
import specs
import t3_stage
import targeted_tests
from commands import (BUG_TYPE, COMMAND_TIMEOUT_SECONDS, HUMAN_LABEL, SCRATCH_FOLDER, CommandError, capture,
                      env_as_factory, metadata_of, read_bead, run, set_metadata)
from epic_branch import EpicBranchMoved, branch_head, checked_out_branch
from lap_outcomes import BLOCKED, DONE, NO_CHANGE, SchedulerError
from lap_record import APP_CHECK, BRIEF_PREFIX, BUILD, FULL_TRACK, INTERRUPTED, MERGE, SPEC_CHECK, Lap, words
from land import merge_locked
from worktrees import stage_without_scratch

RESEARCH_BRIEF = "research-brief.md"
UNCOMMITTED_WORK = "The uncommitted work of the lap, carried through its rebase"
LEFT_BEHIND_BUG_SUBJECT = "Keep the work a lap left behind until its build says what the change does"
INTERRUPTED_PREFIX = "Interrupted: "
NO_CHANGE_CLOSE_PREFIX = "No change needed: "
MERGE_THEN_KEY = "lap.mergethen"
THEN_TESTS = "tests"
THEN_BUILD = BUILD
TEST_FAILURES_TO_MOVE = 2


@dataclass(frozen=True)
class GateContext:
    """What the stages that end at the merge gate need to know about the epic the lap belongs to, built once for a
    call: the epic, its branch, the repo settings, the jidoka home and the main checkout."""
    epic: str
    epic_branch: str
    settings: settings_reader.Settings
    home: Path
    main_tree: Path


def park_lap(lap: Lap, epic: str, tries: int, why: str, main_tree: Path) -> None:
    """Ends the lap parked. The task waits on the human, open and unassigned, with its worktree and branch kept.

    The parked lap counts toward the epic's brake.
    """
    park.park(lap.task, tries, f"{park.PARKED_PREFIX}{why}. The worktree {lap.worktree} and the branch {lap.branch} "
                               f"keep the work. Take the {HUMAN_LABEL} label off to give the task a new lap.", [],
              main_tree)
    caps.note_parked_lap(epic, lap.stage, main_tree)


def interrupt_lap(lap: Lap, because: str, afterwards: str, main_tree: Path) -> None:
    """Ends the lap interrupted. The task is open and unassigned, with its worktree and branch kept.

    The lap's tries, cutoffs and send-backs stay as they were, and the epic's brake is not touched. The comment
    says why the lap ended and when its task gets a new lap.
    """
    env = env_as_factory()
    run(["bd", "comment", lap.task, f"{INTERRUPTED_PREFIX}{because}. The worktree {lap.worktree} and the branch "
                                    f"{lap.branch} keep the work. The task gets a new lap when {afterwards}."],
        main_tree, env)
    run(["bd", "update", lap.task, *lap_record.resting(INTERRUPTED)], main_tree, env)


def interrupt_for_stop(lap: Lap, home: Path, main_tree: Path) -> None:
    """Ends the lap interrupted because the factory stopped under it. It interrupts and archives the lap's stage
    thread, if it has one, and only then removes the guard record of its worktree, so that no worker runs there
    unguarded. A thread that cannot be interrupted leaves the record, which t3_stage.stop_thread says on stderr."""
    interrupt_lap(lap, f"the factory stopped during the {lap.stage}", "the factory starts again", main_tree)
    t3_stage.release(lap.worktree, home)


def ask(lap: Lap, epic: str, home: Path, main_tree: Path) -> list[Lap]:
    """Parks the task on the question the worker left, with its page written in the jidoka home; a report that cannot
    be posted counts a try."""
    try:
        park.park_on_question(park.AskingLap(lap.task, lap.tries, lap.scratch, lap.worktree, lap.branch), home,
                              main_tree)
    except park.QuestionError as error:
        return count_try(lap, epic, f"the question could not be posted: {error}", main_tree)
    return []


def block(lap: Lap, epic: str, main_tree: Path) -> list[Lap]:
    """Files the discovered work the lap cannot finish without and ends the lap blocked on it.

    A report that is missing, unusable or names no blocking finding counts a try of the stage instead.
    """
    try:
        findings = discovered.read_findings(lap.scratch)
        blockers = discovered.blockers_in(findings)
        if not blockers:
            raise discovered.DiscoveryError(f"the {BLOCKED} outcome needs a finding in "
                                            f"{discovered.DISCOVERED_REPORT} whose placement is {discovered.BLOCKS}")
        filed = discovered.file_blockers(findings, lap.task, lap.area, epic, main_tree)
    except discovered.DiscoveryError as error:
        return count_try(lap, epic, f"the discovered work could not be filed: {error}", main_tree)
    discovered.block(lap.task, lap.tries, [item for item in filed if item.finding.placement == discovered.BLOCKS],
                     lap.worktree, lap.branch, main_tree)
    discovered.clear_report(lap.scratch)
    return []


def no_change_needed(lap: Lap, context: GateContext) -> list[Lap]:
    """Closes the task of a build whose worker found nothing to change, with the reason the worker left, and clears the
    lap away as a merge does. The lap ends at the stage `no change`. No try is counted.

    A report that is missing or unusable counts a try of the build, and so does a lap that holds work, uncommitted or
    a commit the epic branch lacks, because closing the task would throw that work away.
    """
    try:
        reason = no_change.read_reason(lap.scratch)
    except no_change.NoChangeError as error:
        return count_try(lap, context.epic, f"the no change report cannot be used: {error}", context.main_tree)
    if lap_holds_work(lap, context.epic_branch):
        return count_try(lap, context.epic, "the build reported that its task needs no change, but its lap holds "
                                            "work. Revert it, or end done", context.main_tree)
    failed = merge_gate.close_task(merge_gate.LapToMerge(lap.task, lap.branch, lap.worktree, context.epic_branch),
                                   f"{NO_CHANGE_CLOSE_PREFIX}{reason}", lap_record.entering(lap, NO_CHANGE)[1],
                                   context.main_tree)
    for step in failed:
        print(f"scheduler: closing {lap.task}: {step}", file=sys.stderr)
    return []


def file_discovered_work(lap: Lap, epic: str, main_tree: Path) -> str | None:
    """Files the discovered work a finished stage reported; returns why it could not, or None.

    A finished stage has nothing it cannot finish without, so a finding that blocks the task is refused.
    """
    try:
        findings = discovered.read_findings(lap.scratch)
        if discovered.blockers_in(findings):
            raise discovered.DiscoveryError(f"a {DONE} stage has no finding whose placement is {discovered.BLOCKS}. "
                                            f"End {BLOCKED} instead")
        discovered.file_findings(findings, lap.task, lap.area, epic, main_tree)
    except discovered.DiscoveryError as error:
        return f"the discovered work could not be filed: {error}"
    discovered.clear_report(lap.scratch)
    return None


def count_try(lap: Lap, epic: str, why: str, main_tree: Path) -> list[Lap]:
    """Counts a failed try of the stage the lap is at. At the merge it is a try of the merge worker, else a try of the lap.

    Each stage's own cap is the one that reaches the park, as _count_lap_try and count_merge_try say.
    """
    if lap.stage == MERGE:
        return count_merge_try(lap, epic, why, main_tree)
    return _count_lap_try(lap, epic, why, main_tree)


def _count_lap_try(lap: Lap, epic: str, why: str, main_tree: Path) -> list[Lap]:
    """Counts a failed try of the lap. The try that reaches caps.TRY_CAP parks the task; an earlier one sends the lap
    back to the stage."""
    tries = lap.tries + 1
    name = words(lap.stage)
    cap = lap_record.try_cap(lap.stage)
    retried, arguments = lap_record.retrying(lap, tries)
    parked = caps.count_against_cap(
        lap.task, tries, cap,
        lambda: park_lap(lap, epic, tries, f"the try cap of {cap} is reached: {name} try {tries} of {cap} "
                                           f"failed: {why}", main_tree),
        f"{name[:1].upper()}{name[1:]} try {tries} of {cap} failed: {why}. The lap goes back to the {name}.",
        arguments, main_tree)
    return [] if parked else [retried]


def cut_off(lap: Lap, epic: str, why: str, main_tree: Path) -> list[Lap]:
    """Counts a cutoff of the stage. The cutoff that reaches caps.CUTOFF_CAP parks the task; an earlier one reruns the
    stage, and no try is counted."""
    cutoffs = lap.cutoffs + 1
    counted, arguments = lap_record.counting_cutoffs(lap, cutoffs)
    parked = caps.count_against_cap(
        lap.task, cutoffs, caps.CUTOFF_CAP,
        lambda: park_lap(lap, epic, lap.tries, f"the cutoff cap of {caps.CUTOFF_CAP} is reached: the {lap.stage} was "
                                               f"cut off {cutoffs} of {caps.CUTOFF_CAP} times, the last time "
                                               f"because {why}", main_tree),
        f"The {lap.stage} was cut off, cutoff {cutoffs} of {caps.CUTOFF_CAP}, because {why}. The lap goes back to "
        f"the {lap.stage} and no try is counted.", arguments, main_tree)
    return [] if parked else [counted]


def send_back(lap: Lap, epic: str, findings: list[spec_check.Finding], failed_holdouts: list[app_check.Verdict],
              main_tree: Path) -> list[Lap]:
    """Counts a send-back from the checks. The cap's last one parks the task; an earlier one reruns the build.

    A Spec check's findings, and the holdouts the app check saw fail, go on the task as a comment and in its
    metadata, where the next build reads them. A failed holdout is kept as its number, its verdict and what a user
    saw, never its steps.
    """
    send_backs = lap.send_backs + 1
    stage = BUILD if lap.stage in (SPEC_CHECK, APP_CHECK) else lap.stage
    spec_json = spec_check.as_json(findings) if findings else ""
    app_json = app_check.as_json(failed_holdouts) if failed_holdouts else ""
    sent_back, arguments = lap_record.sending_back(lap, stage, send_backs, spec_json, app_json)
    in_words = findings_in_words(findings, failed_holdouts)
    parked = caps.count_against_cap(
        lap.task, send_backs, caps.SEND_BACK_CAP,
        lambda: park_lap(lap, epic, lap.tries, f"the send-back cap of {caps.SEND_BACK_CAP} is reached: the checks "
                                               f"sent the diff back {send_backs} of {caps.SEND_BACK_CAP} times"
                                               + in_words, main_tree),
        f"The checks sent the diff back, send-back {send_backs} of {caps.SEND_BACK_CAP}. The lap goes back to the "
        f"{stage} and no try is counted.{in_words}", arguments, main_tree)
    return [] if parked else [sent_back]


def findings_in_words(findings: list[spec_check.Finding], failed_holdouts: list[app_check.Verdict]) -> str:
    spec = f"\nThe {words(SPEC_CHECK)}'s findings:\n{spec_check.describe(findings)}" if findings else ""
    app = f"\nThe {words(APP_CHECK)}'s findings:\n{app_check.describe(failed_holdouts)}" if failed_holdouts else ""
    return f"{spec}{app}"


def spec_check_sent_back(lap: Lap, epic: str, main_tree: Path) -> list[Lap]:
    """Takes the Spec check's send back. Its findings go to a new build. A block that is missing or unusable counts a
    try of the Spec check."""
    try:
        findings = spec_check.read_findings(lap.scratch)
    except spec_check.SpecCheckError as error:
        return count_try(lap, epic, f"the outcome block cannot be used: {error}", main_tree)
    spec_check.clear_report(lap.scratch)
    return send_back(lap, epic, findings, [], main_tree)


def spec_check_cannot_judge(lap: Lap, epic: str, main_tree: Path) -> list[Lap]:
    """Takes the Spec check's cannot judge. The task parks with its reason, and no try is counted."""
    try:
        reason = spec_check.read_reason(lap.scratch)
    except spec_check.SpecCheckError as error:
        reason = f"it gave no usable reason ({error})"
    spec_check.clear_report(lap.scratch)
    park_lap(lap, epic, lap.tries, f"the {words(SPEC_CHECK)} cannot judge the diff: {reason}", main_tree)
    return []


def enter_stage(lap: Lap, stage: str, main_tree: Path) -> Lap:
    """Moves the lap to the stage and returns it; the stage's own cutoffs start at none for the lap's records."""
    entered, arguments = lap_record.entering(lap, stage)
    run(["bd", "update", lap.task, *arguments], main_tree, env_as_factory())
    return entered


def research_done(lap: Lap, epic: str, main_tree: Path) -> list[Lap]:
    """Posts the research brief the worker left in the scratch folder on the task and sends the lap to the build. A
    missing or empty brief counts a try of the research."""
    path = lap.scratch / RESEARCH_BRIEF
    try:
        brief = path.read_text(encoding="utf-8").strip()
    except OSError:
        brief = ""
    if not brief:
        return count_try(lap, epic, f"the research brief {path} is missing or empty", main_tree)
    run(["bd", "comment", lap.task, f"{BRIEF_PREFIX}{brief}"], main_tree, env_as_factory())
    path.unlink(missing_ok=True)
    return [enter_stage(lap, BUILD, main_tree)]


def start_spec_check(lap: Lap, main_tree: Path) -> list[Lap]:
    """Sends a full-track lap whose targeted tests passed to the Spec check, before the merge gate."""
    run(["bd", "comment", lap.task, f"The targeted tests passed. The lap goes to the {words(SPEC_CHECK)}, before "
                                    "the merge gate."], main_tree, env_as_factory())
    return [enter_stage(lap, SPEC_CHECK, main_tree)]


def start_checks(lap: Lap, epic: str, main_tree: Path) -> list[Lap]:
    """Sends a full-track lap whose targeted tests passed to its first check: the app check when a holdout names its
    task, else the Spec check."""
    if not holdouts.numbered_naming(lap.task, holdouts.read(epic, main_tree)):
        return start_spec_check(lap, main_tree)
    run(["bd", "comment", lap.task, f"The targeted tests passed. The lap goes to the {words(APP_CHECK)}, then to "
                                    f"the {words(SPEC_CHECK)}, before the merge gate."], main_tree, env_as_factory())
    return [enter_stage(lap, APP_CHECK, main_tree)]


def app_check_done(lap: Lap, epic: str, main_tree: Path) -> list[Lap]:
    """Takes the app check's report: every holdout that names the task green sends the lap on to the Spec check, and
    a red one sends the diff back to the build with the holdout's number, its verdict and what a user saw. A report
    that is missing or unusable counts a try of the app check."""
    every_holdout = holdouts.read(epic, main_tree)
    try:
        verdicts = app_check.read_verdicts(lap.scratch, lap.task, every_holdout)
    except app_check.AppCheckError as error:
        return count_try(lap, epic, f"the report cannot be used: {error}", main_tree)
    app_check.clear_report(lap.scratch)
    failed = [verdict for verdict in verdicts if not verdict.passed]
    if failed:
        return send_back(lap, epic, [], failed, main_tree)
    return start_spec_check(lap, main_tree)


def spec_check_passed(lap: Lap, context: GateContext) -> list[Lap]:
    """Takes the Spec check's pass. The lap goes to the merge gate with the targeted run it already has.

    The tests run again only when the epic branch moved since that run. The lap returns to the build when they then
    fail, so the build's try count and its stage are what a red run counts against.
    """
    passed, arguments = lap_record.passing_spec_check(lap)
    building = lap_record.at_build(passed)
    if not (lap.app and lap.test_filter):
        return count_try(building, context.epic, "the lap records no app and filter for its targeted tests",
                         context.main_tree)
    run(["bd", "comment", lap.task, f"The {words(SPEC_CHECK)} passed: the diff does what the task says, and nothing "
                                    "more."], context.main_tree, env_as_factory())
    run(["bd", "update", lap.task, *arguments], context.main_tree, env_as_factory())
    spec_check.clear_report(lap.scratch)
    return through_the_gate(building, context)


def lap_own_commits(lap: Lap, epic_branch: str) -> list[str]:
    """The commits the lap's head holds that the epic branch lacks."""
    return merge_gate.own_commits(f"refs/heads/{epic_branch}", "HEAD", lap.worktree)


def holds_uncommitted_work(lap: Lap) -> bool:
    """True when the lap's worktree differs from its head outside the scratch folder. It only looks; stage_work is the
    call that stages."""
    return bool(run(["git", "status", "--porcelain", "--untracked-files=all", "--", ".", f":(exclude){SCRATCH_FOLDER}"],
                    lap.worktree, None).strip())


def lap_holds_work(lap: Lap, epic_branch: str) -> bool:
    """True when the lap holds work, a commit the epic branch lacks or a change its worktree has not committed."""
    return bool(lap_own_commits(lap, epic_branch)) or holds_uncommitted_work(lap)


def stage_work(lap: Lap) -> bool:
    """Stages everything a worker left in the lap's worktree outside the scratch folder; True when any change is
    staged."""
    return bool(stage_without_scratch(lap.worktree))


def commit_build(lap: Lap, message: str) -> bool:
    """Commits what the build left in the lap's worktree, outside the scratch folder, under the message; False when
    it left nothing to commit."""
    if not stage_work(lap):
        return False
    run(["git", "commit", "--quiet", "--message", message], lap.worktree, env_as_factory())
    return True


def is_bug(lap: Lap, main_tree: Path) -> bool:
    return read_bead(lap.task, main_tree).get("issue_type") == BUG_TYPE


def bug_subject(lap: Lap, notes: build_notes.BuildNotes, main_tree: Path) -> str | None:
    """The subject a bug's build gives its commit, which replaces the bug's title because that states the problem; None
    for a task that is no bug. Raises NotesError when a bug's notes give none that is usable."""
    return notes.subject_of_bug(lap.title) if is_bug(lap, main_tree) else None


def commit_message_of_work_left_behind(lap: Lap, main_tree: Path) -> str:
    """The message of the commit that holds work no build has finished: the task's title, or for a bug a sentence that
    is not its title, which the build's commit subject replaces when the build ends done."""
    return LEFT_BEHIND_BUG_SUBJECT if is_bug(lap, main_tree) else lap.title


def commit_build_work(lap: Lap, epic_branch: str, subject: str | None) -> None:
    """Commits what the build left under the task's title, or under the bug's `subject` when there is one.

    A bug whose build left nothing to commit but whose lap holds a commit of its own, as a resumed lap does, gives
    that commit the subject, because the commit the lap merges is the one that lands under its subject.
    """
    if subject is None:
        commit_build(lap, lap.title)
    elif (not commit_build(lap, subject) and lap_own_commits(lap, epic_branch)
          and run(["git", "log", "-1", "--format=%s"], lap.worktree, None).strip() != subject):
        run(["git", "commit", "--quiet", "--amend", "--message", subject], lap.worktree, env_as_factory())


def commit_left_behind_work(lap: Lap, epic_branch: str) -> None:
    """Folds the uncommitted work of the lap's worktree into the lap's own commit, whether the merge worker or an
    earlier worker left it, so the epic branch keeps one commit per task and a rebase starts from a clean worktree.

    A lap with no commit of its own gets a commit under the message commit_message_of_work_left_behind gives.
    """
    if not lap_own_commits(lap, epic_branch):
        main_tree = settings_reader.main_worktree(lap.worktree, COMMAND_TIMEOUT_SECONDS)
        commit_build(lap, commit_message_of_work_left_behind(lap, main_tree))
    elif stage_work(lap):
        run(["git", "commit", "--quiet", "--amend", "--no-edit"], lap.worktree, env_as_factory())


def rebase_unfinished(lap: Lap) -> bool:
    """True when the lap's worktree is off the lap branch, as it is in the middle of a rebase."""
    return checked_out_branch(lap.worktree) != lap.branch


def abandon_rebase(lap: Lap) -> None:
    """Puts a worktree whose rebase a worker left unfinished back on the lap branch as it was."""
    if rebase_unfinished(lap):
        capture(["git", "rebase", "--abort"], lap.worktree, env_as_factory())


def rebase_onto_epic_head(lap: Lap, epic_head: str, home: Path) -> list[str]:
    """Rebases the lap branch onto the epic head under the merge lock, so a lap that starts from the work left behind
    starts on the epic branch as it is now. Returns the conflicting files, empty when the lap already held the epic
    head or the rebase went through.

    The work the worktree holds uncommitted rides through the rebase in a commit of its own, which is undone after it,
    so the files are as the worker left them and the stash, which every worktree shares, is never touched. A conflict
    aborts the rebase and leaves the worktree as it was.
    """
    if merge_gate.contains(epic_head, "HEAD", lap.worktree):
        return []
    with merge_locked(home):
        return rebase_keeping_uncommitted_work(lap, epic_head)


def rebase_keeping_uncommitted_work(lap: Lap, epic_head: str) -> list[str]:
    env = env_as_factory()
    carried = stage_work(lap)
    if carried:
        run(["git", "commit", "--quiet", "--no-verify", "--message", UNCOMMITTED_WORK], lap.worktree, env)
    done = capture(["git", "rebase", "--quiet", "--empty=keep", "--reapply-cherry-picks", epic_head], lap.worktree,
                   env)
    conflicted = [] if done.returncode == 0 else run(["git", "diff", "--name-only", "--diff-filter=U"], lap.worktree,
                                                     env).split()
    if done.returncode != 0:
        capture(["git", "rebase", "--abort"], lap.worktree, env)
    if carried:
        run(["git", "reset", "--quiet", "HEAD~1"], lap.worktree, env)
    if done.returncode != 0 and not conflicted:
        raise SchedulerError(f"git rebase of {lap.branch} onto {epic_head} failed, so its worktree is as it was: "
                             f"{done.stderr.strip() or done.stdout.strip()}")
    return conflicted


def count_merge_try(lap: Lap, epic: str, why: str, main_tree: Path) -> list[Lap]:
    """Counts a failed try of the merge worker. The try that reaches caps.MERGE_TRY_CAP parks the task; an earlier one
    calls the worker again."""
    abandon_rebase(lap)
    tries = lap.merge_tries + 1
    cap = lap_record.try_cap(MERGE)
    counted, arguments = lap_record.counting_merge_tries(lap, tries)
    parked = caps.count_against_cap(
        lap.task, tries, cap,
        lambda: park_lap(lap, epic, lap.tries, f"the merge try cap of {cap} is reached: merge try {tries} of "
                                               f"{cap} failed: {why}", main_tree),
        f"Merge try {tries} of {cap} failed: {why}. The lap goes back to the {MERGE} worker.", arguments, main_tree)
    return [] if parked else [counted]


def call_merge_worker(lap: Lap, epic_branch: str, why: str, then: str, main_tree: Path) -> list[Lap]:
    """Sends the lap to the merge worker, which reconciles it with newer work on the epic branch. No try is counted.

    The lap records the epic branch's head as of the call, which a reconciled lap must hold, and `then`, where the lap
    goes once the merge worker reconciled it: THEN_TESTS for a lap whose build finished, THEN_BUILD for a lap that
    opened at the merge and whose build has yet to finish.
    """
    base = branch_head(epic_branch, main_tree) or ""
    env = env_as_factory()
    called, arguments = lap_record.calling_merge_worker(lap, why, base)
    run(["bd", "comment", lap.task, f"Merge worker called: {why}. The lap goes to the {MERGE} stage and no try is "
                                    "counted."], main_tree, env)
    run(["bd", "update", lap.task, *arguments, *set_metadata((MERGE_THEN_KEY, then))], main_tree, env)
    return [called]


def merge_goes_on_to(lap: Lap, main_tree: Path) -> str:
    """Where the lap goes after its merge worker, as the call recorded it; the targeted tests for a lap that records
    none."""
    return str(metadata_of(read_bead(lap.task, main_tree)).get(MERGE_THEN_KEY) or THEN_TESTS)


def brings_newer_work(lap: Lap, epic_branch: str, main_tree: Path) -> bool:
    """True when the epic branch holds a commit the lap's head lacks, so the targeted tests rebase it in."""
    epic_head = branch_head(epic_branch, main_tree)
    lap_head = branch_head(lap.branch, main_tree)
    return epic_head is not None and lap_head is not None and not merge_gate.contains(epic_head, lap_head, main_tree)


def reconciled(lap: Lap, context: GateContext) -> list[Lap]:
    """Takes the merge worker's done, and sends the lap where its call recorded. A lap whose build finished has the
    merge worker's work join its commit and goes through the targeted tests and the gate again. A lap that opened at the
    merge never finished its build, so it goes back to the build, which reads the answer to its question and finishes
    the task."""
    if rebase_unfinished(lap):
        return count_merge_try(lap, context.epic, "the merge worker left the rebase unfinished", context.main_tree)
    lap_head = branch_head(lap.branch, context.main_tree)
    if lap.merge_base and (lap_head is None
                           or not merge_gate.contains(lap.merge_base, lap_head, context.main_tree)):
        return count_merge_try(lap, context.epic, f"the lap does not hold {context.epic_branch} at "
                                                  f"{lap.merge_base}, so the merge worker reconciled nothing",
                               context.main_tree)
    if merge_goes_on_to(lap, context.main_tree) == THEN_BUILD:
        run(["bd", "comment", lap.task, f"The merge worker reconciled the lap with {context.epic_branch}. The lap goes "
                                        f"back to the {BUILD}, which has yet to finish the task."], context.main_tree,
            env_as_factory())
        return [enter_stage(lap, BUILD, context.main_tree)]
    commit_left_behind_work(lap, context.epic_branch)
    return through_the_tests(lap, context)


def count_red_tests(lap: Lap, epic: str, why: str, main_tree: Path) -> list[Lap]:
    """Counts a red targeted run of the lap's own build as a try. The failure that reaches TEST_FAILURES_TO_MOVE in a
    simple lap moves the task to the full track, with a comment that names the evidence; a task on the full track
    never moves back, and nothing else moves a task."""
    if lap.stage != BUILD or lap.track == FULL_TRACK:
        return count_try(lap, epic, why, main_tree)
    failures = lap.test_failures + 1
    env = env_as_factory()
    lap, arguments = lap_record.counting_test_failures(lap, failures)
    run(["bd", "update", lap.task, *arguments], main_tree, env)
    if failures >= TEST_FAILURES_TO_MOVE:
        run(["bd", "comment", lap.task, f"Moved to the full track: the targeted tests failed twice in this simple "
                                        f"lap, the last time because {why}."], main_tree, env)
        lap, arguments = lap_record.moving_to_full_track(lap)
        run(["bd", "update", lap.task, *arguments], main_tree, env)
    return count_try(lap, epic, why, main_tree)


def name_tests(lap: Lap, app: str, test_filter: str, main_tree: Path) -> Lap:
    """Records the app and the filter the worker named for the lap's targeted tests on the task, and returns the lap
    that holds them. The merge gate and a Spec check pass read them from the lap."""
    named, arguments = lap_record.naming_tests(lap, app, test_filter)
    run(["bd", "update", lap.task, *arguments], main_tree, env_as_factory())
    return named


def green_run_sends_away(lap: Lap, context: GateContext) -> list[Lap] | None:
    """Runs the specs the lap's task makes pass on the lap's head, which the targeted tests just rebased onto the epic
    branch, and records the run for the merge gate. Returns the laps that go back to a worker when a spec is not green,
    a try of the build, and None when the lap goes on, a task that makes no spec pass included."""
    try:
        if not specs.specs_of(read_bead(lap.task, context.main_tree)):
            return None
        runs = run_specs.recorded_runs(context.settings, run_specs.GREEN, lap.task, [], lap.worktree,
                                       context.main_tree)
    except (specs.SpecsError, spec_commands.SpecCommandError, settings_reader.SettingsError,
            CommandError) as error:
        raise SchedulerError(f"the specs of {lap.task} did not run: {error}") from error
    failing = [each.name for each in runs if not each.passed]
    if failing:
        return count_try(lap, context.epic, f"the specs the task makes pass are not green on the lap's head: "
                                            f"{spec_runs.listed(failing)}", context.main_tree)
    return None


def targeted_run_sends_away(lap: Lap, context: GateContext) -> list[Lap] | None:
    """Runs the lap's targeted tests, rebased onto the epic branch; returns the laps that go back to a worker when the
    run sends the lap away from the gate, and None when the lap goes on.

    A conflict rebasing onto newer work on the epic branch, or tests that fail once that work is in, call the merge
    worker and count no try. A full-track lap whose tests pass goes to the checks first, unless it has passed them.
    """
    newer_work = brings_newer_work(lap, context.epic_branch, context.main_tree)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            tested = targeted_tests.targeted_tests(lap.task, lap.worktree, context.epic_branch,
                                                   targeted_tests.Integration.REBASE, lap.app, lap.test_filter,
                                                   context.home, env_as_factory())
    except targeted_tests.MergeConflict as conflict:
        return call_merge_worker(lap, context.epic_branch, f"rebasing the lap onto {context.epic_branch} conflicts "
                                                           f"in {', '.join(conflict.files)}", THEN_TESTS,
                                 context.main_tree)
    except targeted_tests.FilterRefused as refused:
        return count_try(lap, context.epic, f"the filter needs fixing: {refused}", context.main_tree)
    except targeted_tests.TestRunError as error:
        raise SchedulerError(f"the targeted tests of {lap.task} did not run: {error}") from error
    if not tested.passed:
        why = f"the targeted tests failed with exit code {tested.exit_code}"
        if newer_work:
            return call_merge_worker(lap, context.epic_branch,
                                     f"{why} once newer work on {context.epic_branch} was merged in", THEN_TESTS,
                                     context.main_tree)
        return count_red_tests(lap, context.epic, why, context.main_tree)
    unsettled = green_run_sends_away(lap, context)
    if unsettled is not None:
        return unsettled
    if lap.track == FULL_TRACK and not lap.spec_passed:
        return start_checks(lap, context.epic, context.main_tree)
    return None


def merge_attempt(lap: Lap, context: GateContext) -> list[Lap] | None:
    """Merges the lap into the epic branch through the merge gate; returns the laps that go back to a worker, an empty
    list when the lap merged or parked, and None when the epic branch moved since the tests ran."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            merged = merge_gate.merge(merge_gate.LapToMerge(lap.task, lap.branch, lap.worktree, context.epic_branch),
                                      context.settings, context.home, context.main_tree)
    except EpicBranchMoved as moved:
        print(f"scheduler: {moved}, so the targeted tests run again", file=sys.stderr)
        return None
    except merge_gate.EmptyLap as empty:
        return count_try(lap, context.epic, str(empty), context.main_tree)
    except merge_gate.GateRefused as refused:
        park_lap(lap, context.epic, lap.tries, f"the merge gate refused the lap: {refused}", context.main_tree)
        return []
    if merged.failed_steps:
        raise SchedulerError(f"{context.epic_branch} has the lap's commit {merged.sha}, but these steps failed:\n"
                             + "\n".join(f"  {step}" for step in merged.failed_steps))
    caps.note_merge(context.epic, context.main_tree)
    return []


def through_the_gate(lap: Lap, context: GateContext) -> list[Lap]:
    """Merges a lap that holds a passing targeted run, and retries until the epic branch holds still.

    When the epic branch moved since that run, the tests run again before the next attempt. Returns the laps that go
    back to a worker.
    """
    while True:
        settled = merge_attempt(lap, context)
        if settled is not None:
            return settled
        settled = targeted_run_sends_away(lap, context)
        if settled is not None:
            return settled


def through_the_tests(lap: Lap, context: GateContext) -> list[Lap]:
    """Runs the lap's targeted tests and, when they pass, takes the lap on to the merge gate or to the checks; returns
    the laps that go back to a worker."""
    settled = targeted_run_sends_away(lap, context)
    return through_the_gate(lap, context) if settled is None else settled


def build_done(lap: Lap, context: GateContext) -> list[Lap]:
    """Takes a finished build: files its discovered work, commits what it left, and sends the lap through the
    targeted tests. A full-track lap starts with no Spec check result, because the build changed the diff."""
    unfiled = file_discovered_work(lap, context.epic, context.main_tree)
    if unfiled is not None:
        return count_try(lap, context.epic, unfiled, context.main_tree)
    try:
        notes = build_notes.read_notes(lap.scratch)
        subject = bug_subject(lap, notes, context.main_tree)
    except build_notes.NotesError as error:
        return count_try(lap, context.epic, f"the build notes are unusable: {error}", context.main_tree)
    build_notes.post_notes(lap.task, notes, lap.scratch, context.main_tree)
    commit_build_work(lap, context.epic_branch, subject)
    if lap.track == FULL_TRACK:
        lap, arguments = lap_record.recording_findings(lap, "", "")
        run(["bd", "update", lap.task, *arguments], context.main_tree, env_as_factory())
    return through_the_tests(lap, context)
