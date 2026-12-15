"""Pure parsing helpers for model answers (no I/O, no third-party imports).

Code blocks (CommonMark-style):
- A fence starts at the beginning of a line with up to 3 leading spaces.
- The fence char is '`' or '~', repeated 3+ times. The rest of the line is
  the info string; the language tag is its first whitespace-separated word,
  lowercased (empty for untagged).
- A block is closed by a line with up to 3 leading spaces containing at
  least as many of the same fence char (and nothing else after optional
  trailing spaces). A shorter closing fence does not close the block.
- A backtick fence's info string must not contain a backtick (CommonMark);
  such lines are not fences at all.
- CRLF (and a lone trailing CR) line endings are accepted.
- A fence opened and never closed is "unclosed" (truncated answer).

parse_code_answer policy:
- Candidates are blocks tagged python/py (first priority) or untagged.
  Any other language tag is ignored.
- An unclosed candidate block (python/py or untagged) makes the answer
  truncated: (None, "unclosed_code_block"), even if a closed candidate
  also exists. An unclosed block in another language is ignored, since
  the model may merely be quoting something.
- If only non-candidate blocks exist (e.g. only ```js), the result is
  (None, "no_code_block"), the same as no block at all.
- Among closed candidates at the top priority level, the longest wins;
  ties go to the first occurrence.
"""
from __future__ import annotations

import json
import re
import typing

__all__ = [
    "CodeBlock",
    "extract_code_blocks",
    "parse_code_answer",
    "extract_json_object",
]

# Up to 3 spaces, then 3+ backticks or tildes, then the info string.
_FENCE_START_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
# Closing fence: up to 3 spaces, fence chars, only spaces after.
_FENCE_END_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")


class CodeBlock(typing.NamedTuple):
    """One fenced block. ``closed`` is False when the EOF was reached."""

    lang: str  # lowercased language tag, "" when untagged
    code: str  # content lines, joined with "\n" (one trailing "\n" if non-empty)
    closed: bool


def _coerce_text(text) -> str:
    if isinstance(text, str):
        return text
    if isinstance(text, (bytes, bytearray)):
        return bytes(text).decode("utf-8", errors="replace")
    if text is None:
        return ""
    return str(text)


def _lines(text: str) -> list[str]:
    """Split on LF, stripping one trailing CR from each line (CRLF-safe)."""
    out: list[str] = []
    for line in text.split("\n"):
        if line.endswith("\r"):
            line = line[:-1]
        out.append(line)
    return out


def extract_code_blocks(text: str) -> list[CodeBlock]:
    """Return all fenced blocks in ``text`` in order of appearance."""
    text = _coerce_text(text)
    blocks: list[CodeBlock] = []
    lines = _lines(text)
    i = 0
    n = len(lines)
    while i < n:
        m = _FENCE_START_RE.match(lines[i])
        if m is None:
            i += 1
            continue
        fence = m.group(2)
        info = m.group(3)
        char = fence[0]
        length = len(fence)
        # CommonMark: backtick fence info strings may not contain backticks.
        if char == "`" and "`" in info:
            i += 1
            continue
        words = info.strip().split()
        lang = words[0].lower() if words else ""
        body: list[str] = []
        closed = False
        j = i + 1
        while j < n:
            em = _FENCE_END_RE.match(lines[j])
            if (
                em is not None
                and em.group(1)[0] == char
                and len(em.group(1)) >= length
            ):
                closed = True
                break
            body.append(lines[j])
            j += 1
        code = "\n".join(body)
        if body:
            code += "\n"
        blocks.append(CodeBlock(lang=lang, code=code, closed=closed))
        i = j + 1 if closed else n
    return blocks


_PYTHON_TAGS = frozenset({"python", "py"})


def parse_code_answer(text: str) -> tuple[str | None, str | None]:
    """Pick the model's code answer.

    Returns (code, None) on success or (None, reason) where reason is
    "no_code_block" or "unclosed_code_block". See module docstring for
    the exact policy.
    """
    blocks = extract_code_blocks(text)

    def is_candidate(b: CodeBlock) -> bool:
        return b.lang == "" or b.lang in _PYTHON_TAGS

    # An unclosed candidate means the answer was cut off mid-block.
    if any(is_candidate(b) and not b.closed for b in blocks):
        return None, "unclosed_code_block"

    closed_candidates = [b for b in blocks if is_candidate(b) and b.closed]
    if not closed_candidates:
        return None, "no_code_block"

    python_blocks = [b for b in closed_candidates if b.lang in _PYTHON_TAGS]
    pool = python_blocks if python_blocks else closed_candidates
    # Longest wins; max keeps the first occurrence on ties.
    best = max(pool, key=lambda b: len(b.code))
    return best.code, None


def _try_parse_object(text: str) -> dict | None:
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if isinstance(value, dict):
        return value
    return None


_MAX_CANDIDATES = 2000


def _balanced_objects(text: str) -> typing.Iterator[dict]:
    """Yield dicts parsed at each ``{`` with ``json.JSONDecoder.raw_decode``.

    Scanning every position naively is quadratic on hostile input (a
    long run of ``{``), so: try ``raw_decode`` at each ``{``; when an
    object parses, yield it and skip past its end; recursion errors and
    parse failures just move one character. At most 2000 candidates
    are tried, which bounds the work on any input.
    """
    decoder = json.JSONDecoder()
    n = len(text)
    i = 0
    candidates = 0
    while i < n and candidates < _MAX_CANDIDATES:
        if text[i] != "{":
            i += 1
            continue
        candidates += 1
        try:
            obj, end = decoder.raw_decode(text[i:])
        except (ValueError, RecursionError):
            i += 1
            continue
        if isinstance(obj, dict):
            yield obj
            i += end
        else:
            i += 1


def extract_json_object(text: str) -> dict | None:
    """Extract a JSON object from model text, or None.

    Order: (1) first fenced json block that parses as an object,
    (2) the whole text stripped if it parses as an object,
    (3) the first balanced {...} span that parses as an object.
    """
    text = _coerce_text(text)
    for block in extract_code_blocks(text):
        if block.lang == "json":
            parsed = _try_parse_object(block.code.strip())
            if parsed is not None:
                return parsed
    parsed = _try_parse_object(text.strip())
    if parsed is not None:
        return parsed
    for obj in _balanced_objects(text):
        return obj
    return None
