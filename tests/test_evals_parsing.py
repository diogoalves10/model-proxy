"""Unit tests for evalkit.parsing (pure functions)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from evalkit.parsing import extract_code_blocks, extract_json_object, parse_code_answer


class ExtractCodeBlocksTests(unittest.TestCase):
    def test_info_string_tag(self):
        blocks = extract_code_blocks("intro\n```python\nx = 1\n```\noutro\n")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].lang, "python")
        self.assertEqual(blocks[0].code, "x = 1\n")
        self.assertTrue(blocks[0].closed)

    def test_tag_lowercased_and_first_word_only(self):
        blocks = extract_code_blocks("```Python extra stuff\nx\n```\n")
        self.assertEqual(blocks[0].lang, "python")

    def test_tilde_fence(self):
        blocks = extract_code_blocks("~~~py\nx = 2\n~~~\n")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].lang, "py")
        self.assertEqual(blocks[0].code, "x = 2\n")
        self.assertTrue(blocks[0].closed)

    def test_longer_closing_required(self):
        # Closing fence shorter than the opening one does not close it.
        text = "````python\n```\ninner\n````\n"
        blocks = extract_code_blocks(text)
        self.assertEqual(len(blocks), 1)
        self.assertTrue(blocks[0].closed)
        self.assertEqual(blocks[0].code, "```\ninner\n")

    def test_longer_closing_accepted(self):
        blocks = extract_code_blocks("```\nx\n`````\n")
        self.assertEqual(len(blocks), 1)
        self.assertTrue(blocks[0].closed)

    def test_crlf_accepted(self):
        text = "before\r\n```python\r\nx = 1\r\n```\r\nafter\r\n"
        blocks = extract_code_blocks(text)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].code, "x = 1\n")
        self.assertTrue(blocks[0].closed)

    def test_four_space_indent_is_not_a_fence(self):
        text = "    ```python\nx = 1\n    ```\n"
        blocks = extract_code_blocks(text)
        self.assertEqual(blocks, [])

    def test_up_to_three_spaces_is_a_fence(self):
        blocks = extract_code_blocks("   ```\nx\n   ```\n")
        self.assertEqual(len(blocks), 1)
        self.assertTrue(blocks[0].closed)

    def test_unclosed_block_reported(self):
        blocks = extract_code_blocks("```python\nx = 1\n")
        self.assertEqual(len(blocks), 1)
        self.assertFalse(blocks[0].closed)

    def test_empty_text(self):
        self.assertEqual(extract_code_blocks(""), [])

    def test_none_and_bytes_do_not_crash(self):
        self.assertEqual(extract_code_blocks(None), [])
        self.assertEqual(parse_code_answer(None), (None, "no_code_block"))
        self.assertIsNone(extract_json_object(None))
        self.assertIsNone(extract_json_object(b"not json"))


class ParseCodeAnswerTests(unittest.TestCase):
    def test_longest_selection(self):
        text = (
            "```python\na = 1\n```\n"
            "some text\n"
            "```python\nb = 2\nc = 3\nd = 4\n```\n"
        )
        code, reason = parse_code_answer(text)
        self.assertIsNone(reason)
        self.assertEqual(code, "b = 2\nc = 3\nd = 4\n")

    def test_python_priority_over_untagged(self):
        text = "```\nuntagged = 'much longer content here'\n```\n```py\nshort = 1\n```\n"
        code, reason = parse_code_answer(text)
        self.assertIsNone(reason)
        self.assertEqual(code, "short = 1\n")

    def test_untagged_used_when_no_python_block(self):
        code, reason = parse_code_answer("```\nx = 1\n```\n")
        self.assertIsNone(reason)
        self.assertEqual(code, "x = 1\n")

    def test_unclosed_python_block(self):
        code, reason = parse_code_answer("```python\nx = 1\n")
        self.assertIsNone(code)
        self.assertEqual(reason, "unclosed_code_block")

    def test_unclosed_untagged_block(self):
        code, reason = parse_code_answer("```\nx = 1\n")
        self.assertIsNone(code)
        self.assertEqual(reason, "unclosed_code_block")

    def test_no_block(self):
        code, reason = parse_code_answer("just some prose, no fences here")
        self.assertIsNone(code)
        self.assertEqual(reason, "no_code_block")

    def test_only_js_block_is_no_code_block(self):
        # Decision (see parsing module docstring): blocks tagged with a
        # non-Python language are never candidates, so a lone ```js block
        # counts as "no_code_block", not as usable code.
        code, reason = parse_code_answer("```js\nconsole.log(1)\n```\n")
        self.assertIsNone(code)
        self.assertEqual(reason, "no_code_block")

    def test_unclosed_non_python_block_ignored(self):
        text = "```js\nnever closed\n"
        code, reason = parse_code_answer(text)
        self.assertIsNone(code)
        self.assertEqual(reason, "no_code_block")


class ExtractJsonObjectTests(unittest.TestCase):
    def test_fenced_json_block(self):
        text = 'Here is the plan:\n```json\n{"a": 1}\n```\nDone.'
        self.assertEqual(extract_json_object(text), {"a": 1})

    def test_whole_text(self):
        self.assertEqual(extract_json_object('  {"a": [1, 2]}  '), {"a": [1, 2]})

    def test_json_in_prose_with_braces_in_strings(self):
        text = 'Plan: {"note": "use {curly} braces } here", "steps": []} end'
        obj = extract_json_object(text)
        self.assertEqual(obj, {"note": "use {curly} braces } here", "steps": []})

    def test_escaped_quote_in_string(self):
        text = r'{"note": "she said \"hi\" } ok", "n": 1}'
        obj = extract_json_object(text)
        self.assertEqual(obj, {"note": 'she said "hi" } ok', "n": 1})

    def test_invalid_json_returns_none(self):
        self.assertIsNone(extract_json_object('{"a": }'))
        self.assertIsNone(extract_json_object("no json at all"))
        self.assertIsNone(extract_json_object("[1, 2, 3]"))
        self.assertIsNone(extract_json_object(""))

    def test_many_open_braces_does_not_freeze(self):
        # A hostile text of 200000 "{" must not be quadratic: the
        # raw_decode scan stops after 2000 candidates.
        import time

        text = "{" * 200000
        start = time.monotonic()
        result = extract_json_object(text)
        elapsed = time.monotonic() - start
        self.assertIsNone(result)
        self.assertLess(elapsed, 2.0)

    def test_first_object_still_found_after_many_failed_candidates(self):
        text = "{" * 50 + '{"ok": true}'
        self.assertEqual(extract_json_object(text), {"ok": True})


if __name__ == "__main__":
    unittest.main()
