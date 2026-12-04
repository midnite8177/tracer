"""The text of a stage's report and of what it writes to bd: the JSON file a worker writes, the fields of one finding, a
title cut to length, and the tail of a command's output."""
from __future__ import annotations

import json
from pathlib import Path

TITLE_LIMIT = 80
ELLIPSES = ("...", "…")
OPENING_MARKS = (",", ";", ":", "-", "(", "–", "—")
WORDS_NO_SENTENCE_ENDS_ON = frozenset((
    "a", "an", "the", "that", "which", "who", "whom", "whose",
    "of", "to", "in", "on", "at", "by", "for", "from", "with", "without", "into", "onto",
    "between", "through", "during", "before", "after", "than", "as", "per", "via",
    "and", "or", "but", "nor", "if", "when", "while", "where", "because", "since", "unless", "until", "although",
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had", "will", "would", "should", "can", "could",
    "may", "might", "must", "its", "their", "his", "our", "your"))
DETERMINERS = frozenset((
    "a", "an", "the", "this", "that", "these", "those", "each", "every", "some", "any", "no", "its", "their", "his",
    "her", "our", "your", "my"))
IRREGULAR_VERBS = frozenset((
    "is", "are", "was", "were", "be", "been", "do", "did", "can", "cannot", "could", "may", "might", "must", "shall",
    "should", "will", "would", "ran", "read", "wrote", "took", "made", "left", "sent", "got", "gave", "broke", "kept",
    "held", "found", "built", "put", "set", "let", "cut", "hit", "lost", "met", "paid", "said", "saw", "knew", "came",
    "went", "began", "chose", "drew", "fell", "grew", "stood", "told"))
VERB_ENDINGS = ("s", "ed", "ing")
OUTPUT_TAIL_LINES = 40
TEXT_FIELDS = ("file", "title", "note")
LEAST_LINE = 1
NO_LINE = 0


class ReportError(Exception):
    """A finding in a report that lacks a field or holds one of the wrong shape, worded for the worker that writes the
    next report."""


def tail_of(output: str) -> str:
    """The last lines of a command's output, which is where a failure says what went wrong."""
    return "\n".join(output.strip().splitlines()[-OUTPUT_TAIL_LINES:])


def shortened_title(text: str) -> str:
    """The text cut to TITLE_LIMIT characters, with an ellipsis where it was cut."""
    return text if len(text) <= TITLE_LIMIT else f"{text[:TITLE_LIMIT - 3].rstrip()}..."


def has_a_verb(words: list[str]) -> bool:
    """Whether any word looks like a verb: an auxiliary or an irregular verb from a short list, or a word that ends as
    a verb does in the present tense, the past tense or the participle."""
    return any(word in IRREGULAR_VERBS or word.endswith(VERB_ENDINGS) for word in words)


def is_fragment(text: str) -> bool:
    """Whether the text is no whole sentence: it ends in an ellipsis or in a mark that opens a clause, its last word is
    one that a sentence never ends on, such as an article, a preposition, a conjunction or a relative pronoun, or it
    opens with a determiner and holds no verb, as a noun phrase does. A title cut to length, one a worker left
    unfinished, and one a worker wrote as a name all read this way."""
    trimmed = text.strip()
    if trimmed.endswith(ELLIPSES) or trimmed.endswith(OPENING_MARKS):
        return True
    words = [word.lower().strip("\"'()") for word in trimmed.rstrip(".!?").split()]
    if not words:
        return False
    return words[-1] in WORDS_NO_SENTENCE_ENDS_ON or (words[0] in DETERMINERS and not has_a_verb(words[1:]))


def optional_text(value: object) -> str | None:
    """The trimmed text of an optional field of a finding, or None when the field is absent, blank or not text. A
    report is never refused for such a field, so a value of the wrong shape counts as absent."""
    return (value.strip() or None) if isinstance(value, str) else None


def listed_report(path: Path, what: str, error: type[Exception]) -> list:
    """The JSON list in the report file. A file that is missing or is not JSON, or JSON that is not a list, raises the
    caller's error, worded around `what`, the words that name the report."""
    try:
        listed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as cause:
        raise error(f"{what} is missing or is not JSON ({cause}), so nothing was written") from cause
    if not isinstance(listed, list):
        raise error(f"{what} is not a JSON list, so nothing was written")
    return listed


def parsed_report(path: Path, what: str, error: type[Exception]) -> object:
    """The JSON value in the report file. A file that cannot be read, or is not JSON, raises the caller's error, worded
    around `what`, the words that name the report."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as cause:
        raise error(f"{what} cannot be read: {cause}") from cause
    except ValueError as cause:
        raise error(f"{what} is not JSON: {cause}") from cause


EPIC_AS_A_WHOLE = "the epic as a whole"


def place_of(file: str | None, line: int | None) -> str:
    """The place a finding names: the file, and the line after a colon when it has one, or the epic as a whole for a
    finding tied to no file."""
    if file is None:
        return EPIC_AS_A_WHOLE
    return file if line is None else f"{file}:{line}"


def line_and_note(value: object, note: str) -> tuple[int | None, str]:
    """The line a finding names, and its note, which says so when the line was dropped.

    A line that is absent, null or 0 is a finding tied to no line, such as one about a commit subject; the note stays
    as it was. Any other value that is no whole number from LEAST_LINE is dropped, and a sentence is added to the note.
    """
    whole = isinstance(value, int) and not isinstance(value, bool)
    if value is None or (whole and value == NO_LINE):
        return None, note
    if whole and value >= LEAST_LINE:
        return value, note
    return None, (f"{note} (The report gave the line {value!r}, which is no line number from {LEAST_LINE}, so the "
                  "finding has no line.)")


def located_texts(value: object, where: str, shape: str, file_needed: bool) -> tuple[dict[str, str], int | None]:
    """The file, title and note, trimmed, and the line of one finding in a report; the line is None for a finding tied
    to no line.

    `where` names the finding in a refusal, and `shape` lists the fields its object must hold. A finding that lacks
    a title or note raises ReportError. So does one that lacks a file when `file_needed`; otherwise a finding with no
    file, such as one about commit subjects, has no "file" in the texts.
    """
    if not isinstance(value, dict):
        raise ReportError(f"{where} must be an object with {shape}")
    texts = {}
    for field in TEXT_FIELDS:
        text = value.get(field)
        if field == "file" and not file_needed and (text is None or (isinstance(text, str) and not text.strip())):
            continue
        if not isinstance(text, str) or not text.strip():
            raise ReportError(f"{where} must name its {field}")
        texts[field] = text.strip()
    line, texts["note"] = line_and_note(value.get("line"), texts["note"])
    return texts, line
