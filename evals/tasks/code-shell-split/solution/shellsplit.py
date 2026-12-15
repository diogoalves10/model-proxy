"""Split one shell-like line into command segments.

Segments are separated by &&, ||, |, ; and &, with or without
surrounding whitespace. Single and double quotes group text into the
current word (quote characters removed; an empty quoted span still
starts a word). Operators inside quotes are data. An unclosed quote
makes the whole line unparseable (None). Empty segments (from leading,
doubled or trailing operators) are dropped. Each segment reports the
separator that follows it (None for the last) and whether it is piped
(preceded by |). No escape processing: backslash is an ordinary
character.
"""


def split_commands(line):
    """Return [{"words": [...], "separator": ..., "piped": ...}] or None."""
    segments = []
    words = []
    word = None  # None means "no word started"; "" is a started empty word
    quote = None
    sep_before = None

    def flush_word():
        nonlocal word
        if word is not None:
            words.append(word)
            word = None

    def flush_segment(sep):
        nonlocal words, sep_before
        flush_word()
        if words:
            segments.append({"words": list(words), "separator": sep, "piped": sep_before == "|"})
        words = []
        sep_before = sep

    i = 0
    while i < len(line):
        ch = line[i]
        if quote is not None:
            if ch == quote:
                quote = None
            else:
                word = (word or "") + ch
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            if word is None:
                word = ""
            i += 1
            continue
        two = line[i:i + 2]
        if two in ("&&", "||"):
            flush_segment(two)
            i += 2
            continue
        if ch in "|;&":
            flush_segment(ch)
            i += 1
            continue
        if ch in " \t":
            flush_word()
            i += 1
            continue
        word = (word or "") + ch
        i += 1
    if quote is not None:
        return None
    flush_segment(None)
    return segments
