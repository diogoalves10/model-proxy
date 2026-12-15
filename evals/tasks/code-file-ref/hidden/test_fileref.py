"""Hidden tests for the file-reference parser: one method per rule."""
import unittest

from fileref import parse_file_ref


class TestFragmentForm(unittest.TestCase):
    def test_fragment_start_and_range(self):
        self.assertEqual(parse_file_ref("a.py#L42"), {"path": "a.py", "start_line": 42})
        self.assertEqual(parse_file_ref("@src/a.py#L10-20"),
                         {"path": "src/a.py", "start_line": 10, "end_line": 20})

    def test_fragment_without_digits_gives_no_lines(self):
        self.assertEqual(parse_file_ref("a.py#Lfoo"), {"path": "a.py"})
        self.assertEqual(parse_file_ref("a.py#L"), {"path": "a.py"})

    def test_fragment_trailing_junk_ignored(self):
        self.assertEqual(parse_file_ref("a.py#L10x"), {"path": "a.py", "start_line": 10})
        self.assertEqual(parse_file_ref("a.py#L10-20rest"),
                         {"path": "a.py", "start_line": 10, "end_line": 20})

    def test_fragment_reversed_range_as_written(self):
        self.assertEqual(parse_file_ref("a.py#L20-10"),
                         {"path": "a.py", "start_line": 20, "end_line": 10})

    def test_fragment_takes_precedence_over_colon(self):
        self.assertEqual(parse_file_ref("a.py:99#L3"), {"path": "a.py:99", "start_line": 3})

    def test_at_and_whitespace_trimmed(self):
        self.assertEqual(parse_file_ref("@@a.py"), {"path": "@a.py"})
        self.assertEqual(parse_file_ref("  @a.py#L1  "), {"path": "a.py", "start_line": 1})


class TestColonForm(unittest.TestCase):
    def test_colon_single_line(self):
        self.assertEqual(parse_file_ref("a.py:42"), {"path": "a.py", "start_line": 42})

    def test_colon_range_and_column(self):
        self.assertEqual(parse_file_ref("a.py:10-20"),
                         {"path": "a.py", "start_line": 10, "end_line": 20})
        self.assertEqual(parse_file_ref("a.py:42:5"), {"path": "a.py", "start_line": 42})
        self.assertEqual(parse_file_ref("a.py:10-20:5"),
                         {"path": "a.py", "start_line": 10, "end_line": 20})

    def test_colon_reversed_range_as_written(self):
        self.assertEqual(parse_file_ref("a.py:20-10"),
                         {"path": "a.py", "start_line": 20, "end_line": 10})

    def test_drive_letter_rule(self):
        self.assertEqual(parse_file_ref("C:42"), {"path": "C:42"})
        self.assertEqual(parse_file_ref("C:/proj/a.py:7"),
                         {"path": "C:/proj/a.py", "start_line": 7})
        self.assertEqual(parse_file_ref("C:\\proj\\a.py:7"),
                         {"path": "C:\\proj\\a.py", "start_line": 7})

    def test_no_line_forms_keep_path(self):
        self.assertEqual(parse_file_ref("a.py:"), {"path": "a.py:"})
        self.assertEqual(parse_file_ref("a.py"), {"path": "a.py"})

    def test_empty_input_gives_empty_path(self):
        self.assertEqual(parse_file_ref(""), {"path": ""})
        self.assertEqual(parse_file_ref("   "), {"path": ""})


class TestUrls(unittest.TestCase):
    def test_url_colon_suffix_kept_in_path(self):
        self.assertEqual(parse_file_ref("https://example.com/x.py:3"),
                         {"path": "https://example.com/x.py:3"})

    def test_url_fragment_form_applies(self):
        self.assertEqual(parse_file_ref("https://example.com/x.py#L3"),
                         {"path": "https://example.com/x.py", "start_line": 3})
        self.assertEqual(parse_file_ref("https://example.com/x.py:3#L4"),
                         {"path": "https://example.com/x.py:3", "start_line": 4})


if __name__ == "__main__":
    unittest.main()
