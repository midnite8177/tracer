"""Finds the notes in an epic that ask for a command after a task or the epic lands.

The factory runs no command outside its stages, so a note such as "run the soak harness after this task lands" goes
unanswered. Handoff names each such note, so that the human runs the command or drops the note.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from epic_reader import Epic

WHAT_HAPPENS = ("the factory will not run it, because it runs no command after a task or the epic lands. "
                "Run the command yourself once the work lands, or take the note out")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
HEADING = re.compile(r"\s*#{1,6}\s")
BLOCK_START = re.compile(rf"{HEADING.pattern}|\s*(?:[-*+]\s|\d+[.)]\s|>|```|\|)")
AFTER_LANDING = re.compile(r"\b(?:after|once|when|whenever|as soon as)\b[^.!?\n]{0,60}?\b(?:lands?|landed|landing|"
                           r"merges?|merged|merging)\b", re.IGNORECASE)
ASKS_FOR_A_COMMAND = re.compile(r"\b(?:run|execute|invoke)\b", re.IGNORECASE)
FORBIDS = re.compile(r"\b(?:do not|don't|never|no need to)\b", re.IGNORECASE)


@dataclass(frozen=True)
class UnrunNote:
    """One sentence that asks for a command after landing, with the bead that holds it."""
    source: str
    note: str

    def fields(self) -> dict:
        return {"source": self.source, "note": self.note, "what_happens": WHAT_HAPPENS}


def blocks_of(text: str) -> list[str]:
    """The text's paragraphs, list items, headings and table rows, each on one line: a line that continues the one
    before it joins it, so a sentence that wraps stays whole."""
    blocks: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if not line.strip() or BLOCK_START.match(line):
            blocks.append(" ".join(current))
            current = []
        if HEADING.match(line):
            blocks.append(line.strip())
        elif line.strip():
            current.append(line.strip())
    blocks.append(" ".join(current))
    return [block for block in blocks if block]


def sentences_of(text: str) -> list[str]:
    return [sentence.strip() for block in blocks_of(text) for sentence in SENTENCE_END.split(block)
            if sentence.strip()]


def asks_for_a_command_after_landing(sentence: str) -> bool:
    return (AFTER_LANDING.search(sentence) is not None and ASKS_FOR_A_COMMAND.search(sentence) is not None
            and FORBIDS.search(sentence) is None)


def notes_of(epic: Epic) -> list[UnrunNote]:
    """Each sentence of the epic's description and of its open tasks' descriptions that asks for a command after a
    task or the epic lands."""
    held = [(epic.id, str(epic.shown.get("description") or "")),
            *((task.id, task.description) for task in epic.tasks)]
    return [UnrunNote(source, sentence) for source, text in held for sentence in sentences_of(text)
            if asks_for_a_command_after_landing(sentence)]
