"""Tests for auto_route.py: every rule, both request shapes, stickiness.

The word lists come from the real profiles.yaml, so the shipped lists are
what gets tested. Requests are realistic but invented (no real paths or ids).
"""

from __future__ import annotations

import copy
import unittest
from pathlib import Path

import yaml

import auto_route

HERE = Path(__file__).resolve().parent
CONFIG = yaml.safe_load((HERE.parent / "profiles.yaml").read_text(encoding="utf-8"))["auto_route"]

OC_SYS = "You are an autonomous coding agent. Help the user with their task."
OC_TOOLS = [{"type": "function", "function": {"name": n}} for n in
            ("bash", "edit", "glob", "grep", "read", "skill", "task", "todowrite", "webfetch", "write")]
READ_TOOL = {"name": "Read", "input_schema": {}}
HISTORY = [
    {"role": "user", "content": "First request, please keep this shape short."},
    {"role": "assistant", "content": "Done with the first one."},
]


def oc(text, tools=None, system=OC_SYS, extra=()):
    """OpenCode /v1/chat/completions request."""
    data = {"model": "auto",
            "messages": [{"role": "system", "content": system},
                         *extra,
                         {"role": "user", "content": text}]}
    if tools is not None:
        data["tools"] = tools
    return data


def oc_loop(text="fixed", extra=()):
    """OpenCode tool loop after a real user message."""
    return {
        "model": "auto",
        "messages": [{"role": "system", "content": OC_SYS},
                     *extra,
                     {"role": "user", "content": text},
                     {"role": "assistant", "content": "", "tool_calls": [
                         {"id": "c1", "type": "function",
                          "function": {"name": "read", "arguments": '{"path": "a.py"}'}}]},
                     {"role": "tool", "content": "file text from the tool"}],
        "tools": OC_TOOLS,
    }


def title_call(quoted='"Plan how to add a cache"'):
    """OpenCode title call: quote content, no tools, same session as the chat."""
    return {
        "model": "auto",
        "messages": [
            {"role": "system",
             "content": "You are a title generator. You output ONLY a thread title."},
            {"role": "user", "content": "Generate a title for this conversation:\n"},
            {"role": "user", "content": quoted}],
    }


def cc(text, tools=None, system=None, extra=()):
    """Claude Code /v1/messages request."""
    data = {"model": "auto", "max_tokens": 1024,
            "messages": [{"role": "user", "content": text}]}
    if system is not None:
        data["system"] = system
    if tools is not None:
        data["tools"] = tools
    return data


PLAN_MARKER = ('<system-reminder>\n# Plan Mode - System Reminder\n\n'
               'CRITICAL: Plan mode ACTIVE - you are in READ-ONLY phase.')
CC_BILLING = ("x-anthropic-billing-header: cc_version=2.0; cc_entrypoint=cli; "
              "cch=00000; cc_is_subagent=true")
CC_IDENTITY = "You are Claude Code, Anthropic's official CLI for Claude."


class ValidateTests(unittest.TestCase):
    def test_shipped_config_is_valid(self):
        self.assertEqual(auto_route.validate(CONFIG), [])

    def test_junk_config(self):
        self.assertTrue(auto_route.validate(None))
        self.assertTrue(auto_route.validate("nope"))
        self.assertTrue(auto_route.validate({}))

    def test_unknown_and_missing_keys(self):
        bad = copy.deepcopy(CONFIG)
        bad["extra"] = 1
        bad["words"]["extra"] = ["x"]
        del bad["small_context_tokens"]
        problems = " ".join(auto_route.validate(bad))
        self.assertIn("unknown auto_route keys: extra", problems)
        self.assertIn("words unknown keys: extra", problems)
        self.assertIn("small_context_tokens must be present", problems)

    def test_threshold_rules(self):
        for small, planner in [(0, 10), (-1, 10), (True, 10), (10, 10), (20, 10)]:
            bad = copy.deepcopy(CONFIG)
            bad["small_context_tokens"] = small
            bad["planner_context_tokens"] = planner
            self.assertTrue(auto_route.validate(bad), (small, planner))

    def test_list_and_duplicate_rules(self):
        bad = copy.deepcopy(CONFIG)
        bad["loop_phrases"] = []
        bad["words"]["plan"] = ["plan ", " PLAN"]
        problems = auto_route.validate(bad)
        self.assertTrue(any("non-empty" in p for p in problems))
        self.assertTrue(any("duplicate entry" in p for p in problems))

    def test_term_in_two_intents(self):
        bad = copy.deepcopy(CONFIG)
        bad["words"]["edit"] = bad["words"]["edit"] + ["plan"]
        self.assertTrue(any("duplicate term" in p for p in auto_route.validate(bad)))

    def test_non_string_entry(self):
        bad = copy.deepcopy(CONFIG)
        bad["tools"]["read_only"] = bad["tools"]["read_only"] + [3]
        self.assertTrue(auto_route.validate(bad))


class ClassifyTests(unittest.TestCase):
    def route(self, data, headers=None):
        return auto_route.classify(data, CONFIG, headers)

    # --- background ------------------------------------------------------------
    def test_background_title_call(self):
        self.assertEqual(self.route(title_call()), ("trivial", "background"))

    def test_background_anthropic_summary(self):
        data = cc("Your task is to create a detailed summary of the conversation.",
                  tools=[READ_TOOL])
        self.assertEqual(self.route(data), ("trivial", "background"))

    def test_background_large_is_fast(self):
        data = title_call()
        data["messages"][2] = {"role": "user", "content": "x" * 90000}
        self.assertEqual(self.route(data), ("fast", "background_large"))

    def test_background_needs_no_tools(self):
        # A title call WITH tools is not background by system text alone; here
        # the quoted title mentions "plan", so intent routing takes over.
        data = title_call()
        data["tools"] = OC_TOOLS
        self.assertEqual(self.route(data), ("planner", "plan_words"))

    def test_claude_code_compaction_text_only_small(self):
        # Claude Code compaction with tools present: recognised by its first
        # user text, so it stays background work (trivial when small).
        text = "CRITICAL: Respond with TEXT ONLY. Do NOT call any tools.\n\n" \
               "Create a detailed summary of the conversation so far."
        data = cc(text, tools=[READ_TOOL])
        self.assertEqual(self.route(data), ("trivial", "background"))

    def test_claude_code_compaction_text_only_large(self):
        # Same compaction form over a long conversation: fast, not executor.
        text = "CRITICAL: Respond with TEXT ONLY. Do NOT call any tools.\n\n" \
               + "x " * 45000
        data = cc(text, tools=[READ_TOOL])
        self.assertEqual(self.route(data), ("fast", "background_large"))

    # --- context ----------------------------------------------------------------
    def test_huge_context_is_planner(self):
        big = "abc " * 800001
        self.assertEqual(self.route(oc("add a button", tools=OC_TOOLS)), ("executor", "edit_words"))
        self.assertEqual(self.route(oc(big, tools=OC_TOOLS)), ("planner", "context"))

    # --- subagent ----------------------------------------------------------------
    def test_subagent_by_header_explore(self):
        data = oc("where is the config loader defined?", tools=OC_TOOLS[:1])
        self.assertEqual(self.route(data, {"x-opencode-parent-session-id": "p"}),
                         ("fast", "subagent"))

    def test_subagent_edit(self):
        data = oc("fix the login timeout bug", tools=OC_TOOLS)
        self.assertEqual(self.route(data, {"X-Parent-Session-ID": "p"}),
                         ("executor", "subagent_edit"))

    def test_subagent_planner_system(self):
        sys_text = ("You are a software architect and planning specialist for "
                    "Claude Code. You design solutions.")
        data = cc("design the caching layer", tools=[READ_TOOL], system=[sys_text])
        self.assertEqual(self.route(data), ("planner", "subagent_plan"))

    def test_subagent_by_billing_header(self):
        data = cc("fix the login timeout bug", tools=[READ_TOOL, {"name": "Edit"}],
                  system=[CC_BILLING, CC_IDENTITY])
        self.assertEqual(self.route(data), ("executor", "subagent_edit"))

    def test_subagent_by_claude_header(self):
        data = cc("explain this module", tools=[READ_TOOL],
                  system=[CC_BILLING.replace(" cc_is_subagent=true", ""), CC_IDENTITY])
        self.assertEqual(self.route(data, {"x-claude-code-agent-id": "a1"}),
                         ("fast", "subagent"))

    # --- plan mode ---------------------------------------------------------------
    def test_plan_mode_opencode(self):
        reminder = ('<system-reminder>\n# Plan Mode - System Reminder\n\n'
                    'CRITICAL: Plan mode ACTIVE - you are in READ-ONLY phase.\n'
                    'Make no edits and no changes to the system.')
        data = oc("fix the caching bug", tools=OC_TOOLS)
        data["messages"] = [
            {"role": "system", "content": OC_SYS},
            {"role": "user", "content": [
                {"type": "text", "text": "fix the caching bug"},
                {"type": "text", "text": reminder}]},
        ]
        self.assertEqual(self.route(data), ("planner", "plan_mode"))

    def test_plan_mode_claude_readonly_tools(self):
        data = cc("Plan mode still active. fix the bug", tools=[READ_TOOL])
        data["messages"] = [
            {"role": "user", "content": "fix the bug please" +
             "<system-reminder>Plan mode is active. You must not make edits.</system-reminder>"}]
        self.assertEqual(self.route(data), ("planner", "plan_mode"))

    def test_back_to_build_mode(self):
        data = cc("fix the bug", tools=[READ_TOOL, {"name": "Edit"}])
        data["messages"] = [
            {"role": "user", "content": [
                {"type": "text", "text": "fix the bug"},
                {"type": "text",
                 "text": '<system-reminder>Plan mode is active.</system-reminder>'},
                {"type": "text",
                 "text": '<system-reminder>Plan mode still active.</system-reminder>'},
                {"type": "text",
                 "text": '<system-reminder>Your operational mode has changed '
                          'from plan to build.</system-reminder>'}]}]
        self.assertEqual(self.route(data), ("executor", "edit_words"))

    def test_exited_plan_mode_marker(self):
        data = cc("fix the bug", tools=[READ_TOOL, {"name": "Edit"}])
        data["messages"] = [
            {"role": "user", "content":
             "fix the bug <system-reminder>## Exited Plan Mode</system-reminder>"}]
        self.assertEqual(self.route(data), ("executor", "edit_words"))

    def test_marker_in_tool_result_is_not_plan_mode(self):
        data = {
            "model": "auto", "tools": OC_TOOLS,
            "messages": [
                {"role": "system", "content": OC_SYS},
                {"role": "user", "content": "look at the plan document and fix the typo"},
                {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "c1", "type": "function",
                     "function": {"name": "read", "arguments": "{}"}}]},
                {"role": "tool",
                 "content": "Log line: Plan mode is active. Please make edits carefully."},
            ],
        }
        self.assertEqual(self.route(data), ("executor", "edit_words"))

    def test_marker_typed_by_user_is_not_plan_mode(self):
        data = cc("Explain what 'Plan mode is active' means in this tool")
        self.assertEqual(self.route(data), ("fast", "search_words"))

    def test_stale_marker_does_not_leak_into_new_user_turn(self):
        # The marker sits in an earlier user message; a new real user
        # message follows it with no assistant turn between. Plan mode
        # must not leak into the new turn.
        data = oc("now fix the other bug", tools=OC_TOOLS)
        data["messages"] = [
            {"role": "system", "content": OC_SYS},
            {"role": "user", "content":
             "fix the bug <system-reminder>Plan mode is active.</system-reminder>"},
            {"role": "user", "content": "now fix the other bug"},
        ]
        self.assertEqual(self.route(data), ("executor", "edit_words"))

    def test_top_system_plan_on_superseded_by_turn_off(self):
        # A permanent top-level system "plan on" is only a fallback: an
        # off marker in the current turn turns plan mode off.
        data = cc("fix the bug", tools=[READ_TOOL, {"name": "Edit"}],
                  system="Plan mode is active. Restrictions apply.")
        data["messages"] = [
            {"role": "user", "content":
             "fix the bug <system-reminder>Exited Plan Mode</system-reminder>"}]
        self.assertEqual(self.route(data), ("executor", "edit_words"))

    def test_top_system_plan_on_is_fallback_without_turn_marker(self):
        data = cc("fix the bug", tools=[READ_TOOL, {"name": "Edit"}],
                  system="Plan mode is active. Restrictions apply.")
        self.assertEqual(self.route(data), ("planner", "plan_mode"))

    def test_role_system_marker_before_last_user_is_plan_mode(self):
        # A role-system reminder sent with the turn (just before the last
        # real user message) still counts as the current turn.
        data = oc("fix the other bug", tools=OC_TOOLS)
        data["messages"] = [
            {"role": "system", "content": OC_SYS},
            {"role": "user", "content": "fix the bug"},
            {"role": "assistant", "content": "done"},
            {"role": "system", "content": "Plan mode is active. You must not edit."},
            {"role": "user", "content": "fix the other bug"},
        ]
        self.assertEqual(self.route(data), ("planner", "plan_mode"))

    def test_trivial_material_does_not_block_later_sentence(self):
        # The colon makes "fix the parser" material for the commit
        # message, but the next sentence is a genuine second request.
        # (Intent-level: the classify-level "Write a commit message"
        # prefix is the background rule, so this goes through _intent.)
        prep = auto_route._prep(CONFIG)
        self.assertEqual(
            auto_route._intent(
                "Write a commit message for: fix the parser. "
                "Then implement the README update", prep), "edit")
        self.assertEqual(
            auto_route._intent(
                "Write a commit message for: fix the parser. "
                "Then update the README", prep), "edit")
        # Without the sentence break the material stays trivial.
        self.assertEqual(
            auto_route._intent(
                "Write a commit message for: fix the parser", prep), "trivial")

    # --- wording / read-only / default ------------------------------------------
    def test_plan_words(self):
        self.assertEqual(self.route(oc("Plan how to add a cache", tools=OC_TOOLS)),
                         ("planner", "plan_words"))

    def test_read_only_tools(self):
        self.assertEqual(self.route(oc("look into this module", tools=[{"name": "Read"},
                                                                     {"name": "Grep"}])),
                         ("planner", "read_only_tools"))

    def test_read_only_tools_search_stays_fast(self):
        self.assertEqual(self.route(oc("where is the loader defined?", tools=[{"name": "Read"}])),
                         ("fast", "search_words"))

    def test_unknown_tool_is_not_read_only(self):
        tools = [{"name": "Read"}, {"name": "MysteryTool"}]
        self.assertEqual(self.route(oc("look into this module", tools=tools)),
                         ("executor", "default"))

    def test_trivial_words_small(self):
        self.assertEqual(self.route(oc("summarize this change in one line", tools=OC_TOOLS)),
                         ("trivial", "trivial_words"))

    def test_trivial_words_long_context_stays_executor(self):
        data = oc("summarize this change in one line", tools=OC_TOOLS, extra=HISTORY)
        data["messages"][0]["content"] = "x " * 60000
        self.assertEqual(self.route(data), ("executor", "default"))

    def test_ok_go_on_after_many_turns(self):
        turns = [{"role": "user", "content": "step %d please" % i} for i in range(30)]
        turns.append({"role": "assistant", "content": "working on it"})
        data = oc("ok, go on", tools=OC_TOOLS, extra=turns)
        self.assertEqual(self.route(data), ("executor", "default"))

    def test_last_real_user_is_after_tool_result(self):
        data = {
            "model": "auto", "tools": OC_TOOLS,
            "messages": [
                {"role": "system", "content": OC_SYS},
                {"role": "user", "content": "fix the login bug"},
                {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "c1", "type": "function",
                     "function": {"name": "read", "arguments": "{}"}}]},
                {"role": "user", "content": [
                    {"type": "tool_result", "content": "stack trace text"},
                    {"type": "text",
                     "text": "Plan how to handle the login bug, then implement it"}]},
            ],
        }
        self.assertEqual(self.route(data), ("planner", "plan_words"))

    def test_cache_control_shape_change(self):
        text = "fix the login bug"
        blocks = [{"type": "tool_result", "content": "trace"},
                  {"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]
        shaped = {"messages": [
            {"role": "user", "content": [{"type": "text", "text": text,
                                           "cache_control": {"type": "ephemeral"}}]}]}
        self.assertEqual(self.route(cc(text, tools=OC_TOOLS)), ("executor", "edit_words"))
        self.assertEqual(self.route(cc(blocks, tools=OC_TOOLS)), ("executor", "edit_words"))
        self.assertEqual(self.route(shaped), ("executor", "edit_words"))

    def test_media_blocks_do_not_inflate_size(self):
        img = {"type": "image", "source": {"type": "base64", "data": "x" * 300000}}
        msg = {"role": "user",
               "content": [{"type": "text", "text": "explain this screenshot"},
                           img,
                           {"type": "tool_result", "input": {"payload": "y" * 4000}}]}
        data = {"model": "auto", "messages": [msg], "tools": OC_TOOLS}
        self.assertEqual(self.route(data), ("fast", "search_words"))

    def test_no_config(self):
        self.assertEqual(auto_route.classify(oc("hello"), None), ("executor", "no_config"))
        self.assertEqual(auto_route.classify(oc("hello"), {}), ("executor", "no_config"))
        self.assertEqual(auto_route.classify(oc("hello"), "junk"), ("executor", "no_config"))

    def test_malformed_battery(self):
        cases = [
            None, "text", 42, [], {},
            {"messages": None},
            {"messages": [None, 7, "x", {}, {"role": 3, "content": None}]},
            {"messages": [{"role": "user", "content": [3, {"type": "image"},
                          {"type": "text", "text": None}]}]},
            {"messages": [{"role": "user", "content": "fix it"}], "tools": "x"},
            {"system": [{"type": "text"}], "messages": []},
            {"messages": [{"role": "user", "content": "fix it"}], "tools": [None, {"function": 1}]},
        ]
        for data in cases:
            tier, rule = self.route(data)
            self.assertIn(tier, ("planner", "executor", "fast", "trivial"), data)
            self.assertIsInstance(rule, str)
        self.assertEqual(self.route({"messages": [{"role": "user", "content": "fix it"}]}),
                         ("executor", "edit_words"))

    def test_five_mb_message_is_fast(self):
        # The 5 MB bound is structural, not a wall-clock guess: intent scans
        # only a capped window of the last user text no matter how long it is.
        # Prove the cap directly on _intent with an instrumented pattern, so
        # the test cannot flake on a busy machine. The real regex is capped
        # at 2500 chars (first 2000 + last 500) before finditer runs.
        prep = auto_route._prep(CONFIG)
        pattern = prep["pattern"]
        seen = []

        class CountingPattern:
            def finditer(self, text):
                seen.append(len(text))
                return pattern.finditer(text)

        windowed = dict(prep)
        windowed["pattern"] = CountingPattern()
        big = "fix " + "word " * 1_000_000  # ~5 MB
        intent = auto_route._intent(big, windowed)
        self.assertEqual(seen, [2500])  # first 2000 + last 500 after _norm
        self.assertLessEqual(seen[0], 2501)
        # And the full classify path still returns a sane tier for it.
        self.assertIn(self.route(oc(big, tools=OC_TOOLS))[0], ("planner", "executor"))


class StickinessTests(unittest.TestCase):
    def test_tool_loop_keeps_tier(self):
        router = auto_route.AutoRouter()
        first = oc_loop("Plan how to handle the login bug, then implement it")
        self.assertEqual(router.decide(first, CONFIG, "s1"), ("planner", "plan_words"))
        grown = copy.deepcopy(first)
        grown["messages"].append(
            {"role": "user", "content":
             "Summarize the task tool output above and continue with your task."})
        self.assertEqual(router.decide(grown, CONFIG, "s1"), ("planner", "tool_loop"))

    def test_tool_loop_below_planner_bar_keeps_tier(self):
        # Below the planner bar the sticky rule (rule 3) must answer: the
        # loop keeps the tier already chosen for this conversation.
        router = auto_route.AutoRouter()
        router.decide(oc_loop("fix the login bug"), CONFIG, "s1")
        grown = oc_loop("fix the login bug")
        grown["messages"].append({"role": "user", "content":
                                  "Continue if you have next steps, or stop and ask "
                                  "clarification if you are unsure how to proceed."})
        self.assertEqual(router.decide(grown, CONFIG, "s1"), ("executor", "tool_loop"))

    def test_tool_loop_over_planner_bar_is_context_not_tool_loop(self):
        # Rule order: context (rule 2) outranks the sticky tool loop
        # (rule 3), so an over-threshold loop is planner/context and the
        # sticky path must NOT be taken.
        router = auto_route.AutoRouter()
        router.decide(oc_loop("fix the login bug"), CONFIG, "s1")
        big = oc_loop("fix the login bug")
        big["messages"].append({"role": "user", "content":
                                "Continue if you have next steps, or stop and ask "
                                "clarification if you are unsure how to proceed."})
        big["messages"][0]["content"] = "x " * 1600000  # over the planner bar
        tier, rule = router.decide(big, CONFIG, "s1")
        self.assertEqual((tier, rule), ("planner", "context"))
        self.assertNotEqual(rule, "tool_loop")

    def test_new_user_message_changes_tier(self):
        router = auto_route.AutoRouter()
        router.decide(oc_loop("Plan how to handle the login bug, then implement it"),
                      CONFIG, "s1")
        fresh = oc("fix the login bug", tools=OC_TOOLS)
        self.assertEqual(router.decide(fresh, CONFIG, "s1"), ("executor", "edit_words"))

    def test_main_and_subagent_share_session_but_not_memory(self):
        router = auto_route.AutoRouter()
        main_loop = oc_loop("fix the login bug")
        self.assertEqual(router.decide(main_loop, CONFIG, "shared"), ("executor", "edit_words"))
        sub = oc_loop("fix the login bug")
        self.assertEqual(router.decide(sub, CONFIG, "shared", {"x-parent-session-id": "p"}),
                         ("executor", "subagent_edit"))
        self.assertEqual(router.decide(main_loop, CONFIG, "shared"), ("executor", "tool_loop"))

    def test_user_agent_change_keeps_sticky_memory(self):
        # Regression: User-Agent contains "agent" but is not an agent-ID
        # header; changing only it must not split the conversation or change
        # the tier mid-tool-loop.
        router = auto_route.AutoRouter()
        first = oc_loop("Plan how to handle the login bug, then implement it")
        self.assertEqual(
            router.decide(first, CONFIG, "s1", {"User-Agent": "client-A"}),
            ("planner", "plan_words"))
        grown = copy.deepcopy(first)
        grown["messages"].append(
            {"role": "user", "content":
             "Summarize the task tool output above and continue with your task."})
        self.assertEqual(
            router.decide(grown, CONFIG, "s1", {"User-Agent": "client-B"}),
            ("planner", "tool_loop"))
        self.assertEqual(len(router), 1)  # one memory key, not two

    def test_unrelated_headers_do_not_split_memory(self):
        router = auto_route.AutoRouter()
        router.decide(oc_loop("fix the login bug"), CONFIG, "s1",
                      {"User-Agent": "client-A", "X-Request-Id": "r1"})
        grown = oc_loop("fix the login bug")
        grown["messages"].append(
            {"role": "user", "content":
             "Summarize the task tool output above and continue with your task."})
        self.assertEqual(
            router.decide(grown, CONFIG, "s1",
                          {"User-Agent": "client-B", "X-Request-Id": "r2"}),
            ("executor", "tool_loop"))
        self.assertEqual(len(router), 1)

    def test_title_call_does_not_overwrite(self):
        router = auto_route.AutoRouter()
        self.assertEqual(router.decide(title_call(), CONFIG, "s"), ("trivial", "background"))
        self.assertEqual(router.decide(oc_loop("fix the bug"), CONFIG, "s"),
                         ("executor", "edit_words"))
        self.assertEqual(router.decide(title_call(), CONFIG, "s"), ("trivial", "background"))

    def test_lru_bound(self):
        router = auto_route.AutoRouter(max_keys=3)
        for i in range(5):
            router.decide(oc_loop("fix number %d" % i), CONFIG, "s%d" % i)
        self.assertEqual(len(router), 3)

    def test_cache_control_shape_keeps_memory(self):
        router = auto_route.AutoRouter()
        text = "fix the login bug"
        shaped = cc([{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}],
                    tools=OC_TOOLS)
        loop = cc(text, tools=OC_TOOLS)
        loop["messages"] = [
            {"role": "user", "content": text},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t",
                                                "name": "Read", "input": {"path": "a.py"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t",
                                           "content": "file bytes"},
                                          {"type": "text",
                                           "text": "<system-reminder>Plan mode is active."
                                                   "</system-reminder>"}]},
        ]
        self.assertEqual(router.decide(shaped, CONFIG, "cc"), ("executor", "edit_words"))
        self.assertEqual(router.decide(loop, CONFIG, "cc"), ("executor", "tool_loop"))


# (text, intent) over the shipped word lists. Intent "none" = falls to default.
WORDINGS = [
    ("Plan how to add a cache", "plan"),
    ("Design the login flow before coding", "plan"),
    ("How should we structure the session store?", "plan"),
    ("What is the best way to add retries?", "plan"),
    ("Write a plan for the migration", "plan"),
    ("Planeia a migração do cache", "plan"),
    ("Faz um plano para refatorar o módulo", "plan"),
    ("Como devemos desenhar o novo serviço?", "plan"),
    ("Qual é a melhor forma de guardar sessões?", "plan"),
    ("I need a plan to fix the login", "plan"),
    ("fix the login bug", "edit"),
    ("Fix the typo in the plan document", "edit"),
    ("Implement the plan", "edit"),
    ("Implementa o plano aprovado", "edit"),
    ("Corrige o erro de login", "edit"),
    ("Adiciona um botão de sair", "edit"),
    ("Refatora a função de parse", "edit"),
    ("Find the bug in the parser", "edit"),
    ("Encontra o erro e corrige", "edit"),
    ("Find the bug in X and fix it", "edit"),
    ("... , then plan the rollout", "plan"),
    ("The plan looks good, implement it", "edit"),
    ("Don't fix this, just review it", "none"),
    ("Do not edit the config file", "none"),
    ("Não alteres o ficheiro de config", "none"),
    ("The plan is on the wiki", "none"),
    ("This fix is great", "none"),
    ("O plano está no wiki", "none"),
    ("where do we add the headers?", "search"),
    ("Where is the config loader?", "search"),
    ("Which file loads the settings?", "search"),
    ("Search for all callers of this function", "search"),
    ("Explain how the router decides", "search"),
    ("Onde fica o ficheiro de config?", "search"),
    ("Explica como funciona o parser", "search"),
    ("Procura onde está definida esta função", "search"),
    ("Summarize the plan", "trivial"),
    ("Write a commit message for: fix the parser", "trivial"),
    ("Write a commit message for this change", "trivial"),
    ("Sugere um título para esta conversa", "trivial"),
    ("Resume a conversa em dois parágrafos", "trivial"),
    ("Resume the work from yesterday", "none"),
    ("ok, go on", "none"),
    ("I need to update PLAN.md and docs/plan", "edit"),
    ("fix-all the flags", "none"),
    ("Open the plan_tasks file and review it", "none"),
    ("Write a commit message:\nfix the parser", "trivial"),
    ("Generate a title for this: plan how to fix it", "trivial"),
    ("Write a commit message for: fix the parser. Then update the README", "edit"),
    ("Write a commit message for: fix the parser. Then implement the README update", "edit"),
    ("where is the plan and how do we fix it", "edit"),
    ("where is the config and how do we plan it", "plan"),
]


class WordingTests(unittest.TestCase):
    """Intent of the last real user message, using the shipped word lists."""

    def intent(self, text):
        prep = auto_route._prep(CONFIG)
        return auto_route._intent(text, prep) or "none"

    def test_wording_table(self):
        self.assertGreaterEqual(len(WORDINGS), 40)
        for text, expected in WORDINGS:
            with self.subTest(text=text):
                self.assertEqual(self.intent(text), expected)


if __name__ == "__main__":
    unittest.main()
