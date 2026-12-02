"""The report of a build whose task needs no change.

The scheduler imports it; no command line runs it. A build that finds nothing to change ends with the outcome
`no change` and writes `no-change.json` in the lap's scratch folder, a JSON object with a `reason`. The reason becomes
the close reason of the task.
"""
from __future__ import annotations

from pathlib import Path

import report_text

NO_CHANGE_REPORT = "no-change.json"


class NoChangeError(Exception):
    """A reason the report cannot be used, worded for the worker that writes the next one."""


def read_reason(scratch: Path) -> str:
    """The reason the worker gave; raises NoChangeError when the report is missing or unusable."""
    path = scratch / NO_CHANGE_REPORT
    report = report_text.parsed_report(path, f"the no change report {path}", NoChangeError)
    if not isinstance(report, dict):
        raise NoChangeError(f"the no change report {path} must be a JSON object")
    reason = report.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise NoChangeError(f"the no change report {path} must give a reason, a non-empty string")
    return reason.strip()
