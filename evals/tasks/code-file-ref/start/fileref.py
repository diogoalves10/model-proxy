"""Parse a file reference like "@src/a.py#L10-20" into path and lines."""


def parse_file_ref(raw):
    """Return {"path": ..., "start_line": ..., "end_line": ...} for `raw`."""
    raise NotImplementedError
