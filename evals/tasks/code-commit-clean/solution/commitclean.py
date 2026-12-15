"""Clean a model reply into a commit message.

Order: strip outer code fences, strip one layer of wrapping quotes,
cut everything before the first Conventional Commits subject that
stands at the start of its line (or right after an introduction ending
in : ! ? " en-dash -), repeat the fence/quote strip, drop a leftover
closing quote whose opener was cut away with the preamble, then trim.
The body after the subject is kept exactly as written.
"""
import re

_TYPES = ["feat", "fix", "chore", "docs", "style", "refactor", "perf", "test", "build", "ci", "revert"]
_ANYWHERE = re.compile(r"(" + "|".join(_TYPES) + r")(\([^)\n]*\))?!?:\s")
_QUOTE_PAIRS = [('"', '"'), ("'", "'"), ("\u201c", "\u201d"), ("\u00ab", "\u00bb")]


def _strip_outer_fences(text):
    out = text
    while True:
        trimmed = out.strip()
        lines = trimmed.splitlines()
        if len(lines) >= 2 and lines[0].strip().startswith("```") and lines[-1].strip() == "```":
            out = "\n".join(lines[1:-1])
            continue
        if len(lines) >= 1 and lines[0].strip().startswith("```"):
            out = "\n".join(lines[1:])
            continue
        if len(lines) >= 2 and lines[-1].strip() == "```":
            out = "\n".join(lines[:-1])
            continue
        return trimmed


def _strip_outer_quotes(text):
    trimmed = text.strip()
    if len(trimmed) < 2:
        return trimmed
    for open_q, close_q in _QUOTE_PAIRS:
        if trimmed.startswith(open_q) and trimmed.endswith(close_q):
            return trimmed[len(open_q):len(trimmed) - len(close_q)].strip()
    return trimmed


def _conventional_start(text):
    for match in _ANYWHERE.finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        before = text[line_start:match.start()]
        if re.fullmatch(r'["\'\u201c\u00ab*\s]*', before) or re.search(r'[:!?\u2013-]\s*$', before):
            trimmed_before = before.rstrip()
            last = trimmed_before[-1] if trimmed_before else ""
            open_quote = last if any(last == o for o, _ in _QUOTE_PAIRS) else None
            return match.start(), open_quote
    return len(text), None


def clean_commit_message(raw):
    """Return the commit message hidden in a model reply."""
    if not isinstance(raw, str):
        return ""
    text = _strip_outer_quotes(_strip_outer_fences(raw))
    start, open_quote = _conventional_start(text)
    if start < len(text):
        text = text[start:]
    text = _strip_outer_quotes(_strip_outer_fences(text))
    if open_quote:
        pair = next((p for p in _QUOTE_PAIRS if p[0] == open_quote), None)
        if pair and text.endswith(pair[1]):
            text = text[:-len(pair[1])].rstrip()
    return text.strip()
