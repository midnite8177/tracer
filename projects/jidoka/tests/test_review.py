import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fake_bd  # noqa: E402
import jidoka_fixture as fixture  # noqa: E402
import test_scheduler  # noqa: E402
import test_validation  # noqa: E402

BUILT_FILE = "till.txt"
LANES = ["comments", "standards", "spec", "design"]
DIFF_LANES = ["comments", "standards", "spec"]
FIX_SUBJECT = "Review fixes"


def finding(title: str, size: str, confidence: str, file: str = BUILT_FILE) -> dict:
    return {"file": file, "line": 1, "title": title, "note": f"{title}, as the lane reads it", "size": size,
            "confidence": confidence}


class ReviewCase(test_validation.ValidationCase):
    def finish_epic_at_the_review(self) -> tuple[str, dict]:
        """An epic whose one task built a file and whose tidy changed nothing; returns the epic and the moves that
        hold the review's lanes."""
        epic = self.new_epic()
        task = self.new_task_under(epic)
        self.hand_off(epic, {task: "till"})
        [action] = self.next_printed(epic)["actions"]
        self.leave_in(Path(action["worktree"]), BUILT_FILE, test_scheduler.BUILT_TEXT)
        return epic, self.tidied(test_scheduler.SchedulerCase.build_done(self, epic, action["task"]))

    def tidied(self, printed: dict) -> dict:
        """Reports the tidy done with nothing changed, as often as the moves hold one."""
        while any(each["action"] == "tidy" for each in printed["actions"]):
            done = self.launch(test_scheduler.SCHEDULER, "report-tidy", printed["epic"])
            self.assertEqual(0, done.returncode, done.stderr)
            printed = json.loads(done.stdout)
        return printed

    def review_actions_of(self, printed: dict) -> list[dict]:
        return [each for each in printed["actions"] if each["action"] == "review"]

    def write_lanes(self, printed: dict, findings: dict[str, list[dict]]) -> None:
        for action in self.review_actions_of(printed):
            Path(action["report"]).write_text(json.dumps(findings.get(action["lane"], [])), encoding="utf-8")

    def report_review(self, epic: str) -> subprocess.CompletedProcess:
        return self.launch(test_scheduler.SCHEDULER, "report-review", epic)

    def reviewed(self, printed: dict, findings: dict[str, list[dict]]) -> dict:
        self.write_lanes(printed, findings)
        done = self.report_review(printed["epic"])
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def report_fix(self, epic: str) -> subprocess.CompletedProcess:
        return self.launch(test_scheduler.SCHEDULER, "report-fix", epic)

    def fix_action_of(self, printed: dict) -> dict:
        [action] = [each for each in printed["actions"] if each["action"] == "fix"]
        return action

    def epic_log(self, epic: str) -> list[str]:
        branch = self.metadata(epic)["factory.branch"]
        return test_validation.git(self.repo, "log", "--format=%s", f"main..{branch}").splitlines()

    def red_validation(self, printed: dict) -> tuple[dict, str]:
        """Settles the review with no finding and a red full suite; returns the moves and the task validation filed
        in the epic."""
        self.queue_validation_exit_codes(printed["epic"], 1)
        moved = self.reviewed(printed, {})
        self.assertEqual("fail", moved["validation"]["result"])
        return moved, moved["validation"]["filed"]

    def next_pass_review(self, printed: dict, task: str, new_file: str) -> dict:
        """Builds the filed task with a file of its own, merges it, and tidies; returns the moves that hold the
        next pass's review."""
        [lap] = [each for each in printed["actions"] if each.get("task") == task]
        self.leave_in(Path(lap["worktree"]), new_file, "more = 2\n")
        return self.tidied(test_scheduler.SchedulerCase.build_done(self, printed["epic"], task))


class ReviewLanesTests(ReviewCase):
    def test_the_four_lanes_are_printed_together_on_one_head_each_with_its_own_report_and_no_validation_runs(self):
        epic, printed = self.finish_epic_at_the_review()

        lanes = self.review_actions_of(printed)

        self.assertEqual(LANES, [each["lane"] for each in lanes])
        self.assertEqual(1, len({each["head"] for each in lanes}))
        self.assertEqual(4, len({each["report"] for each in lanes}))
        self.assertEqual([[BUILT_FILE]] * 4, [each["files"] for each in lanes])
        self.assertTrue(Path(lanes[0]["worktree"]).is_dir())
        self.assertIsNone(printed["validation"])
        self.assertEqual([], self.validation_runs_of(epic))

    def test_the_lanes_repeat_on_every_call_until_they_are_reported(self):
        epic, printed = self.finish_epic_at_the_review()

        again = self.next_printed(epic)

        self.assertEqual(self.review_actions_of(printed), self.review_actions_of(again))

    def test_a_finding_without_a_size_is_refused_and_nothing_is_written(self):
        epic, printed = self.finish_epic_at_the_review()
        unsized = finding("Long function", "small", "high")
        del unsized["size"]
        self.write_lanes(printed, {"standards": [unsized]})

        done = self.report_review(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn("size", done.stderr)
        self.assertNotIn("review.head", self.metadata(epic))
        self.assertEqual(["standards"], [each["lane"] for each in self.review_actions_of(self.next_printed(epic))])

    def test_a_finding_with_a_confidence_outside_high_medium_and_low_is_refused(self):
        epic, printed = self.finish_epic_at_the_review()
        self.write_lanes(printed, {"comments": [finding("Echo", "small", "90")]})

        done = self.report_review(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn("confidence", done.stderr)

    def test_a_lane_that_wrote_no_report_is_refused(self):
        epic, printed = self.finish_epic_at_the_review()
        self.write_lanes(printed, {})
        Path(self.review_actions_of(printed)[2]["report"]).unlink()

        done = self.report_review(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn("spec", done.stderr)

    def test_lanes_with_no_finding_send_the_epic_on_to_validation(self):
        epic, printed = self.finish_epic_at_the_review()

        moved = self.reviewed(printed, {})

        self.assertEqual("pass", moved["validation"]["result"])
        self.assertIn("human", self.shown(epic)["labels"])


class SavingTheReviewTests(ReviewCase):
    MANY = {"standards": [finding(f"Long function {number}", "small", "high") for number in range(100)],
            "spec": [finding("Split the till module", "large", "high")]}

    def make_the_save_fail(self) -> Path:
        """Puts a bd first on the PATH that refuses the `bd update` that saves the review, the one whose --metadata
        file holds review.head, while the returned file exists, and answers every other call as the fake does."""
        marker = self.root / "bd-save-fails"
        marker.write_text("", encoding="utf-8")
        fixture.write_executable(self.bin / "bd", "\n".join([
            f"#!{sys.executable}",
            "import os, subprocess, sys",
            "args = sys.argv[1:]",
            "saves = args[:1] == ['update'] and '--metadata' in args and "
            "'review.head' in open(args[args.index('--metadata') + 1][1:], encoding='utf-8').read()",
            f"if os.path.exists({str(marker)!r}) and saves:",
            "    print('bd: the command line is too long', file=sys.stderr)",
            "    sys.exit(1)",
            f"sys.exit(subprocess.call([sys.executable, {str(Path(fake_bd.__file__).resolve())!r}, "
            "*sys.argv[1:]]))",
            ""]))
        self.addCleanup(lambda: fixture.write_forwarder(
            self.bin / "bd", [sys.executable, str(Path(fake_bd.__file__).resolve())]))
        return marker

    def lanes_to_run(self, epic: str) -> list[str]:
        return [each["lane"] for each in self.review_actions_of(self.next_printed(epic))]

    def review_comments(self, epic: str) -> list[str]:
        return [str(each["text"]) for each in self.comments(epic) if str(each["text"]).startswith("Review of ")]

    def test_a_review_with_a_hundred_findings_reaches_bd_through_a_file_and_no_call_carries_a_finding(self):
        epic, printed = self.finish_epic_at_the_review()

        moved = self.reviewed(printed, self.MANY)

        calls = fixture.fake_beads_calls(self.repo)
        updates = [call for call in calls if call[0] == "update"]
        self.assertEqual([], [argument for call in updates for argument in call if "Long function" in argument])
        self.assertTrue(any(call[1] == epic and "--metadata" in call for call in updates))
        self.assertEqual(100, len(self.fix_action_of(moved)["findings"]))
        self.assertEqual(100, len(json.loads(self.metadata(epic)["review.fixes"])))
        self.assertEqual(1, len(moved["review"]["filed"]))

    def test_a_restart_after_a_failed_save_prints_the_report_of_the_review_and_no_lane_whose_report_is_still_there(self):
        epic, printed = self.finish_epic_at_the_review()
        self.write_lanes(printed, self.MANY)
        marker = self.make_the_save_fail()
        self.assertEqual(1, self.report_review(epic).returncode)

        self.assertEqual([], self.lanes_to_run(epic))
        self.assertEqual([("report-review", epic)],
                         [(each["action"], each["epic"]) for each in self.next_printed(epic)["actions"]])
        marker.unlink()
        done = self.report_review(epic)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(100, len(self.fix_action_of(json.loads(done.stdout))["findings"]))
        self.assertEqual(1, len(json.loads(done.stdout)["review"]["filed"]))

    def test_a_restart_after_a_failed_save_files_each_large_finding_and_posts_the_review_comment_once(self):
        epic, printed = self.finish_epic_at_the_review()
        design = finding("Till mixes pricing with printing", "large", "medium")
        self.write_lanes(printed, {**self.MANY, "design": [design]})
        marker = self.make_the_save_fail()
        self.assertEqual(1, self.report_review(epic).returncode)
        marker.unlink()

        done = self.report_review(epic)

        self.assertEqual(0, done.returncode, done.stderr)
        filed = json.loads(done.stdout)["review"]["filed"]
        [spec_task, design_task] = filed
        self.assertEqual(1, len(self.review_comments(epic)))
        self.assertEqual(1, len([text for text in self.comments(design_task) if text["text"].startswith("Sighting:")]))
        self.assertEqual([epic], [link[1] for link in self.links_of(spec_task)])
        self.assertNotIn("review.filing", self.metadata(epic))

    def test_a_restart_names_a_lane_with_no_report_as_the_only_lane_to_run(self):
        epic, printed = self.finish_epic_at_the_review()
        self.write_lanes(printed, {})
        Path(self.review_actions_of(printed)[2]["report"]).unlink()

        self.assertEqual(["spec"], self.lanes_to_run(epic))

    def test_a_restart_names_a_lane_whose_report_cannot_be_read_as_one_to_run(self):
        epic, printed = self.finish_epic_at_the_review()
        self.write_lanes(printed, {})
        Path(self.review_actions_of(printed)[1]["report"]).write_text("[{", encoding="utf-8")

        self.assertEqual(["standards"], self.lanes_to_run(epic))

    def test_a_review_comment_longer_than_a_command_line_reaches_bd_through_a_file(self):
        epic, printed = self.finish_epic_at_the_review()

        self.reviewed(printed, self.MANY)

        comments = [call for call in fixture.fake_beads_calls(self.repo) if call[:2] == ["comment", epic]]
        self.assertEqual([], [call for call in comments if any("Long function" in argument for argument in call)])
        self.assertTrue(any("--file" in call for call in comments))
        self.assertIn("Long function 99", self.review_comments(epic)[0])


class FixWorkerTests(ReviewCase):
    FINDINGS = {"comments": [finding("Echo", "small", "high")],
                "standards": [finding("Long function", "medium", "medium")],
                "spec": [finding("Unasked flag", "small", "low"), finding("Split the module", "large", "low")]}

    def test_small_and_medium_findings_of_high_or_medium_confidence_go_to_one_fix_worker(self):
        epic, printed = self.finish_epic_at_the_review()

        moved = self.reviewed(printed, self.FINDINGS)

        action = self.fix_action_of(moved)
        self.assertEqual(["Echo", "Long function"], [each["title"] for each in action["findings"]])
        self.assertEqual([BUILT_FILE], action["files"])
        self.assertEqual(["fix"], [each["action"] for each in moved["actions"]])
        self.assertIsNone(moved["validation"])

    def test_a_finding_with_line_0_reaches_the_fix_worker_as_a_finding_with_no_line(self):
        epic, printed = self.finish_epic_at_the_review()
        about_a_commit_subject = {**finding("Subject echoes the title", "small", "high"), "line": 0}

        moved = self.reviewed(printed, {"comments": [about_a_commit_subject]})

        self.assertEqual([None], [each["line"] for each in self.fix_action_of(moved)["findings"]])

    def test_a_finding_that_names_no_file_reaches_the_fix_worker_as_a_finding_about_the_epic(self):
        epic, printed = self.finish_epic_at_the_review()
        about_two_commit_subjects = {key: value for key, value in finding("Subjects repeat", "small", "high").items()
                                     if key not in ("file", "line")}

        moved = self.reviewed(printed, {"comments": [about_two_commit_subjects]})

        self.assertEqual([(None, None)],
                         [(each["file"], each["line"]) for each in self.fix_action_of(moved)["findings"]])

    def test_a_large_finding_that_names_no_file_is_filed_outside_the_epic(self):
        epic, printed = self.finish_epic_at_the_review()
        large = {**finding("Subjects repeat", "large", "high"), "file": ""}

        moved = self.reviewed(printed, {"comments": [large]})

        self.assertEqual(1, len(moved["review"]["filed"]))

    def test_a_design_finding_that_names_no_file_is_refused_and_nothing_is_written(self):
        epic, printed = self.finish_epic_at_the_review()
        self.write_lanes(printed, {"design": [{**finding("Shallow module", "large", "high"), "file": ""}]})

        done = self.report_review(epic)

        self.assertEqual(1, done.returncode)

    def test_a_finding_about_a_deleted_comment_reaches_the_fix_worker_with_the_deleted_text(self):
        epic, printed = self.finish_epic_at_the_review()
        why = "// the inner join drops rows with no till on purpose"
        lost_intent = {**finding("Lost intent", "small", "high"), "deleted": why}

        moved = self.reviewed(printed, {"comments": [lost_intent], "standards": [finding("Echo", "small", "high")]})

        self.assertEqual([why, None], [each.get("deleted") for each in self.fix_action_of(moved)["findings"]])

    def test_a_finding_about_a_deleted_comment_goes_to_the_fix_worker_whatever_its_size_and_confidence(self):
        epic, printed = self.finish_epic_at_the_review()
        why = "// the inner join drops rows with no till on purpose"
        unsure = {**finding("Lost intent", "small", "low"), "deleted": why}
        large = {**finding("Lost order", "large", "high"), "deleted": why}

        moved = self.reviewed(printed, {"comments": [unsure, large]})

        self.assertEqual(["Lost intent", "Lost order"], [each["title"] for each in self.fix_action_of(moved)["findings"]])
        self.assertEqual(([], []), (moved["review"]["filed"], moved["review"]["low"]))

    def test_a_finding_whose_deleted_text_is_not_a_string_is_refused_and_nothing_is_written(self):
        epic, printed = self.finish_epic_at_the_review()
        self.write_lanes(printed, {"comments": [{**finding("Lost intent", "small", "high"), "deleted": 7}]})

        done = self.report_review(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn("deleted", done.stderr)
        self.assertNotIn("review.head", self.metadata(epic))

    def test_low_confidence_findings_are_never_fixed_nor_filed_and_the_gate_counts_them(self):
        epic, printed = self.finish_epic_at_the_review()
        moved = self.reviewed(printed, self.FINDINGS)

        done = self.report_fix(epic)

        self.assertEqual(0, done.returncode, done.stderr)
        fixed = json.loads(done.stdout)
        self.assertEqual(([], []), (moved["review"]["filed"], self.lap_actions(fixed)))
        self.assertEqual(["Unasked flag", "Split the module"],
                         [each["title"] for each in json.loads(self.metadata(epic)["review.low"])])
        [gate] = self.gate_comments(epic)
        self.assertIn("\n- 2 review findings of low confidence, never fixed\n", gate)
        self.assertNotIn("Unasked flag", gate)

    def test_what_the_fix_worker_changed_lands_in_one_commit_and_validation_runs(self):
        epic, printed = self.finish_epic_at_the_review()
        branch = self.metadata(epic)["factory.branch"]
        moved = self.reviewed(printed, self.FINDINGS)
        self.leave_in(Path(self.fix_action_of(moved)["worktree"]), BUILT_FILE, "total = 2\n")

        done = self.report_fix(epic)

        self.assertEqual(0, done.returncode, done.stderr)
        fixed = json.loads(done.stdout)
        self.assertEqual(FIX_SUBJECT, self.epic_log(epic)[0])
        self.assertEqual("total = 2", test_validation.git(self.repo, "show", f"{branch}:{BUILT_FILE}"))
        self.assertEqual([BUILT_FILE], fixed["fix"]["changed"])
        self.assertEqual("pass", fixed["validation"]["result"])

    def test_a_fix_that_moves_code_into_a_new_file_commits_the_new_file_with_the_epic_files(self):
        epic, printed = self.finish_epic_at_the_review()
        branch = self.metadata(epic)["factory.branch"]
        moved = self.reviewed(printed, self.FINDINGS)
        worktree = Path(self.fix_action_of(moved)["worktree"])
        self.leave_in(worktree, BUILT_FILE, "total = 2\n")
        self.leave_in(worktree, "till_totals.txt", "moved = 1\n")

        done = self.report_fix(epic)

        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual([BUILT_FILE, "till_totals.txt"], json.loads(done.stdout)["fix"]["changed"])
        self.assertEqual("moved = 1", test_validation.git(self.repo, "show", f"{branch}:till_totals.txt"))

    def test_a_fix_that_adds_a_file_in_an_acceptance_folder_is_refused_and_nothing_is_committed(self):
        epic, printed = self.finish_epic_at_the_review()
        branch = self.metadata(epic)["factory.branch"]
        head = test_validation.git(self.repo, "rev-parse", branch)
        moved = self.reviewed(printed, self.FINDINGS)
        spec = f"{test_scheduler.ACCEPTANCE}/till.feature"
        self.leave_in(Path(self.fix_action_of(moved)["worktree"]), spec, "stray\n")

        done = self.report_fix(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn(spec, done.stderr)
        self.assertEqual(head, test_validation.git(self.repo, "rev-parse", branch))
        self.assertEqual(["fix"], [each["action"] for each in self.next_printed(epic)["actions"]])

    def test_a_fix_whose_worktree_is_gone_is_refused_instead_of_settled_as_a_fix_that_changed_nothing(self):
        epic, printed = self.finish_epic_at_the_review()
        branch = self.metadata(epic)["factory.branch"]
        head = test_validation.git(self.repo, "rev-parse", branch)
        worktree = Path(self.fix_action_of(self.reviewed(printed, self.FINDINGS))["worktree"])
        self.leave_in(worktree, BUILT_FILE, "total = 2\n")
        test_validation.git(self.repo, "worktree", "remove", "--force", str(worktree))

        done = self.report_fix(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn(str(worktree), done.stderr)
        self.assertEqual(head, test_validation.git(self.repo, "rev-parse", branch))
        self.assertEqual(["fix"], [each["action"] for each in self.next_printed(epic)["actions"]])

    def test_a_fix_whose_worktree_moved_to_another_head_is_refused_and_nothing_is_committed(self):
        epic, printed = self.finish_epic_at_the_review()
        branch = self.metadata(epic)["factory.branch"]
        head = test_validation.git(self.repo, "rev-parse", branch)
        worktree = Path(self.fix_action_of(self.reviewed(printed, self.FINDINGS))["worktree"])
        test_validation.git(worktree, "commit", "--allow-empty", "--message", "Moved by hand")

        done = self.report_fix(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn(str(worktree), done.stderr)
        self.assertEqual(head, test_validation.git(self.repo, "rev-parse", branch))


class FixOutsideTheEpicTests(ReviewCase):
    OUTSIDE = "README.md"
    FINDINGS = {"comments": [finding("Echo", "small", "high")],
                "standards": [finding("Long function", "medium", "medium", OUTSIDE)]}

    def fixed_outside(self) -> tuple[str, str, dict]:
        """Settles a fix that changed a file of the epic and a file outside it; returns the epic, its branch and the
        scheduler's report."""
        epic, printed = self.finish_epic_at_the_review()
        branch = self.metadata(epic)["factory.branch"]
        worktree = Path(self.fix_action_of(self.reviewed(printed, self.FINDINGS))["worktree"])
        self.leave_in(worktree, BUILT_FILE, "total = 2\n")
        self.leave_in(worktree, self.OUTSIDE, "stray\n")
        done = self.report_fix(epic)
        self.assertEqual(0, done.returncode, done.stderr)
        return epic, branch, json.loads(done.stdout)

    def texts_of(self, task: str) -> list[str]:
        return [str(each["text"]) for each in self.comments(task)]

    def test_a_fix_that_changes_a_file_outside_the_epics_files_keeps_the_epics_files_and_undoes_the_other(self):
        epic, branch, fixed = self.fixed_outside()

        self.assertEqual("total = 2", test_validation.git(self.repo, "show", f"{branch}:{BUILT_FILE}"))
        self.assertEqual(test_validation.git(self.repo, "show", f"main:{self.OUTSIDE}"),
                         test_validation.git(self.repo, "show", f"{branch}:{self.OUTSIDE}"))
        self.assertEqual(FIX_SUBJECT, self.epic_log(epic)[0])
        self.assertEqual(([BUILT_FILE], [self.OUTSIDE]), (fixed["fix"]["changed"], fixed["fix"]["undone"]))
        self.assertEqual("pass", fixed["validation"]["result"])

    def test_each_undone_file_is_filed_outside_the_epic_as_discovered_work_that_names_its_finding(self):
        epic, branch, fixed = self.fixed_outside()

        [task] = fixed["fix"]["filed"]
        self.assertEqual((None, {("discovered-from", epic)}), (self.shown(task).get("parent"), self.links_of(task)))
        self.assertNotIn(task, self.children_of(epic).values())
        self.assertNotIn("lap.area", self.metadata(task))
        self.assertEqual("A fix of Long function reaches a file outside the epic", self.shown(task)["title"])
        description = self.shown(task)["description"]
        self.assertIn("Long function", description)
        self.assertNotIn("Echo", description)
        self.assertNotIn(self.OUTSIDE, description)
        self.assertIn(f"found at: {self.OUTSIDE}", self.texts_of(task))

    def test_an_undone_file_that_no_finding_names_is_filed_with_every_finding_the_fix_held(self):
        epic, printed = self.finish_epic_at_the_review()
        moved = self.reviewed(printed, {"comments": [finding("Echo", "small", "high")],
                                        "standards": [finding("Long function", "medium", "medium")]})
        worktree = Path(self.fix_action_of(moved)["worktree"])
        self.leave_in(worktree, self.OUTSIDE, "stray\n")

        done = self.report_fix(epic)

        self.assertEqual(0, done.returncode, done.stderr)
        [task] = json.loads(done.stdout)["fix"]["filed"]
        description = self.shown(task)["description"]
        self.assertIn("Echo", description)
        self.assertIn("Long function", description)

    def test_an_undone_file_whose_findings_make_a_title_too_long_is_filed_under_a_whole_title_naming_the_epic(self):
        long_title = "Collapse the three near-identical total helpers into one that every caller of the till shares"
        epic, printed = self.finish_epic_at_the_review()
        moved = self.reviewed(printed, {"standards": [finding(long_title, "medium", "medium", self.OUTSIDE)]})
        self.leave_in(Path(self.fix_action_of(moved)["worktree"]), self.OUTSIDE, "stray\n")

        done = self.report_fix(epic)

        self.assertEqual(0, done.returncode, done.stderr)
        [task] = json.loads(done.stdout)["fix"]["filed"]
        shown = self.shown(task)
        self.assertEqual(f"A review fix of the epic {epic} reaches a file outside it", shown["title"])
        self.assertIn(long_title, shown["description"])

    def test_a_fix_that_changes_only_the_epics_files_files_nothing(self):
        epic, printed = self.finish_epic_at_the_review()
        moved = self.reviewed(printed, self.FINDINGS)
        self.leave_in(Path(self.fix_action_of(moved)["worktree"]), BUILT_FILE, "total = 2\n")

        done = self.report_fix(epic)

        fixed = json.loads(done.stdout)["fix"]
        self.assertEqual(([], []), (fixed["undone"], fixed["filed"]))

    def test_a_fix_that_adds_a_file_in_an_acceptance_folder_and_changes_a_file_outside_the_epic_is_still_refused(self):
        epic, printed = self.finish_epic_at_the_review()
        branch = self.metadata(epic)["factory.branch"]
        head = test_validation.git(self.repo, "rev-parse", branch)
        worktree = Path(self.fix_action_of(self.reviewed(printed, self.FINDINGS))["worktree"])
        spec = f"{test_scheduler.ACCEPTANCE}/till.feature"
        self.leave_in(worktree, spec, "stray\n")
        self.leave_in(worktree, self.OUTSIDE, "stray\n")

        done = self.report_fix(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn(spec, done.stderr)
        self.assertEqual(head, test_validation.git(self.repo, "rev-parse", branch))
        self.assertEqual("stray", (worktree / self.OUTSIDE).read_text(encoding="utf-8").strip())



class LargeFindingTests(ReviewCase):
    LARGE = {"spec": [finding("Split the till module", "large", "high")]}

    def assert_filed_outside(self, epic: str, task: str) -> None:
        self.assertEqual((None, {("discovered-from", epic)}), (self.shown(task).get("parent"), self.links_of(task)))
        self.assertNotIn(task, self.children_of(epic).values())
        self.assertNotIn("lap.area", self.metadata(task))

    def test_a_large_finding_is_filed_outside_the_epic_linked_discovered_from_it_and_validation_runs(self):
        epic, printed = self.finish_epic_at_the_review()

        moved = self.reviewed(printed, self.LARGE)

        [task] = moved["review"]["filed"]
        self.assert_filed_outside(epic, task)
        self.assertIn("Split the till module", self.shown(task)["title"])
        self.assertIn(epic, self.shown(task)["description"])
        self.assertEqual([], self.lap_actions(moved))
        self.assertEqual("pass", moved["validation"]["result"])

    def large_with(self, **words: str) -> str:
        epic, printed = self.finish_epic_at_the_review()
        moved = self.reviewed(printed, {"spec": [{**self.LARGE["spec"][0], **words}]})
        [task] = moved["review"]["filed"]
        return task

    def texts_of(self, task: str) -> list[str]:
        return [str(each["text"]) for each in self.comments(task)]

    def test_a_large_finding_with_a_demo_and_seams_is_filed_with_them_and_without_needs_triage(self):
        task = self.large_with(demo="A till total of 0 prints no receipt line.",
                               seams="The receipt printer, through its print call.")

        shown = self.shown(task)
        self.assertIn("## Demo\n\nA till total of 0 prints no receipt line.", shown["description"])
        self.assertIn("## Seams\n\nThe receipt printer, through its print call.", shown["description"])
        self.assertNotIn("needs-triage", shown.get("labels") or [])

    def test_a_large_finding_without_a_demo_or_seams_is_filed_labeled_needs_triage_with_no_stock_demo(self):
        task = self.large_with()

        shown = self.shown(task)
        self.assertIn("needs-triage", shown["labels"])
        self.assertNotIn("## Demo", shown["description"])
        self.assertNotIn("no longer has this problem", shown["description"])

    def test_a_large_finding_with_a_demo_but_no_seams_is_labeled_needs_triage(self):
        task = self.large_with(demo="A till total of 0 prints no receipt line.")

        self.assertIn("needs-triage", self.shown(task)["labels"])

    def test_a_large_findings_description_holds_no_file_path_and_a_found_at_comment_names_the_place(self):
        task = self.large_with()

        self.assertNotIn(BUILT_FILE, self.shown(task)["description"])
        self.assertIn(f"found at: {BUILT_FILE}:1", self.texts_of(task))
        self.assertEqual([], [text for text in self.texts_of(task) if text.startswith("research brief:")])

    def test_a_large_findings_note_that_names_its_file_is_filed_without_the_path_and_keeps_its_meaning(self):
        task = self.large_with(note=f"Move the rounding rule out of {BUILT_FILE}")

        description = self.shown(task)["description"]
        self.assertNotIn(BUILT_FILE, description)
        self.assertIn("Move the rounding rule out of the file the found-at comment names", description)

    def test_a_large_finding_is_filed_under_its_own_title_with_no_file_path(self):
        task = self.large_with(title="Allow a till to start on another bucket")

        self.assertEqual("Allow a till to start on another bucket", self.shown(task)["title"])

    def test_a_large_finding_whose_title_is_longer_than_the_title_limit_is_refused_and_nothing_is_filed(self):
        epic, printed = self.finish_epic_at_the_review()
        long_title = "Allow a till to start on another bucket when the first bucket is full and no one is waiting"
        self.write_lanes(printed, {"spec": [{**self.LARGE["spec"][0], "title": long_title}]})

        done = self.report_review(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn("finding 1 of the spec lane's report", done.stderr)
        self.assertIn("80", done.stderr)

    def test_a_large_finding_whose_title_is_a_fragment_or_a_noun_phrase_is_refused_and_nothing_is_filed(self):
        for title in ("The protocol driver that", "The protocol driver"):
            with self.subTest(title=title):
                epic, printed = self.finish_epic_at_the_review()
                self.write_lanes(printed, {"spec": [{**self.LARGE["spec"][0], "title": title}]})

                done = self.report_review(epic)

                self.assertEqual(1, done.returncode)
                self.assertIn("finding 1 of the spec lane's report", done.stderr)
                self.assertIn(title, done.stderr)
                self.assertIn("whole sentence", done.stderr)

    def test_a_large_finding_whose_title_names_its_file_is_refused(self):
        epic, printed = self.finish_epic_at_the_review()
        self.write_lanes(printed, {"spec": [{**self.LARGE["spec"][0], "title": f"Split the module in {BUILT_FILE}"}]})

        done = self.report_review(epic)

        self.assertEqual(1, done.returncode)
        self.assertIn(BUILT_FILE, done.stderr)

    def test_a_small_finding_with_a_long_title_that_names_its_file_is_not_refused(self):
        epic, printed = self.finish_epic_at_the_review()
        title = f"Echo in {BUILT_FILE} that repeats the line above it, which is a long way past the title limit"

        moved = self.reviewed(printed, {"comments": [finding(title, "small", "high")]})

        self.assertEqual([title], [each["title"] for each in self.fix_action_of(moved)["findings"]])

    def test_a_large_finding_that_names_no_file_gets_no_found_at_comment(self):
        task = self.large_with(file="")

        self.assertEqual([], [text for text in self.texts_of(task) if text.startswith("found at:")])

    def test_a_demo_that_is_not_text_counts_as_missing_and_the_report_is_not_refused(self):
        task = self.large_with(demo=5, seams=["x"])

        self.assertIn("needs-triage", self.shown(task)["labels"])

    def test_an_epic_whose_first_review_sizes_a_finding_large_goes_on_to_validation_after_the_fix(self):
        epic, printed = self.finish_epic_at_the_review()
        moved = self.reviewed(printed, {"comments": [finding("Echo", "small", "high")], **self.LARGE})
        [task] = moved["review"]["filed"]
        self.leave_in(Path(self.fix_action_of(moved)["worktree"]), BUILT_FILE, "total = 2\n")

        done = self.report_fix(epic)

        self.assertEqual(0, done.returncode, done.stderr)
        fixed = json.loads(done.stdout)
        self.assertEqual(FIX_SUBJECT, self.epic_log(epic)[0])
        self.assertEqual("pass", fixed["validation"]["result"])
        self.assertEqual([], fixed["actions"])
        self.assert_filed_outside(epic, task)
        self.assertEqual("open", self.shown(task)["status"])


class DesignFindingFilingTests(ReviewCase):
    @staticmethod
    def design_large(title: str) -> dict[str, list[dict]]:
        return {"design": [finding(title, "large", "medium")]}

    def open_design_findings(self) -> list[dict]:
        done = self.launch(test_scheduler.PLUGIN / "scripts" / "design_findings.py", "--open")
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def test_a_large_finding_of_the_design_lane_is_filed_as_a_design_finding_the_open_list_shows(self):
        epic, printed = self.finish_epic_at_the_review()

        moved = self.reviewed(printed, self.design_large("Till mixes pricing with printing"))

        [task] = moved["review"]["filed"]
        self.assertEqual((None, {("discovered-from", epic)}), (self.shown(task).get("parent"), self.links_of(task)))
        self.assertIn("design", self.shown(task)["labels"])
        self.assertEqual([(task, BUILT_FILE, 1)],
                         [(each["bead"], each["file"], each["sightings"]) for each in self.open_design_findings()
                          if each["bead"] == task])

    def test_a_large_finding_of_another_lane_is_not_a_design_finding(self):
        epic, printed = self.finish_epic_at_the_review()

        moved = self.reviewed(printed, {"spec": [finding("Unasked flag", "large", "high")]})

        [task] = moved["review"]["filed"]
        self.assertNotIn("design", self.shown(task).get("labels") or [])
        self.assertEqual([], [each for each in self.open_design_findings() if each["bead"] == task])


class LaterReviewTests(ReviewCase):
    def test_a_later_review_runs_only_the_diff_lanes_over_the_diff_since_the_last_review(self):
        epic, printed = self.finish_epic_at_the_review()
        first_head = self.review_actions_of(printed)[0]["head"]
        moved, task = self.red_validation(printed)

        second = self.next_pass_review(moved, task, "reader.txt")

        lanes = self.review_actions_of(second)
        self.assertEqual(DIFF_LANES, [each["lane"] for each in lanes])
        self.assertEqual([first_head] * 3, [each["base"] for each in lanes])
        self.assertEqual([["reader.txt"]] * 3, [each["files"] for each in lanes])

    def test_a_later_review_settles_on_the_reports_of_the_three_diff_lanes_and_validation_runs(self):
        epic, printed = self.finish_epic_at_the_review()
        moved, task = self.red_validation(printed)
        second = self.next_pass_review(moved, task, "reader.txt")

        again = self.reviewed(second, {})

        self.assertEqual("pass", again["validation"]["result"])
        self.assertIn("human", self.shown(epic)["labels"])

    def test_a_later_review_diff_holds_none_of_the_hunks_main_brought_in_by_a_merge(self):
        shared = "".join(f"line {number}\n" for number in range(1, 9))
        self.commit_in(self.repo, "shared.txt", shared)
        epic, printed = self.finish_epic_at_the_review()
        branch = self.metadata(epic)["factory.branch"]
        moved, task = self.red_validation(printed)
        [lap] = [each for each in moved["actions"] if each.get("task") == task]
        self.leave_in(Path(lap["worktree"]), "shared.txt", shared.replace("line 1\n", "the epic's line\n"))
        self.tidied(test_scheduler.SchedulerCase.build_done(self, epic, task))
        self.commit_in(self.repo, "shared.txt", shared.replace("line 8\n", "main's line\n"))
        self.merge_main_into(branch)

        lanes = self.review_actions_of(self.next_printed(epic))

        diff = test_validation.git(self.repo, "diff", lanes[0]["base"], lanes[0]["head"], "--", "shared.txt")
        changed = [each for each in diff.splitlines() if each[:1] in "+-" and each[:3] not in ("+++", "---")]
        self.assertEqual(["-line 1", "+the epic's line"], changed)

    def merge_main_into(self, branch: str) -> None:
        """Merges main into the epic branch in a throwaway worktree, as validation does."""
        scratch = Path(tempfile.mkdtemp())
        self.addCleanup(fixture.remove_tree_quietly, scratch)
        tree = scratch / "merge"
        test_validation.git(self.repo, "worktree", "add", "--quiet", "--detach", str(tree), branch)
        test_validation.git(tree, "merge", "--quiet", "--no-edit", "main")
        merged = test_validation.git(tree, "rev-parse", "HEAD")
        test_validation.git(self.repo, "worktree", "remove", "--force", str(tree))
        test_validation.git(self.repo, "update-ref", f"refs/heads/{branch}", merged)


class PassCapTests(ReviewCase):
    def three_passes_each_with_a_red_validation(self) -> tuple[str, dict]:
        epic, printed = self.finish_epic_at_the_review()
        for number in range(2):
            moved, task = self.red_validation(printed)
            printed = self.next_pass_review(moved, task, f"pass-{number}.txt")
        moved, _ = self.red_validation(printed)
        return epic, moved

    def test_the_fourth_pass_parks_the_epic_with_a_question_and_opens_no_lap(self):
        epic, moved = self.three_passes_each_with_a_red_validation()

        self.assertEqual([], self.lap_actions(moved))
        self.assertIn("human", self.shown(epic)["labels"])
        self.assertTrue(any(text.startswith("Question: ") and "3 passes" in text for text in self.texts(epic)))
        self.assertNotIn("gate.state", self.metadata(epic))

    def test_the_pass_cap_question_opens_with_one_sentence_and_every_option_says_what_happens_next(self):
        epic, _ = self.three_passes_each_with_a_red_validation()

        [comment] = [text for text in self.texts(epic) if text.startswith("Question: ")]

        self.assertEqual(f"Question: Should {epic} run a pass past the pass cap?", comment.split("\n\n")[0])
        option_lines = [line for line in comment.splitlines() if line.startswith("- ")]
        self.assertEqual(2, len(option_lines))
        for line in option_lines:
            self.assertRegex(line, r"^- .+ \(\d+%\): .+\.$")
        metadata = self.metadata(epic)
        self.assertEqual("Run another pass", metadata["question.recommended"])
        self.assertEqual(f"Should {epic} run a pass past the pass cap?", metadata["question.sentence"])
        self.assertEqual(["Run another pass", "Land what the epic holds"],
                         [option["name"] for option in json.loads(metadata["question.options"])])

    def test_taking_the_human_label_off_runs_the_fourth_pass(self):
        epic, moved = self.three_passes_each_with_a_red_validation()
        task = moved["validation"]["filed"]

        fixture.run([self.bd, "label", "remove", epic, "human"], self.repo)
        again = self.next_printed(epic)

        self.assertEqual([task], [each["task"] for each in self.lap_actions(again)])
        self.assertNotIn("human", self.shown(epic).get("labels") or [])


class EndOfPassTests(ReviewCase):
    def test_a_reviewed_pass_that_ends_in_a_red_validation_is_counted_once_and_starts_the_next_pass_over(self):
        epic, printed = self.finish_epic_at_the_review()
        self.assertEqual("done", self.metadata(epic)["tidy.state"])
        self.queue_validation_exit_codes(epic, 1)

        moved = self.reviewed(printed, {})

        self.assertEqual("fail", moved["validation"]["result"])
        metadata = self.metadata(epic)
        self.assertEqual("1", str(metadata["review.passes"]))
        for key in ("tidy.state", "cleanup.state", "review.reviewed"):
            self.assertNotIn(key, metadata)

    def test_a_reviewed_pass_that_reaches_the_gate_is_counted_once_and_leaves_no_review_flag(self):
        epic, printed = self.finish_epic_at_the_review()

        moved = self.reviewed(printed, {})

        self.assertEqual("pass", moved["validation"]["result"])
        metadata = self.metadata(epic)
        self.assertEqual("1", str(metadata["review.passes"]))
        self.assertNotIn("review.reviewed", metadata)
        self.assertEqual("done", metadata["tidy.state"])


class PassCapWithoutReviewTests(ReviewCase):
    def merge_the_open_task(self, epic: str, printed: dict, removed: str) -> dict:
        """Merges the one task the moves open, which only deletes a file, so no file is left for a review to read."""
        [lap] = [each for each in printed["actions"] if each["action"] == "build"]
        (Path(lap["worktree"]) / removed).unlink()
        return self.tidied(test_scheduler.SchedulerCase.build_done(self, epic, lap["task"]))

    def test_an_epic_with_no_reviewable_file_and_a_red_validation_parks_at_the_third_pass(self):
        for name in ("one.txt", "two.txt", "three.txt"):
            self.commit_in(self.repo, name, "old\n")
        epic = self.new_epic()
        task = self.new_task_under(epic)
        self.hand_off(epic, {task: "till"})
        self.queue_validation_exit_codes(epic, 1, 1, 1, 1)
        printed = self.next_printed(epic)
        for name in ("one.txt", "two.txt"):
            printed = self.merge_the_open_task(epic, printed, name)
            self.assertNotIn("human", self.shown(epic).get("labels") or [])

        printed = self.merge_the_open_task(epic, printed, "three.txt")

        self.assertEqual([], self.lap_actions(printed))
        self.assertIn("human", self.shown(epic)["labels"])
        self.assertTrue(any(text.startswith("Question: ") and "3 passes" in text for text in self.texts(epic)))

    def test_a_pass_with_no_reviewable_file_that_reaches_the_gate_is_counted(self):
        self.commit_in(self.repo, "gone.txt", "old\n")
        epic = self.new_epic()
        task = self.new_task_under(epic)
        self.hand_off(epic, {task: "till"})

        printed = self.merge_the_open_task(epic, self.next_printed(epic), "gone.txt")

        self.assertEqual("pass", printed["validation"]["result"])
        self.assertEqual("1", str(self.metadata(epic)["review.passes"]))


if __name__ == "__main__":
    unittest.main()
