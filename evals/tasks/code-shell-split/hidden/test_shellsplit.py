"""Hidden tests for the shell splitter: one method per rule."""
import unittest

from shellsplit import split_commands


def seg(words, separator=None, piped=False):
    return {"words": words, "separator": separator, "piped": piped}


class TestWordsAndQuotes(unittest.TestCase):
    def test_whitespace_separates_words(self):
        self.assertEqual(split_commands("echo hello world"), [seg(["echo", "hello", "world"])])
        self.assertEqual(split_commands("a\tb"), [seg(["a", "b"])])

    def test_double_quotes_group_words(self):
        self.assertEqual(split_commands('echo "hello world"'), [seg(["echo", "hello world"])])

    def test_single_quotes_group_words(self):
        self.assertEqual(split_commands("echo 'a b'"), [seg(["echo", "a b"])])

    def test_quoted_span_joins_adjacent_text(self):
        self.assertEqual(split_commands('a"b c"d'), [seg(["ab cd"])])

    def test_empty_quoted_span_starts_a_word(self):
        self.assertEqual(split_commands('echo ""'), [seg(["echo", ""])])
        self.assertEqual(split_commands("echo ''"), [seg(["echo", ""])])
        self.assertEqual(split_commands('""'), [seg([""])])

    def test_unclosed_quote_returns_none(self):
        self.assertIsNone(split_commands('echo "open'))
        self.assertIsNone(split_commands("echo 'open"))

    def test_operators_inside_quotes_are_data(self):
        self.assertEqual(split_commands('echo "a|b"'), [seg(["echo", "a|b"])])
        self.assertEqual(split_commands("echo 'a&&b'"), [seg(["echo", "a&&b"])])


class TestSeparators(unittest.TestCase):
    def test_separator_kinds_with_or_without_whitespace(self):
        self.assertEqual(split_commands("a && b"), [seg(["a"], "&&"), seg(["b"])])
        self.assertEqual(split_commands("a || b"), [seg(["a"], "||"), seg(["b"])])
        self.assertEqual(split_commands("a | b"), [seg(["a"], "|"), seg(["b"], None, True)])
        self.assertEqual(split_commands("a; b"), [seg(["a"], ";"), seg(["b"])])
        self.assertEqual(split_commands("a & b"), [seg(["a"], "&"), seg(["b"])])
        self.assertEqual(split_commands("a&&b"), [seg(["a"], "&&"), seg(["b"])])
        self.assertEqual(split_commands("a|b"), [seg(["a"], "|"), seg(["b"], None, True)])
        self.assertEqual(split_commands("a;b"), [seg(["a"], ";"), seg(["b"])])
        self.assertEqual(split_commands("a&b"), [seg(["a"], "&"), seg(["b"])])
        self.assertEqual(split_commands("a||b"), [seg(["a"], "||"), seg(["b"])])

    def test_piped_follows_preceding_separator(self):
        self.assertEqual(
            split_commands("a && b | c ; d"),
            [seg(["a"], "&&"), seg(["b"], "|"), seg(["c"], ";", True), seg(["d"])],
        )
        self.assertEqual(
            split_commands("a | b && c"),
            [seg(["a"], "|"), seg(["b"], "&&", True), seg(["c"])],
        )


class TestEmptySegments(unittest.TestCase):
    def test_empty_line_gives_no_segments(self):
        self.assertEqual(split_commands(""), [])
        self.assertEqual(split_commands("   "), [])

    def test_empty_segments_are_dropped(self):
        self.assertEqual(split_commands("&& b"), [seg(["b"])])
        self.assertEqual(split_commands("a &&"), [seg(["a"], "&&")])
        self.assertEqual(split_commands("a && && b"), [seg(["a"], "&&"), seg(["b"])])
        self.assertEqual(split_commands("&&"), [])
        self.assertEqual(split_commands("|"), [])

    def test_dropped_segment_still_sets_next_piped(self):
        # b follows && (the empty segment between | and && is dropped):
        # b is not piped. In the mirror image b follows | : piped.
        self.assertEqual(split_commands("a | && b"),
                         [seg(["a"], "|"), seg(["b"])])
        self.assertEqual(split_commands("a && | b"),
                         [seg(["a"], "&&"), seg(["b"], None, True)])


class TestOrdinaryCharacters(unittest.TestCase):
    def test_backslash_is_ordinary(self):
        self.assertEqual(split_commands(r"echo a\b"), [seg(["echo", r"a\b"])])

    def test_redirection_and_dollar_are_ordinary(self):
        self.assertEqual(split_commands("echo hi > out.txt"),
                         [seg(["echo", "hi", ">", "out.txt"])])
        self.assertEqual(split_commands("echo $HOME $(x)"), [seg(["echo", "$HOME", "$(x)"])])


if __name__ == "__main__":
    unittest.main()
