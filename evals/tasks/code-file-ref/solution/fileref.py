"""Parse a file reference like "@src/a.py#L10-20" into path and lines.

Forms: "@path", "path#L10", "path#L10-20" (anything after the digits
is ignored), and the compiler style "path:10", "path:10-20" with an
optional ":column" suffix that is ignored. The "#L" form wins over
the colon form; URLs ("://") never use the colon form. A one-character
prefix before the colon (a Windows drive) is never a line. Reversed
ranges are returned as written.
"""
import re

_FRAGMENT = re.compile(r"^(.*?)#L(\d+)?(?:-(\d+))?")
_COLON = re.compile(r"^(.+?):(\d+)(?:-(\d+))?(?::\d+)?$")


def parse_file_ref(raw):
    """Return {"path": ..., "start_line": ..., "end_line": ...} for `raw`."""
    text = raw.strip()
    if text.startswith("@"):
        text = text[1:]
    frag = _FRAGMENT.match(text)
    if frag and "#L" in text:
        result = {"path": frag.group(1)}
        if frag.group(2) is not None:
            result["start_line"] = int(frag.group(2))
            if frag.group(3) is not None:
                result["end_line"] = int(frag.group(3))
        return result
    if "://" not in text:
        colon = _COLON.match(text)
        if colon and len(colon.group(1)) > 1:
            result = {"path": colon.group(1), "start_line": int(colon.group(2))}
            if colon.group(3) is not None:
                result["end_line"] = int(colon.group(3))
            return result
    return {"path": text}
