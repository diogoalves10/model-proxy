"""Split one shell-like line into command segments."""


def split_commands(line):
    """Return [{"words": [...], "separator": ..., "piped": ...}] or None."""
    segments = []
    words = []
    word = ""
    quote = None
    i = 0
    sep_before = None

    def flush_word():
        nonlocal word
        if word:
            words.append(word)
            word = ""

    def flush_segment(sep):
        nonlocal words, sep_before
        flush_word()
        if words:
            segments.append({"words": words, "separator": sep, "piped": sep_before == "|"})
        words = []
        sep_before = sep

    while i < len(line):
        ch = line[i]
        if quote is not None and ch != quote:
            if ch in "|;&":
                flush_segment(ch)
                i += 1
                continue
            word += ch
            i += 1
            continue
        if quote is not None:
            quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch in "|;&":
            flush_segment(ch)
            i += 1
            continue
        if ch in " \t":
            flush_word()
            i += 1
            continue
        word += ch
        i += 1
    if quote is not None:
        return None
    flush_segment(None)
    return segments
