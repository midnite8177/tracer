"""The review, the stage of a pass after the tidy, and the fix that follows it.

The scheduler calls `to_run` once every task of an epic is closed and the tidy is done. The review covers the diff
from its fixed point to the epic branch's head: the merge base with main on the epic's first review, and after that
the head the last review covered, kept in the epic's `review.head` metadata, so a pass after a red validation or a
send back reviews only the work that came since. When main was merged into the epic branch since that head, the
review's `base` is that head merged with main's side of the merge, so the diff holds none of main's hunks. Its files
are the files the epic added or changed outside every acceptance folder that also changed since the fixed point;
with none, the pass owes no review. The review cuts a detached worktree at .worktrees/review-<epic> from the epic
branch's head and hands the scheduler one `review` action for each lane that runs, so the manager starts their
workers side by side. Each lane's worker writes its findings to `review-<lane>.json` in the worktree's scratch
folder: a JSON list of {"file", "line", "title", "note", "size", "confidence"}, where size is small, medium or large
and confidence is high, medium or low. A finding about a comment the diff deleted also holds `deleted`, the comment's
exact text, which the fix worker gets. A finding of the Comments, Standards or Spec lane may also hold `demo` and
`seams`, the lane's own Demo and Seams lines for the task a large finding becomes; a finding without them is still
filed, labeled `needs-triage`, and the report is never refused for it. A lane that finds nothing writes an empty list.

The Comments, Standards and Spec lanes run on every review and read the files that changed since the fixed point.
The Design lane runs only on the epic's first review. A settled review that held it sets the epic's
`review.designed`, and later reviews leave it out, because it finds a refactor in almost any code it reads and on
every pass would keep the epic from settling. Its `files` are every module the epic touched, which it reads whole,
and its action carries `hints`: the functions lizard_hints.py found added or grown past the repo's limits since the
fixed point. `settle` adds a finding of low confidence to the Design lane's for each hint, so the gate lists it and
nothing fixes it, files it or holds the pass.

A restart after a failed `settle` finds the worktree at the same head and its reports in place. The actions print only
the lanes whose report is missing or unusable, because only those need a worker. When every lane's report is in place,
the one action is `report-review`, which starts no worker and is the report of the review, so the manager starts what is
printed and counts nothing.

`settle` takes the reports of the lanes that ran at once, and refuses, writing nothing, when one is missing or
unusable. It files the large findings, comments on the epic, and then writes the epic's metadata in one `bd update`
that reads it from a file, because the findings of a large review can pass the length of a command line, and posts the
comment from a file for the same reason. It removes the review worktree last, so a call that failed on the way leaves
the worktree and the reports for the next call. What `settle` did before the metadata is saved is kept in the epic's
`review.filing`, for the head it covers: the task each large finding became, and whether the comment was posted. A call
that runs again on that head files and posts only what the record lacks, and the save takes the record off. A finding of low confidence is never fixed: it joins the epic's `review.low`, which the gate comment lists. A finding
that holds `deleted` is the exception: it goes to the fix worker whatever its size and confidence.
A small or medium finding of high or medium confidence goes to the one fix worker, as the `fix` action, kept in
`review.fixes` until the fix settles. A large finding becomes an open task outside the epic, linked discovered-from
to it, for a bench or a later epic, filed when the review settles with the lane's Demo and Seams in its description and
the file and line in a `found at:` comment; the epic keeps only the tasks it was planned with. The task takes the
finding's title as it is, so `settle` refuses a report whose large finding has a title over the title limit or one
that names the finding's file. A large finding of the
Design lane goes to design_findings, so it is a design finding that keeps no demo or seams, and a later epic that meets
the same problem adds a sighting to it. The settled review records the head it covered as `review.head` and
counts its pass through pass_ledger.py.

The fix worker, on the standard tier, fixes those findings in a detached worktree at .worktrees/fix-<epic> and
commits nothing. `settle_fix` refuses, writing nothing, when the worktree changed a path inside an acceptance folder,
or is gone or at another head than the worker started from. A path outside the epic's files that the epic's head
already holds does not refuse the fix: `settle_fix` puts that path back, and once the commit is made files each such
path outside the epic as discovered work, linked discovered-from to the epic, naming the findings the change served:
those that name the path, or all of the fix's when none does. A new file outside the epic's files is part of the fix,
since the fix may move code into one. The task's title names those findings when it fits whole within the title limit
and names no file, and names the epic otherwise. `settle_fix` commits the rest as one commit,
"Review fixes", fast-forwards the epic branch to it under the merge lock, and moves `review.head` to it, so no later
review covers the fixes again and the pass owes no other review. Validation then runs everything.

Everything here writes to bd with BEADS_ACTOR set to jidoka.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

import design_findings
import lizard_hints
import pass_ledger
import pass_support
from commands import (FACTORY_ACTOR, SCRATCH_FOLDER, MetadataChange, capture, comment_from_file, env_as_factory,
                      metadata_of, read_bead, run, set_metadata, unset_metadata, update_metadata)
from epic_branch import required_head
from epic_task import FoundWork, file_found_outside, paths_in
from pass_support import (MAIN_BRANCH, Committed, Narrowed, PassError, Stage, StageToRun, accepts_any_change, epic_files,
                          every_file, keep_every_file, worktree_at)
from report_text import TITLE_LIMIT, ReportError, is_fragment, listed_report, located_texts, optional_text, place_of
from settings_reader import Settings
from worktrees import remove_worktree, stage_worktree

COMMENTS = "comments"
STANDARDS = "standards"
SPEC = "spec"
DESIGN = "design"
DIFF_LANES = (COMMENTS, STANDARDS, SPEC)
LANES = (*DIFF_LANES, DESIGN)
SMALL, MEDIUM, LARGE = "small", "medium", "large"
SIZES = (SMALL, MEDIUM, LARGE)
HIGH, LOW = "high", "low"
CONFIDENCES = (HIGH, MEDIUM, LOW)
REVIEW_ACTION = "review"
REPORT_REVIEW_ACTION = "report-review"
FIX_ACTION = "fix"
REVIEW_PREFIX = "review-"
FIX_PREFIX = "fix-"
REPORT_PREFIX = "review-"
FIX_COMMIT_MESSAGE = "Review fixes"
FIX_COMMENT_SUBJECT = "The review's fix"
HEAD_KEY = "review.head"
LOW_KEY = "review.low"
FIXES_KEY = "review.fixes"
DESIGNED_KEY = "review.designed"
FILING_KEY = "review.filing"


class ReviewError(PassError):
    """A reason the review or the fix writes nothing more, worded for the person who reads stderr."""


FIX_STAGE = Stage(name="fix", action=FIX_ACTION, prefix=FIX_PREFIX, state_key=None, commit_message=FIX_COMMIT_MESSAGE,
                  allowed_kind="files the epic added or changed", may_add_files=True, files_key="files",
                  wants=every_file, narrowed=keep_every_file, report=None, error=ReviewError)


@dataclass(frozen=True)
class Finding:
    """One thing a review lane found at a line of a file, or in the epic as a whole when `file` is None, with how much work its fix is and how sure the lane is. A
    finding about a comment the diff deleted carries that text in `deleted`, so the fix worker can put it back."""
    lane: str
    file: str | None
    line: int | None
    title: str
    note: str
    size: str
    confidence: str
    deleted: str | None
    demo: str | None
    seams: str | None

    @property
    def place(self) -> str:
        return place_of(self.file, self.line)

    @property
    def is_restoration(self) -> bool:
        """A finding about a deleted comment always goes to the fix worker, whatever its size and confidence, because
        the worker restores a comment that says why the code has its shape even when in doubt."""
        return self.deleted is not None

    @property
    def is_unsure(self) -> bool:
        return self.confidence == LOW and not self.is_restoration

    @property
    def is_fixable(self) -> bool:
        return self.is_restoration or (not self.is_unsure and self.size != LARGE)

    @property
    def is_filed_as_a_task(self) -> bool:
        """A large finding of a lane other than Design becomes a task outside the epic under the finding's title."""
        return self.is_large and self.lane != DESIGN

    @property
    def is_large(self) -> bool:
        return not self.is_restoration and not self.is_unsure and self.size == LARGE

    def fields(self) -> dict:
        shown = {"lane": self.lane, "file": self.file, "line": self.line, "title": self.title, "note": self.note,
                 "size": self.size, "confidence": self.confidence}
        optional = {"deleted": self.deleted, "demo": self.demo, "seams": self.seams}
        return {**shown, **{key: text for key, text in optional.items() if text is not None}}


@dataclass(frozen=True)
class ReviewToRun:
    """The review the lanes make: the lanes that run, the fixed point and the head it covers, its worktree, the files
    that changed since the fixed point, which the diff lanes read, the modules the epic touched, which the Design lane
    reads whole, and the lizard hints for the functions that grew since the fixed point, empty when the Design lane
    does not run."""
    epic: str
    lanes: tuple[str, ...]
    branch: str
    base: str
    head: str
    worktree: Path
    files: list[str]
    modules: list[str]
    hints: list[lizard_hints.Hint]

    def report(self, lane: str) -> Path:
        return self.worktree / SCRATCH_FOLDER / f"{REPORT_PREFIX}{lane}.json"

    def is_reported(self, lane: str) -> bool:
        """Whether the lane's report is still in the worktree and `settle` can read it, so the lane needs no worker."""
        try:
            lane_findings(self.report(lane), lane)
        except ReviewError:
            return False
        return True

    def actions(self) -> list[dict]:
        """The `review` action of each lane that has no report to read, or, when every lane has one, the
        `report-review` action alone, which starts no worker."""
        unreported = [lane for lane in self.lanes if not self.is_reported(lane)]
        if not unreported:
            return [{"action": REPORT_REVIEW_ACTION, "epic": self.epic}]
        return [self.action(lane) for lane in unreported]

    def action(self, lane: str) -> dict:
        printed = {"action": REVIEW_ACTION, "lane": lane, "epic": self.epic, "branch": self.branch,
                   "base": self.base, "head": self.head, "worktree": str(self.worktree),
                   "scratch": str(self.worktree / SCRATCH_FOLDER), "report": str(self.report(lane)),
                   "files": self.files}
        if lane == DESIGN:
            printed["files"] = self.modules
            printed["hints"] = [each.fields() for each in self.hints]
        return printed

    def hint_findings(self) -> list[Finding]:
        """The Design lane's findings for the hints. They are of low confidence, so the gate lists them and nothing
        fixes or files them."""
        return [Finding(DESIGN, each.file, each.line, f"Lizard hint: {each.name} passes the {each.metric} limit",
                        hint_note(each), MEDIUM, LOW, None, None, None) for each in self.hints]


@dataclass(frozen=True)
class Reviewed:
    """What a settled review did: the head it covered, the findings it sent to the fix worker, the tasks it filed
    and the findings it left for the gate."""
    head: str
    fixes: list[Finding]
    filed: list[str]
    unsure: list[Finding]

    def fields(self) -> dict:
        return {"head": self.head, "fixes": [each.fields() for each in self.fixes], "filed": self.filed,
                "low": [each.fields() for each in self.unsure]}


@dataclass(frozen=True)
class FixToRun:
    """The fix a worker makes: the commit it starts from, its worktree and the files it may touch, and the findings."""
    stage: StageToRun
    findings: list[Finding]

    def fields(self) -> dict:
        return {**self.stage.fields(), "findings": [each.fields() for each in self.findings]}


@dataclass(frozen=True)
class Fixed:
    """What a settled fix did: the commit it made, which names the paths outside the epic's files whose changes it
    undid, and the tasks it filed outside the epic for them."""
    committed: Committed
    filed: list[str]

    def fields(self) -> dict:
        return {**self.committed.fields(), "undone": self.committed.undone, "filed": self.filed}


def finding_of(lane: str, value: object, where: str) -> Finding:
    try:
        texts, line = located_texts(value, where, "a file, line, title, note, size and confidence",
                                    lane == DESIGN)
    except ReportError as error:
        raise ReviewError(str(error)) from error
    size = value.get("size")
    if size not in SIZES:
        raise ReviewError(f"the size of {where} must be one of {', '.join(SIZES)}, not {size!r}")
    confidence = value.get("confidence")
    if confidence not in CONFIDENCES:
        raise ReviewError(f"the confidence of {where} must be one of {', '.join(CONFIDENCES)}, not {confidence!r}")
    found = Finding(lane, texts.get("file"), line, texts["title"], texts["note"], size, confidence,
                    deleted_text(value.get("deleted"), where), optional_text(value.get("demo")),
                    optional_text(value.get("seams")))
    if found.is_filed_as_a_task:
        refuse_a_title_that_cannot_head_a_task(found, where)
    return found


def refuse_a_title_that_cannot_head_a_task(found: Finding, where: str) -> None:
    """A large finding is filed under its title as it is, and a task's title becomes a commit message when an epic lands
    one commit for each task, so the title must be whole and name no file."""
    if len(found.title) > TITLE_LIMIT:
        raise ReviewError(f"the title of {where} is {len(found.title)} characters, and a large finding is filed as a "
                          f"task under its title, so it must be a whole sentence of at most {TITLE_LIMIT} characters")
    if is_fragment(found.title):
        raise ReviewError(f"the title of {where} is {found.title!r}, which stops before it says its point, and a large "
                          "finding is filed as a task under its title, so it must be a whole sentence")
    named = [] if found.file is None else [path for path in paths_in(found.place) if path in found.title]
    if named:
        raise ReviewError(f"the title of {where} names the file {named[0]}, and a large finding is filed as a task "
                          "under its title, so it must name no file; the file and line belong in the finding's "
                          "own fields")


def deleted_text(value: object, where: str) -> str | None:
    """The text of the comment a finding says the diff deleted, or None when the finding names none."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ReviewError(f"the deleted text of {where} must be a string, not {value!r}")
    return value if value.strip() else None


def stored_findings(shown: dict, key: str) -> list[Finding]:
    """The findings the epic's metadata keeps under the key; empty when it keeps none."""
    value = metadata_of(shown).get(key)
    if value in (None, ""):
        return []
    try:
        listed = json.loads(value) if isinstance(value, str) else value
        if not isinstance(listed, list):
            raise TypeError("not a list")
        return [finding_of(str(each["lane"]), each, f"a finding in {key}") for each in listed]
    except (ValueError, KeyError, TypeError, ReviewError) as error:
        raise ReviewError(f"the {key} metadata of the epic cannot be read: {error!r}") from error


def low_confidence_lines(shown: dict) -> list[str]:
    """The gate comment's list of the review findings of low confidence, which no fix touched, or no line when
    none."""
    rows = [f"- {each.lane}, {each.place}: {each.title}. {each.note}"
            for each in stored_findings(shown, LOW_KEY)]
    if not rows:
        return []
    return ["", "Review findings of low confidence, which were never fixed:", *rows]


def as_json(findings: list[Finding]) -> str:
    return json.dumps([each.fields() for each in findings])


def lane_findings(report: Path, lane: str) -> list[Finding]:
    listed = listed_report(report, f"the {lane} lane's report {report}", ReviewError)
    return [finding_of(lane, each, f"finding {number} of the {lane} lane's report") for number, each in
            enumerate(listed, 1)]


def fixed_point(shown: dict, head: str, main_tree: Path) -> str:
    """The head the last review covered, or the merge base with main for the epic's first review, or when the
    recorded head is no longer behind the epic branch."""
    reviewed = str(metadata_of(shown).get(HEAD_KEY) or "")
    if reviewed and capture(["git", "merge-base", "--is-ancestor", reviewed, head], main_tree, None).returncode == 0:
        return reviewed
    return run(["git", "merge-base", MAIN_BRANCH, head], main_tree, None).strip()


def own_work_base(base: str, head: str, main_tree: Path) -> str:
    """The commit a diff to the head shows only the epic's own work against. When main was merged into the epic
    branch since the base, it is the base merged with the main commit that merge brought in, so main's hunks cancel
    out of the diff; otherwise, or when that merge conflicts, it is the base."""
    mainline = run(["git", "merge-base", MAIN_BRANCH, head], main_tree, None).strip()
    if capture(["git", "merge-base", "--is-ancestor", mainline, base], main_tree, None).returncode == 0:
        return base
    merged = capture(["git", "merge-tree", "--write-tree", base, mainline], main_tree, None)
    if merged.returncode != 0:
        return base
    return run(["git", "-c", f"user.name={FACTORY_ACTOR}", "-c", f"user.email={FACTORY_ACTOR}@localhost", "commit-tree",
                merged.stdout.strip(), "-p", base, "-p", mainline, "-m", f"{base} with {MAIN_BRANCH}"],
               main_tree, None).strip()


def lane_stage(lane: str) -> str:
    """The name of a lane as a stage that runs on a tier of its own, which an epic's `stage_tiers` rule can name."""
    return f"{REVIEW_ACTION}-{lane}"


def review_owed(epic: str, shown: dict, branch: str, settings: Settings, main_tree: Path) -> ReviewToRun | None:
    """The review this pass still owes, over which lanes, base and files, or None when the epic's files hold no change
    since the fixed point or a fix is still owed. The Design lane and its hints are left out once a review that held
    them has settled. It cuts no worktree. The path in the result is where one belongs."""
    if stored_findings(shown, FIXES_KEY):
        return None
    head = required_head(branch, main_tree, ReviewError)
    base = own_work_base(fixed_point(shown, head, main_tree), head, main_tree)
    since = set(run(["git", "diff", "--name-only", "--no-renames", base, head], main_tree, None).splitlines())
    modules = epic_files(head, settings, main_tree)
    files = [path for path in modules if path in since]
    if not files:
        return None
    path = stage_worktree(REVIEW_PREFIX, epic, main_tree)
    if metadata_of(shown).get(DESIGNED_KEY):
        return ReviewToRun(epic, DIFF_LANES, branch, base, head, path, files, modules, [])
    hints = lizard_hints.hints_between(base, head, files, settings.lizard_limits, main_tree)
    return ReviewToRun(epic, LANES, branch, base, head, path, files, modules, hints)


def to_run(epic: str, shown: dict, branch: str, settings: Settings, home: Path, main_tree: Path) -> ReviewToRun | None:
    """The review this pass still owes, with its worktree cut at the epic branch's head for the lanes' workers."""
    owed = review_owed(epic, shown, branch, settings, main_tree)
    if owed is not None:
        worktree_at(owed.worktree, owed.head, home, main_tree)
    return owed


def hint_note(hint: lizard_hints.Hint) -> str:
    grew = "is new" if hint.was is None else f"grew from {hint.was}"
    return f"{hint.name} {grew}, to a {hint.metric} of {hint.value} against the limit of {hint.limit}."


def fix_owed(epic: str, shown: dict, branch: str, settings: Settings, main_tree: Path) -> FixToRun | None:
    """The fix the last review left owed, or None when it left nothing to fix. It cuts no worktree. The path in the
    result is where one belongs."""
    findings = stored_findings(shown, FIXES_KEY)
    if not findings:
        return None
    head = required_head(branch, main_tree, ReviewError)
    return FixToRun(StageToRun(FIX_STAGE, epic, branch, head, FIX_STAGE.worktree_of(epic, main_tree),
                               Narrowed.whole(epic_files(head, settings, main_tree))), findings)


def fix_to_run(epic: str, shown: dict, branch: str, settings: Settings, home: Path, main_tree: Path) -> FixToRun | None:
    """The fix the last review left owed, with its worktree cut at the epic branch's head for the fix worker."""
    owed = fix_owed(epic, shown, branch, settings, main_tree)
    if owed is not None:
        worktree_at(owed.stage.worktree, owed.stage.head, home, main_tree)
    return owed


def found_work(epic: str, finding: Finding) -> FoundWork:
    """The finding in the lane's own words: the Demo and Seams its report gave, and its place, which goes to a
    comment because the description names no file."""
    what = (f"The {finding.lane} lane of the review of the epic {epic} found this and sized it large, with "
            f"{finding.confidence} confidence, so it was filed outside the epic:\n\n{finding.title}: {finding.note}")
    place = None if finding.file is None else finding.place
    return FoundWork(finding.title, what, finding.demo, finding.seams, place)


@dataclass(frozen=True)
class Filing:
    """What `settle` did on a head before it saved the review: the task each large finding became, under a key that
    names the finding, and whether it posted the review comment. Filing a task and sighting a design finding are not
    repeatable, so a call that runs again on the same head does only what this record lacks."""
    head: str
    filed: dict[str, str]
    commented: bool

    @staticmethod
    def kept_by(shown: dict, head: str) -> Filing:
        """The record the epic keeps for the head, or an empty one when it keeps none or keeps one for another head."""
        none = Filing(head, {}, False)
        value = metadata_of(shown).get(FILING_KEY)
        try:
            held = json.loads(value) if isinstance(value, str) else value
            if not isinstance(held, dict) or held["head"] != head:
                return none
            return Filing(head, {str(key): str(bead) for key, bead in held["filed"].items()}, held["commented"] is True)
        except (ValueError, KeyError, AttributeError):
            return none

    def as_json(self) -> str:
        return json.dumps({"head": self.head, "filed": self.filed, "commented": self.commented})


def kept_in(epic: str, filing: Filing, main_tree: Path) -> Filing:
    """Saves the record on the epic, so a call that fails later finds what this one did, and returns it."""
    update_metadata(epic, MetadataChange({FILING_KEY: filing.as_json()}, ()), main_tree, env_as_factory())
    return filing


def task_key(finding: Finding) -> str:
    return json.dumps(finding.fields(), sort_keys=True)


def file_large(epic: str, large: list[Finding], filing: Filing, main_tree: Path) -> Filing:
    """Files each large finding that the record lacks outside the epic, linked discovered-from to the epic, for a bench
    or a later epic, and keeps the record after each. The Design lane's findings go to design_findings, which keys and
    sights them, one finding at a time under its own key for a problem; the others become tasks with no area, so no
    lap of this epic takes them."""
    for each in (found for found in large if found.lane != DESIGN):
        if task_key(each) not in filing.filed:
            bead = file_found_outside(found_work(epic, each), epic, main_tree)
            filing = kept_in(epic, replace(filing, filed={**filing.filed, task_key(each): bead}), main_tree)
    for each in (found for found in large if found.lane == DESIGN and found.file is not None):
        problem = design_findings.Problem(each.file, each.line, each.title, each.note)
        if problem.key not in filing.filed:
            [settled] = design_findings.settle(epic, [problem], main_tree)
            filing = kept_in(epic, replace(filing, filed={**filing.filed, problem.key: settled.bead}), main_tree)
    return filing


def review_comment(owed: ReviewToRun, findings: list[Finding], fixes: list[Finding], large: list[Finding],
                   unsure: list[Finding]) -> str:
    lines = [f"Review of {owed.base}..{owed.head} over {len(owed.files)} files: {len(findings)} findings, "
             f"{len(fixes)} for the fix worker, {len(large)} large filed outside the epic, {len(unsure)} of low "
             "confidence for the gate."]
    lines += [f"- {each.lane}, {each.size}, {each.confidence}: {each.place} {each.title}"
              for each in findings]
    return "\n".join(lines)


def settle(epic: str, branch: str, settings: Settings, home: Path, main_tree: Path) -> Reviewed:
    """Takes the reports of the lanes that ran: sends the findings to fix to the fix worker, keeps the unsure ones
    for the gate, and files the large ones outside the epic."""
    shown = read_bead(epic, main_tree)
    owed = review_owed(epic, shown, branch, settings, main_tree)
    if owed is None:
        raise ReviewError(f"{epic} waits on no review, so nothing was written")
    findings = [finding for lane in owed.lanes for finding in lane_findings(owed.report(lane), lane)]
    findings += owed.hint_findings()
    fixes = [each for each in findings if each.is_fixable]
    large = [each for each in findings if each.is_large]
    unsure = [each for each in findings if each.is_unsure]
    kept_unsure = stored_findings(shown, LOW_KEY) + unsure
    env = env_as_factory()
    filing = file_large(epic, large, Filing.kept_by(shown, owed.head), main_tree)
    if not filing.commented:
        comment_from_file(epic, review_comment(owed, findings, fixes, large, unsure), main_tree, env)
        filing = kept_in(epic, replace(filing, commented=True), main_tree)
    saved: dict[str, object] = {HEAD_KEY: owed.head, LOW_KEY: as_json(kept_unsure)}
    if fixes:
        saved[FIXES_KEY] = as_json(fixes)
    if DESIGN in owed.lanes:
        saved[DESIGNED_KEY] = 1
    update_metadata(epic, pass_ledger.counted_by_review(shown).also(saved, FILING_KEY), main_tree, env)
    remove_worktree(owed.worktree, main_tree)
    return Reviewed(owed.head, fixes, list(filing.filed.values()), unsure)


def served_by(path: str, findings: list[Finding]) -> list[Finding]:
    """The findings a change to the path served: those that name the path, or all of the fix's findings when none
    does, because the worker followed one of them there."""
    named = [each for each in findings if each.file == path or path in each.title or path in each.note]
    return named or findings


def undone_work(epic: str, path: str, served: list[Finding]) -> FoundWork:
    """The change the scheduler undid, in words that name the findings it served. The path goes to the `found at:`
    comment, because the description names no file."""
    titles = ", ".join(each.title for each in served)
    what = (f"The fix worker of the review of the epic {epic} changed a file outside the epic's files while it fixed "
            f"{titles}. The scheduler undid the change and filed it here. The file is the one the found-at comment "
            "names.\n\nThe findings it served:\n"
            + "\n".join(f"- {each.title}: {each.note}" for each in served))
    return FoundWork(undone_title(epic, path, titles), what, None, None, path)


def undone_title(epic: str, path: str, titles: str) -> str:
    """The task's title names the findings when that title is whole within the title limit and names no file, because
    the title becomes a commit message when an epic lands one commit for each task; otherwise it names the epic."""
    named = f"A fix of {titles} reaches a file outside the epic"
    if len(named) <= TITLE_LIMIT and path not in named:
        return named
    return f"A review fix of the epic {epic} reaches a file outside it"


def settle_fix(epic: str, branch: str, settings: Settings, home: Path, main_tree: Path) -> Fixed:
    """Commits what the fix worker left in the epic's files as one commit on the epic branch, and moves the review's
    fixed point past it. The worker's changes to any other file are undone first, and each is filed outside the epic
    with the findings it served once the commit is made."""
    shown = read_bead(epic, main_tree)
    owed = fix_owed(epic, shown, branch, settings, main_tree)
    if owed is None:
        raise ReviewError(f"{epic} waits on no fix, so nothing was written")
    pass_support.refuse_a_lost_worktree(owed.stage)
    settled = pass_support.settle_keeping_the_allowed_paths(owed.stage, accepts_any_change, settings, home, main_tree)
    filed = [file_found_outside(undone_work(epic, path, served_by(path, owed.findings)), epic, main_tree)
             for path in settled.undone]
    env = env_as_factory()
    run(["bd", "comment", epic, settled.comment(FIX_COMMENT_SUBJECT)], main_tree, env)
    run(["bd", "update", epic, *set_metadata((HEAD_KEY, settled.head)), *unset_metadata(FIXES_KEY)], main_tree, env)
    return Fixed(settled, filed)
