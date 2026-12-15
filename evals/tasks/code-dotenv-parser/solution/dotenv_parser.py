"""Parse .env file content into a dict of strings.

Rules: blank lines and #-comment lines are skipped; the name is the
text before the first "=", trimmed, with an optional "export " prefix
dropped; lines without "=" or with an empty name are ignored; a "#"
inside a value is data; one layer of matching surrounding quotes is
removed from values; the last duplicate name wins; LF, CRLF and CR line
endings and a leading BOM are accepted. No escape processing.
"""


def parse_dotenv(text):
    """Return the name -> value mapping described by `text`."""
    if text.startswith("\ufeff"):
        text = text[1:]
    result = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        name, _, value = line.partition("=")
        name = name.strip()
        if name.startswith("export "):
            name = name[len("export "):].strip()
        if not name:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        result[name] = value
    return result
