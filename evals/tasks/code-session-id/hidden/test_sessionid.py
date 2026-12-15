"""Hidden tests for the session-id picker: one method per rule group.

Expected fingerprint values are literal hex strings computed once from
the specified hash recipe (first 32 chars of the SHA-256 hex digest of
the JSON encoding of [system_text, first_user_text], UTF-8, sorted
keys, default separators, ensure_ascii=False) prefixed with "gw-".
"""
import unittest

from sessionid import session_id_for


def msgs(*items):
    return {"messages": [{"role": r, "content": c} for r, c in items]}


class TestHeaders(unittest.TestCase):
    def test_header_precedence_opencode_wins(self):
        data = {"proxy_server_request": {"headers": {
            "x-opencode-session": "sess-1", "x-session-id": "sess-2",
            "x-claude-code-session-id": "sess-3"}}}
        self.assertEqual(session_id_for(data), "sess-1")

        # Next in precedence: x-session-id beats x-claude-code-session-id.
        data = {"metadata": {"headers": {"x-session-id": "sess-2",
                                          "x-claude-code-session-id": "sess-3"}}}
        self.assertEqual(session_id_for(data), "sess-2")
        # Last in precedence: x-claude-code-session-id alone still wins
        # over the fallback fingerprint.
        data = {"metadata": {"headers": {"x-claude-code-session-id": "cc-9"}}}
        self.assertEqual(session_id_for(data), "cc-9")

    def test_header_source_fallback_to_metadata(self):
        data = {"proxy_server_request": {"headers": "not-a-dict"},
                "metadata": {"headers": {"x-session-id": "meta-1"}}}
        self.assertEqual(session_id_for(data), "meta-1")

    def test_header_name_case_insensitive(self):
        data = {"metadata": {"headers": {"X-OpenCode-Session": "UP"}}}
        self.assertEqual(session_id_for(data), "UP")

    def test_blank_and_nonstring_headers_skipped(self):
        data = {"metadata": {"headers": {"x-opencode-session": "   ",
                                          "x-session-id": "real"}}}
        self.assertEqual(session_id_for(data), "real")
        data = {"metadata": {"headers": {"x-opencode-session": 42,
                                          "x-session-id": "real"}}}
        self.assertEqual(session_id_for(data), "real")

    def test_header_value_trimmed_and_capped(self):
        data = {"metadata": {"headers": {"x-opencode-session": "  " + "x" * 200 + "  "}}}
        self.assertEqual(session_id_for(data), "x" * 128)


class TestFingerprint(unittest.TestCase):
    def test_stable_over_turns_and_shape(self):
        turn1 = msgs(("user", "hello"))
        turn2 = msgs(("user", "hello"), ("assistant", "hi"), ("user", "more"))
        sid1 = session_id_for(turn1)
        sid2 = session_id_for(turn2)
        self.assertEqual(sid1, "gw-a8ca35e1a2a55fd0fd9f84f2d74eadd1")
        self.assertEqual(sid2, "gw-a8ca35e1a2a55fd0fd9f84f2d74eadd1")
        # The "gw-" + 32-lowercase-hex shape on that fingerprint.
        self.assertTrue(sid1.startswith("gw-"))
        self.assertEqual(len(sid1), 35)
        self.assertTrue(all(c in "0123456789abcdef" for c in sid1[3:]))

    def test_different_user_text_different_id(self):
        # Also pins the "gw-" + 32-hex shape on that hello fingerprint.
        self.assertEqual(session_id_for(msgs(("user", "hello"))),
                         "gw-a8ca35e1a2a55fd0fd9f84f2d74eadd1")
        self.assertNotEqual(session_id_for(msgs(("user", "hello"))),
                            session_id_for(msgs(("user", "goodbye"))))

    def test_different_system_text_different_id(self):
        a = {"system": "sys A", "messages": [{"role": "user", "content": "hi"}]}
        b = {"system": "sys B", "messages": [{"role": "user", "content": "hi"}]}
        self.assertNotEqual(session_id_for(a), session_id_for(b))
        # The hash recipe itself, pinned by an independent literal.
        self.assertEqual(session_id_for({"system": "S", "messages": [{"role": "user", "content": "U"}]}),
                         "gw-7ca01bf3e11dac38e2dd8fb36970bede")

    def test_string_vs_blocks_same_id(self):
        as_str = msgs(("user", "hello world"))
        as_blocks = msgs(("user", [{"type": "text", "text": "hello "},
                                    {"type": "image", "source": "x"},
                                    {"type": "text", "text": "world"}]))
        self.assertEqual(session_id_for(as_str),
                         "gw-11cec855e6ad14844004f549b4991d59")
        self.assertEqual(session_id_for(as_blocks),
                         "gw-11cec855e6ad14844004f549b4991d59")

    def test_empty_string_system_counts_as_present(self):
        # Present means the key exists and is not None: an empty-string
        # "system" counts as present and is used as-is, so there is no
        # fallback to the first system message. The fingerprint below is
        # the literal SHA-256 recipe on ["", "U"], computed independently
        # and hardcoded here (never derived from the solution at runtime).
        data = {"system": "",
                "messages": [{"role": "system", "content": "SYS"},
                             {"role": "user", "content": "U"}]}
        self.assertEqual(session_id_for(data),
                         "gw-f78e72cd75839c163e6d864f1ac013c6")

    def test_system_from_first_system_message(self):
        # (The same "SYS"+"U" fingerprint is also pinned below for the
        # system-blocks field, which must resolve identically.)
        data = msgs(("system", "SYS"), ("user", "U"))
        self.assertEqual(session_id_for(data),
                         "gw-0440a37d87f9d4b51c5c8594204f5df2")

        # The system-as-blocks field resolves to the same fingerprint.
        data = {"system": [{"type": "text", "text": "SYS"}],
                "messages": [{"role": "user", "content": "U"}]}
        self.assertEqual(session_id_for(data),
                         "gw-0440a37d87f9d4b51c5c8594204f5df2")


class TestReminders(unittest.TestCase):
    def test_reminder_removed_depth_aware(self):
        plain = msgs(("user", "do it"))
        reminded = msgs(("user", "do it<system-reminder>volatile\nstuff</system-reminder>"))
        self.assertEqual(session_id_for(plain),
                         "gw-164c4cb54f4f608dc99a4e8474125570")
        self.assertEqual(session_id_for(reminded),
                         "gw-164c4cb54f4f608dc99a4e8474125570")

    def test_repeated_reminders_removed(self):
        plain = msgs(("user", "ab"))
        reminded = msgs(("user", "a<system-reminder>1</system-reminder>b<system-reminder>2</system-reminder>"))
        self.assertEqual(session_id_for(plain),
                         "gw-a5a963385c869ab1ff3e92c1697eee38")
        self.assertEqual(session_id_for(reminded),
                         "gw-a5a963385c869ab1ff3e92c1697eee38")
        # Nested reminders are removed depth-aware (inner pair does not
        # terminate the outer removal early).
        nested = msgs(("user", "a<system-reminder>x<system-reminder>y</system-reminder>z</system-reminder>b"))
        self.assertEqual(session_id_for(nested),
                         "gw-a5a963385c869ab1ff3e92c1697eee38")

    def test_reminder_in_system_prompt_kept(self):
        data = {"system": "S<system-reminder>x</system-reminder>",
                "messages": [{"role": "user", "content": "U"}]}
        self.assertEqual(session_id_for(data),
                         "gw-99fd60c07fbe137308eb43c72ecccf13")


class TestMalformed(unittest.TestCase):
    def test_malformed_empty_inputs(self):
        self.assertEqual(session_id_for({}),
                         "gw-5e253af543acda876922e6ea0e60324e")
        self.assertEqual(session_id_for(None),
                         "gw-5e253af543acda876922e6ea0e60324e")
        self.assertEqual(session_id_for({"messages": "nope"}),
                         "gw-5e253af543acda876922e6ea0e60324e")
        self.assertEqual(session_id_for(msgs(("assistant", "hi"))),
                         "gw-5e253af543acda876922e6ea0e60324e")
        # Junk entries are skipped, not fatal.
        data = {"messages": ["junk", {"role": "user", "content": "U"}]}
        self.assertEqual(session_id_for(data),
                         "gw-f78e72cd75839c163e6d864f1ac013c6")


if __name__ == "__main__":
    unittest.main()
