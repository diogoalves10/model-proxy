"""Hidden tests for the dotenv parser task: one method per rule."""
import unittest

from dotenv_parser import parse_dotenv


class TestDotenvParser(unittest.TestCase):
    def test_basic_lines_parsed(self):
        self.assertEqual(parse_dotenv("A=1\nB=two\n"), {"A": "1", "B": "two"})
        self.assertEqual(parse_dotenv(""), {})

    def test_blank_and_comment_lines_ignored(self):
        text = "# heading\n\nA=1\n   # indented comment\nB=2\n"
        self.assertEqual(parse_dotenv(text), {"A": "1", "B": "2"})
        self.assertEqual(parse_dotenv("\n\n# only comments\n"), {})

    def test_lines_without_name_or_equals_ignored(self):
        self.assertEqual(parse_dotenv("just words\nA=1\nno equals here"), {"A": "1"})
        self.assertEqual(parse_dotenv("=value\nA=1"), {"A": "1"})
        self.assertEqual(parse_dotenv("   =value"), {})

    def test_first_equals_splits_name_and_value(self):
        self.assertEqual(parse_dotenv("A=b=c=d"), {"A": "b=c=d"})

    def test_name_and_value_trimmed(self):
        self.assertEqual(parse_dotenv("  A  =  spaced value  "), {"A": "spaced value"})
        self.assertEqual(parse_dotenv("A=\nB= \n"), {"A": "", "B": ""})

    def test_last_duplicate_wins(self):
        self.assertEqual(parse_dotenv("A=1\nA=2\nA=3"), {"A": "3"})

    def test_name_case_preserved(self):
        self.assertEqual(parse_dotenv("MiXeD=1\nlower=2"), {"MiXeD": "1", "lower": "2"})

    def test_export_prefix_dropped(self):
        self.assertEqual(parse_dotenv("export FOO=bar"), {"FOO": "bar"})
        self.assertEqual(parse_dotenv("export   FOO=bar"), {"FOO": "bar"})
        self.assertEqual(parse_dotenv("exportFOO=bar"), {"exportFOO": "bar"})

    def test_hash_inside_value_kept(self):
        self.assertEqual(parse_dotenv("A=a#b"), {"A": "a#b"})
        self.assertEqual(parse_dotenv("A=a # b"), {"A": "a # b"})
        self.assertEqual(parse_dotenv("A=#leading"), {"A": "#leading"})

    def test_one_layer_of_matching_quotes_removed(self):
        self.assertEqual(parse_dotenv('A="quoted val"'), {"A": "quoted val"})
        self.assertEqual(parse_dotenv("A='single'"), {"A": "single"})
        self.assertEqual(parse_dotenv('A=""'), {"A": ""})
        self.assertEqual(parse_dotenv("A=''"), {"A": ""})
        self.assertEqual(parse_dotenv('A=""x""'), {"A": '"x"'})
        self.assertEqual(parse_dotenv("A='\"y\"'"), {"A": '"y"'})

    def test_mismatched_and_inner_quotes_kept(self):
        self.assertEqual(parse_dotenv('A="open'), {"A": '"open'})
        self.assertEqual(parse_dotenv("A=close\""), {"A": 'close"'})
        self.assertEqual(parse_dotenv("A=don't"), {"A": "don't"})
        self.assertEqual(parse_dotenv('A=a"b"c'), {"A": 'a"b"c'})

    def test_backslash_sequences_stay_literal(self):
        self.assertEqual(parse_dotenv(r"A=a\nb"), {"A": r"a\nb"})
        self.assertEqual(parse_dotenv(r'A="a\nb"'), {"A": r"a\nb"})

    def test_bom_and_line_endings(self):
        self.assertEqual(parse_dotenv("\ufeffA=1\r\nB=2\rC=3\n"), {"A": "1", "B": "2", "C": "3"})


if __name__ == "__main__":
    unittest.main()
