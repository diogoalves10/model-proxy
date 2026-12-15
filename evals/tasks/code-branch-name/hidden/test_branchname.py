"""Hidden tests for branch-name validation: one method per rule."""
import unittest

from branchname import validate_branch_name, worktree_folder_name


def v(raw, existing=()):
    return validate_branch_name(raw, existing)


class TestValidate(unittest.TestCase):
    def test_valid_names(self):
        self.assertEqual(v("feat/parser"), (True, "", "feat/parser"))
        self.assertEqual(v("fix-1.2"), (True, "", "fix-1.2"))
        self.assertEqual(v("  spaced-out  "), (True, "", "spaced-out"))

    def test_empty_after_trimming(self):
        self.assertEqual(v(""), (False, "empty", ""))
        self.assertEqual(v("   "), (False, "empty", ""))
        self.assertEqual(v(None), (False, "empty", ""))
        self.assertEqual(v(42), (False, "empty", ""))

    def test_first_checks_space_dash_slash(self):
        self.assertEqual(v("my branch")[1], "space_or_control")
        self.assertEqual(v("tab\there")[1], "space_or_control")
        self.assertEqual(v("ctrl\x01x")[1], "space_or_control")
        self.assertEqual(v("-force")[1], "leading_dash")
        self.assertEqual(v("/lead")[1], "slash_edge")
        self.assertEqual(v("trail/")[1], "slash_edge")

    def test_dot_and_brace_rules(self):
        self.assertEqual(v("a..b")[1], "double_dot")
        self.assertEqual(v("a@{b}")[1], "at_brace")
        self.assertEqual(v("name.")[1], "trailing_dot")
        self.assertEqual(v("name.lock")[1], "lock_suffix")

    def test_slash_and_component_rules(self):
        self.assertEqual(v("a//b")[1], "double_slash")
        self.assertEqual(v(".hidden/x")[1], "dot_component")
        self.assertEqual(v("a/.b")[1], "dot_component")

    def test_bad_char(self):
        for bad in ("a~b", "a^b", "a:b", "a?b", "a*b", "a[b", "a\\b"):
            self.assertEqual(v(bad)[1], "bad_char", bad)

    def test_exists_is_case_sensitive(self):
        self.assertEqual(v("feat/x", ["feat/x"])[1], "exists")
        self.assertEqual(v("Feat/X", ["feat/x"])[0], True)  # case-sensitive

    def test_precedence_order(self):
        self.assertEqual(v("-a b")[1], "space_or_control")
        self.assertEqual(v("-/x")[1], "leading_dash")
        self.assertEqual(v("a..lock")[1], "double_dot")
        self.assertEqual(v("a.lock.")[1], "trailing_dot")
        self.assertEqual(v("a//.b")[1], "double_slash")
        self.assertEqual(v("a:b", ["a:b"])[1], "bad_char")

    def test_branch_returned_trimmed(self):
        self.assertEqual(v("  feat/x  ")[2], "feat/x")
        self.assertEqual(v("  a b  ")[2], "a b")


class TestFolderName(unittest.TestCase):
    def test_slashes_become_dashes(self):
        self.assertEqual(worktree_folder_name("feat/x"), "feat-x")
        self.assertEqual(worktree_folder_name("a\\b/c"), "a-b-c")

    def test_hostile_chars_become_dashes(self):
        self.assertEqual(worktree_folder_name('a<b>c:d"e|f?g*h'), "a-b-c-d-e-f-g-h")
        self.assertEqual(worktree_folder_name("a\x01b\x7fc"), "a-b-c")

    def test_trailing_dots_and_spaces_stripped(self):
        self.assertEqual(worktree_folder_name("name..."), "name")
        self.assertEqual(worktree_folder_name("name. . "), "name")
        self.assertEqual(worktree_folder_name("name..x"), "name..x")

    def test_empty_result_is_worktree(self):
        self.assertEqual(worktree_folder_name(""), "worktree")
        self.assertEqual(worktree_folder_name("..."), "worktree")


if __name__ == "__main__":
    unittest.main()
