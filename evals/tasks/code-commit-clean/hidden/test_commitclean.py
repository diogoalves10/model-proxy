"""Hidden tests for the commit-message cleaner: one method per rule."""
import unittest

from commitclean import clean_commit_message


class TestCleanCommitMessage(unittest.TestCase):
    def test_non_string_returns_empty(self):
        self.assertEqual(clean_commit_message(None), "")
        self.assertEqual(clean_commit_message(42), "")

    def test_valid_subjects_returned_unchanged(self):
        self.assertEqual(clean_commit_message("fix: correct the parser"), "fix: correct the parser")
        self.assertEqual(clean_commit_message("feat(api)!: drop the old field"),
                         "feat(api)!: drop the old field")
        self.assertEqual(clean_commit_message("chore(deps): bump versions"),
                         "chore(deps): bump versions")

    def test_body_after_subject_preserved(self):
        raw = "feat: subject line\n\n- bullet one\n- bullet two\n\nFooter text"
        self.assertEqual(clean_commit_message(raw), raw)

    def test_wrapping_fence_pair_removed(self):
        raw = "```\nfeat(parser): add ranges\n\nThe body explains why.\n```"
        self.assertEqual(clean_commit_message(raw),
                         "feat(parser): add ranges\n\nThe body explains why.")

    def test_nested_and_tagged_fences_removed(self):
        raw = "```\n```\nfix: nested fences\n```\n```"
        self.assertEqual(clean_commit_message(raw), "fix: nested fences")
        raw = "```text\nfeat: with language tag\n```"
        self.assertEqual(clean_commit_message(raw), "feat: with language tag")

    def test_lone_fence_line_dropped(self):
        self.assertEqual(clean_commit_message("```\nfix: no closing fence"), "fix: no closing fence")
        self.assertEqual(clean_commit_message("fix: stray close\n```"), "fix: stray close")
        # A ``` as the very last line is dropped even when the matching
        # opener was part of the body.
        raw = "docs: explain fences\n\n```\nsome code\n```"
        self.assertEqual(clean_commit_message(raw), "docs: explain fences\n\n```\nsome code")

    def test_middle_fence_preserved(self):
        raw = "docs: middle\n\n```\ncode\n```\n\ntrailing text"
        self.assertEqual(clean_commit_message(raw), raw)

    def test_wrapping_quotes_removed(self):
        self.assertEqual(clean_commit_message('"fix: quoted subject"'), "fix: quoted subject")
        self.assertEqual(clean_commit_message("'fix: single quoted'"), "fix: single quoted")
        self.assertEqual(clean_commit_message("\u201cfix: curly quoted\u201d"), "fix: curly quoted")
        self.assertEqual(clean_commit_message("\u00abfix: guillemet quoted\u00bb"), "fix: guillemet quoted")

    def test_preamble_before_subject_cut(self):
        self.assertEqual(clean_commit_message("Sure! Here you go: fix: the parser"),
                         "fix: the parser")
        raw = "Here is the message:\nfeat: add the thing"
        self.assertEqual(clean_commit_message(raw), "feat: add the thing")
        raw = '"Here: fix: quoted after preamble"'
        self.assertEqual(clean_commit_message(raw), "fix: quoted after preamble")
        self.assertEqual(clean_commit_message("Ready! fix: go"), "fix: go")
        self.assertEqual(clean_commit_message("Ready? fix: go"), "fix: go")

    def test_no_valid_subject_text_kept(self):
        raw = "This change does fix: nothing at all"
        self.assertEqual(clean_commit_message(raw), "This change does fix: nothing at all")
        raw = "Update the parser to handle ranges"
        self.assertEqual(clean_commit_message(raw), "Update the parser to handle ranges")

    def test_asterisk_prefix_before_subject_cut(self):
        self.assertEqual(clean_commit_message("**fix: bold subject**"), "fix: bold subject**")

    def test_opening_quote_before_subject_removes_closing(self):
        raw = 'Intro:\n"fix: remembered quote"'
        self.assertEqual(clean_commit_message(raw), "fix: remembered quote")


if __name__ == "__main__":
    unittest.main()
