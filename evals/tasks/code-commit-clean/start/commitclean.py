"""Clean a model reply into a commit message."""
import re

_TYPES = ["feat", "fix", "chore", "docs", "style", "refactor", "perf", "test", "build", "ci", "revert"]
_ANYWHERE = re.compile(r"(" + "|".join(_TYPES) + r")(\([^)\n]*\))?!?:\s")
_QUOTE_PAIRS = [('"', '"'), ("'", "'"), ("\u201c", "\u201d"), ("\u00ab", "\u00bb")]


def _strip_outer_fences(text):
    trimmed = text.strip()
    lines = trimmed.splitlines()
    if len(lines) >= 2 and lines[0].strip().startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1])
    return trimmed


def _strip_outer_quotes(text):
    trimmed = text.strip()
    if len(trimmed) < 2:
        return trimmed
    for open_q, close_q in _QUOTE_PAIRS:
        if trimmed.startswith(open_q) and trimmed.endswith(close_q):
            return trimmed[len(open_q):len(trimmed) - len(close_q)].strip()
    return trimmed


def clean_commit_message(raw):
    """Return the commit message hidden in a model reply."""
    if not isinstance(raw, str):
        return ""
    text = _strip_outer_quotes(_strip_outer_fences(raw))
    match = _ANYWHERE.search(text)
    if match:
        text = text[match.start():]
    text = _strip_outer_quotes(_strip_outer_fences(text))
    return text.strip().splitlines()[0] if text.strip() else ""
