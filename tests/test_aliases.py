"""Tests for routing.alias_report and build_config.routing_data (task A1) / auto alias (task R1).

All datetimes are fixed (timezone.utc); expected values are written literally.
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from routing import alias_report  # noqa: E402
import build_config as bc  # noqa: E402

PEAK = {"days": ["mon", "tue", "wed", "thu", "fri"], "hours": [["01:00", "04:00"], ["06:00", "10:00"]]}
# 2026-12-10 is a Thursday.
PEAK_TIME = datetime(2026, 12, 10, 2, 0, tzinfo=timezone.utc)
OFFPEAK_TIME = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
BORDER_PEAK = datetime(2026, 12, 10, 3, 59, tzinfo=timezone.utc)
BORDER_OFFPEAK = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
WEEKEND_TIME = datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc)  # Saturday


def routing() -> dict:
    return {
        "profile": "go",
        "offpeak_aliases": ["executor", "claude-sonnet-5-5"],
        "peak": copy.deepcopy(PEAK),
        "aliases": {
            "planner": {"chain": ["kimi-k3.1-pro", "glm-5.4"], "use": "planning"},
            "executor": {
                "chain": ["step-5", "minimax-m4"],
                "offpeak_chain": ["deepseek-v4.1-flash", "step-5", "minimax-m4"],
                "use": "writing code",
            },
            "claude-sonnet-5-5": {
                "chain": ["step-5", "minimax-m4"],
                "offpeak_chain": ["deepseek-v4.1-flash", "step-5", "minimax-m4"],
                "use": "writing code",
            },
            "trivial": {"chain": ["hy4-flash"], "use": "titles, commits, short summaries"},
        },
    }


class AliasReportTests(unittest.TestCase):
    def test_peak_uses_normal_chain(self) -> None:
        self.assertEqual(
            alias_report(routing(), PEAK_TIME),
            {
                "version": 1,
                "profile": "go",
                "aliases": {
                    "planner": {"model": "kimi-k3.1-pro", "fallbacks": ["glm-5.4"], "offpeak": False, "use": "planning"},
                    "executor": {"model": "step-5", "fallbacks": ["minimax-m4"], "offpeak": False, "use": "writing code"},
                    "claude-sonnet-5-5": {"model": "step-5", "fallbacks": ["minimax-m4"], "offpeak": False, "use": "writing code"},
                    "trivial": {"model": "hy4-flash", "fallbacks": [], "offpeak": False, "use": "titles, commits, short summaries"},
                },
            },
        )

    def test_offpeak_swaps_only_aliases_with_offpeak_group(self) -> None:
        self.assertEqual(
            alias_report(routing(), OFFPEAK_TIME),
            {
                "version": 1,
                "profile": "go",
                "aliases": {
                    "planner": {"model": "kimi-k3.1-pro", "fallbacks": ["glm-5.4"], "offpeak": False, "use": "planning"},
                    "executor": {
                        "model": "deepseek-v4.1-flash",
                        "fallbacks": ["step-5", "minimax-m4"],
                        "offpeak": True,
                        "use": "writing code",
                    },
                    "claude-sonnet-5-5": {
                        "model": "deepseek-v4.1-flash",
                        "fallbacks": ["step-5", "minimax-m4"],
                        "offpeak": True,
                        "use": "writing code",
                    },
                    "trivial": {"model": "hy4-flash", "fallbacks": [], "offpeak": False, "use": "titles, commits, short summaries"},
                },
            },
        )

    def test_window_borders(self) -> None:
        peak = alias_report(routing(), BORDER_PEAK)["aliases"]["executor"]
        self.assertEqual(peak, {"model": "step-5", "fallbacks": ["minimax-m4"], "offpeak": False, "use": "writing code"})
        offpeak = alias_report(routing(), BORDER_OFFPEAK)["aliases"]["executor"]
        self.assertEqual(
            offpeak,
            {"model": "deepseek-v4.1-flash", "fallbacks": ["step-5", "minimax-m4"], "offpeak": True, "use": "writing code"},
        )

    def test_weekend_is_offpeak(self) -> None:
        report = alias_report(routing(), WEEKEND_TIME)["aliases"]
        self.assertTrue(report["executor"]["offpeak"])
        self.assertEqual(report["executor"]["model"], "deepseek-v4.1-flash")
        self.assertFalse(report["planner"]["offpeak"])

    def test_free_model_leads_the_offpeak_chain(self) -> None:
        data = {
            "profile": "ember-sub",
            "offpeak_aliases": ["fast"],
            "peak": copy.deepcopy(PEAK),
            "aliases": {
                "fast": {
                    "chain": ["muse-ember", "step-5"],
                    "offpeak_chain": ["muse-ember", "deepseek-v4.1-flash", "step-5"],
                    "use": "subagents and quick tasks",
                }
            },
        }
        self.assertEqual(
            alias_report(data, OFFPEAK_TIME)["aliases"]["fast"],
            {"model": "muse-ember", "fallbacks": ["deepseek-v4.1-flash", "step-5"], "offpeak": True, "use": "subagents and quick tasks"},
        )
        self.assertEqual(
            alias_report(data, PEAK_TIME)["aliases"]["fast"],
            {"model": "muse-ember", "fallbacks": ["step-5"], "offpeak": False, "use": "subagents and quick tasks"},
        )

    def test_old_routing_without_aliases(self) -> None:
        old = {"profile": "go", "offpeak_aliases": [], "peak": copy.deepcopy(PEAK)}
        self.assertEqual(alias_report(old, PEAK_TIME), {"version": 1, "profile": "go", "aliases": {}})

    def test_empty_none_and_junk_routing(self) -> None:
        for data in ({}, None, "junk", 42):
            with self.subTest(data=data):
                self.assertEqual(alias_report(data, PEAK_TIME), {"version": 1, "profile": None, "aliases": {}})

    def test_non_dict_aliases_and_non_str_profile(self) -> None:
        self.assertEqual(
            alias_report({"profile": "go", "aliases": ["executor"]}, PEAK_TIME),
            {"version": 1, "profile": "go", "aliases": {}},
        )
        report = alias_report({"profile": 7, "aliases": {"only": {"chain": ["step-5"], "use": "writing code"}}}, PEAK_TIME)
        self.assertEqual(
            report,
            {"version": 1, "profile": None, "aliases": {"only": {"model": "step-5", "fallbacks": [], "offpeak": False, "use": "writing code"}}},
        )

    def test_malformed_entries_are_skipped_and_never_leak(self) -> None:
        data = {
            "profile": "go",
            "offpeak_aliases": [],
            "peak": {},
            "aliases": {
                "only": {"chain": ["step-5", "minimax-m4"]},
                "notadict": ["step-5"],
                "nullentry": None,
                "emptychain": {"chain": []},
                "nochain": {"use": "writing code"},
                "chainstring": {"chain": "step-5"},
                "chainint": {"chain": ["step-5", 7]},
                "chainblank": {"chain": [""]},
                "leaky": {
                    "chain": ["step-5"],
                    "use": "writing code",
                    "api_base": "https://example.invalid",
                    "api_key": "os.environ/SECRET_KEY",
                    "extra": 1,
                },
            },
        }
        report = alias_report(data, PEAK_TIME)
        self.assertEqual(
            report,
            {
                "version": 1,
                "profile": "go",
                "aliases": {
                    "only": {"model": "step-5", "fallbacks": ["minimax-m4"], "offpeak": False, "use": ""},
                    "leaky": {"model": "step-5", "fallbacks": [], "offpeak": False, "use": "writing code"},
                },
            },
        )
        dumped = json.dumps(report)
        for secret in ("api_base", "api_key", "SECRET_KEY", "example.invalid"):
            self.assertNotIn(secret, dumped)

    def test_malformed_peak_data_reports_no_swap(self) -> None:
        data = routing()
        data["peak"] = {"days": ["thu"], "hours": [["bad", "04:00"]]}
        report = alias_report(data, PEAK_TIME)  # Thursday 02:00 would be peak for a good window
        self.assertEqual(
            report["aliases"]["executor"],
            {"model": "step-5", "fallbacks": ["minimax-m4"], "offpeak": False, "use": "writing code"},
        )

    def test_auto_alias_report_is_model_null_with_routes_to(self) -> None:
        data = routing()
        data["aliases"]["auto"] = {
            "routes_to": ["planner", "executor", "fast", "trivial"],
            "use": "proxy picks the tier per request (planner, executor, fast, trivial)",
            "api_key": "must-not-leak",
        }
        for now in (PEAK_TIME, OFFPEAK_TIME):
            with self.subTest(now=now):
                self.assertEqual(
                    alias_report(data, now)["aliases"]["auto"],
                    {
                        "model": None,
                        "fallbacks": [],
                        "offpeak": False,
                        "use": "proxy picks the tier per request (planner, executor, fast, trivial)",
                        "routes_to": ["planner", "executor", "fast", "trivial"],
                    },
                )
        self.assertNotIn("api_key", json.dumps(alias_report(data, PEAK_TIME)))
        self.assertNotIn("must-not-leak", json.dumps(alias_report(data, PEAK_TIME)))

    def test_auto_alias_with_bad_routes_to_is_skipped(self) -> None:
        for bad in (None, [], "planner", [7], [""], 42):
            data = routing()
            data["aliases"]["auto"] = {"routes_to": bad, "use": "pick"}
            with self.subTest(bad=bad):
                self.assertNotIn("auto", alias_report(data, PEAK_TIME)["aliases"])

    def test_auto_alias_without_valid_chain_stays_skipped(self) -> None:
        # old routing.json (no chain, no routes_to) keeps today's behaviour
        data = routing()
        data["aliases"]["auto"] = {"use": "pick"}
        self.assertNotIn("auto", alias_report(data, PEAK_TIME)["aliases"])

    def test_malformed_chain_with_routes_to_stays_skipped(self) -> None:
        # The route-shaped alias is only for an entry with valid routes_to and
        # NO chain. A supplied-but-malformed chain (empty, non-list, or
        # mixed-type) is skipped as before, however good routes_to looks.
        for bad_chain in ([], "planner", [7], ["planner", 7], [""]):
            data = routing()
            data["aliases"]["auto"] = {
                "chain": bad_chain,
                "routes_to": ["planner", "executor"],
                "use": "pick",
            }
            with self.subTest(bad_chain=bad_chain):
                self.assertNotIn("auto", alias_report(data, PEAK_TIME)["aliases"])

    def test_absent_and_null_chain_with_routes_to_still_route_shape(self) -> None:
        for entry in (
            {"routes_to": ["planner"], "use": "pick"},
            {"chain": None, "routes_to": ["planner"], "use": "pick"},
        ):
            data = routing()
            data["aliases"]["auto"] = entry
            with self.subTest(entry=entry):
                self.assertEqual(
                    alias_report(data, PEAK_TIME)["aliases"]["auto"],
                    {"model": None, "fallbacks": [], "offpeak": False,
                     "use": "pick", "routes_to": ["planner"]},
                )


def spec() -> dict:
    return {
        "catalog": {
            "kimi-k3.1-pro": {"model": "opencode_go/kimi-k3.1-pro", "api_key": "os.environ/OPENCODE_API_KEY"},
            "glm-5.4": {"model": "opencode_go/glm-5.4", "api_key": "os.environ/OPENCODE_API_KEY"},
            "step-5": {"model": "opencode_go/step-5", "api_key": "os.environ/OPENCODE_API_KEY"},
            "minimax-m4": {"model": "opencode_go/minimax-m4", "api_key": "os.environ/OPENCODE_API_KEY"},
            "deepseek-v4.1-flash": {"model": "opencode_go/deepseek-v4.1-flash", "api_key": "os.environ/OPENCODE_API_KEY"},
            "muse-ember": {
                "model": "openai/muse-ember-1.1",
                "api_base": "https://api.meta.ai/v1",
                "api_key": "os.environ/META_MODEL_API_KEY",
            },
            "hy4-flash": {"model": "opencode_go/hy4-flash", "api_key": "os.environ/OPENCODE_API_KEY"},
        },
        "profiles": {
            "test": {
                "planner": ["kimi-k3.1-pro", "glm-5.4"],
                "executor": ["step-5", "minimax-m4"],
                "fast": ["muse-ember", "step-5", "minimax-m4"],
                "trivial": ["hy4-flash"],
            }
        },
        "offpeak": {
            "model": "deepseek-v4.1-flash",
            "tiers": ["executor", "fast"],
            "free": ["muse-ember"],
            "peak": copy.deepcopy(PEAK),
        },
        "claude_aliases": {
            "claude-opus-5-5": "planner",
            "claude-sonnet-5-5": "executor",
            "claude-haiku-5-5": "fast",
        },
    }


class RoutingDataTests(unittest.TestCase):
    def test_routing_data_literal_and_old_keys_unchanged(self) -> None:
        self.assertEqual(
            bc.routing_data(spec(), "test"),
            {
                "profile": "test",
                "offpeak_aliases": ["executor", "fast", "claude-sonnet-5-5", "claude-haiku-5-5"],
                "peak": {"days": ["mon", "tue", "wed", "thu", "fri"], "hours": [["01:00", "04:00"], ["06:00", "10:00"]]},
                "aliases": {
                    "planner": {"chain": ["kimi-k3.1-pro", "glm-5.4"], "use": "planning"},
                    "executor": {
                        "chain": ["step-5", "minimax-m4"],
                        "offpeak_chain": ["deepseek-v4.1-flash", "step-5", "minimax-m4"],
                        "use": "writing code",
                    },
                    "fast": {
                        "chain": ["muse-ember", "step-5", "minimax-m4"],
                        "offpeak_chain": ["muse-ember", "deepseek-v4.1-flash", "step-5", "minimax-m4"],
                        "use": "subagents and quick tasks",
                    },
                    "trivial": {"chain": ["hy4-flash"], "use": "titles, commits, short summaries"},
                    "claude-opus-5-5": {"chain": ["kimi-k3.1-pro", "glm-5.4"], "use": "planning"},
                    "claude-sonnet-5-5": {
                        "chain": ["step-5", "minimax-m4"],
                        "offpeak_chain": ["deepseek-v4.1-flash", "step-5", "minimax-m4"],
                        "use": "writing code",
                    },
                    "claude-haiku-5-5": {
                        "chain": ["muse-ember", "step-5", "minimax-m4"],
                        "offpeak_chain": ["muse-ember", "deepseek-v4.1-flash", "step-5", "minimax-m4"],
                        "use": "subagents and quick tasks",
                    },
                },
            },
        )

    def test_aliases_contain_no_upstream_params(self) -> None:
        dumped = json.dumps(bc.routing_data(spec(), "test")["aliases"])
        for forbidden in ("os.environ", "api_base", "http"):
            self.assertNotIn(forbidden, dumped)

    def test_describe_keeps_the_claude_code_notes(self) -> None:
        with patch.object(bc, "is_peak", return_value=True):
            text = bc.describe(spec(), "test", "test")
        for note in (
            "[planning (Opus in Claude Code)]",
            "[writing code (Sonnet in Claude Code)]",
            "[subagents and quick tasks (Haiku)]",
            "[titles, commits, short summaries]",
        ):
            self.assertIn(note, text)


def auto_spec() -> dict:
    """Minimal valid spec with the real auto_route block, for build_config tests."""
    data = spec()
    data["auto_route"] = copy.deepcopy(
        yaml.safe_load((ROOT / "profiles.yaml").read_text(encoding="utf-8"))["auto_route"]
    )
    data["context_window_fallbacks"] = {"executor": "planner"}
    return data


class AutoBuildTests(unittest.TestCase):
    def test_auto_group_same_chain_as_executor(self) -> None:
        cfg = bc.build(auto_spec(), "test")
        names = {entry["model_name"]: entry for entry in cfg["model_list"]}
        self.assertIn("auto", names)
        self.assertEqual(names["auto"]["litellm_params"]["model"], "opencode_go/step-5")  # executor primary
        self.assertNotIn("auto@offpeak", names)
        self.assertIn({"auto": ["minimax-m4"]}, cfg["litellm_settings"]["fallbacks"])

    def test_context_fallbacks_cover_offpeak_and_auto(self) -> None:
        ctx = bc.build(auto_spec(), "test")["litellm_settings"]["context_window_fallbacks"]
        self.assertIn({"executor": ["planner"]}, ctx)
        self.assertIn({"executor@offpeak": ["planner"]}, ctx)
        self.assertIn({"claude-sonnet-5-5@offpeak": ["claude-opus-5-5"]}, ctx)
        self.assertIn({"auto": ["planner"]}, ctx)

    def test_no_auto_route_block_means_no_auto_anywhere(self) -> None:
        plain = spec()
        plain["context_window_fallbacks"] = {"executor": "planner"}
        cfg = bc.build(plain, "test")
        names = {entry["model_name"] for entry in cfg["model_list"]}
        self.assertNotIn("auto", names)
        for grouping in ("fallbacks", "context_window_fallbacks"):
            self.assertNotIn("auto", json.dumps(cfg["litellm_settings"][grouping]))
        data = bc.routing_data(plain, "test")
        self.assertNotIn("auto_route", data)
        self.assertNotIn("auto", data["aliases"])

    def test_routing_data_carries_auto_route_and_alias(self) -> None:
        data = bc.routing_data(auto_spec(), "test")
        self.assertIn("auto_route", data)
        self.assertEqual(data["auto_route"]["planner_context_tokens"], 800000)
        self.assertEqual(
            data["aliases"]["auto"],
            {"routes_to": ["planner", "executor", "fast", "trivial"],
             "use": "proxy picks the tier per request (planner, executor, fast, trivial)"},
        )

    def test_describe_shows_one_auto_line(self) -> None:
        with patch.object(bc, "is_peak", return_value=True):
            text = bc.describe(auto_spec(), "test", "test")
        auto_lines = [line for line in text.splitlines() if line.strip().startswith("auto ")]
        self.assertEqual(len(auto_lines), 1)
        self.assertIn("planner", auto_lines[0])

    def test_invalid_auto_route_block_exits(self) -> None:
        bad = auto_spec()
        bad["auto_route"] = {"small_context_tokens": 1}
        with self.assertRaises(SystemExit):
            bc.build(bad, "test")
        with self.assertRaises(SystemExit):
            bc.routing_data(bad, "test")

    def test_null_auto_route_block_exits(self) -> None:
        # A present `auto_route:` with no value is an authoring mistake, not
        # "feature off": both build and routing_data must reject null.
        bad = spec()
        bad["auto_route"] = None
        with self.assertRaises(SystemExit):
            bc.build(bad, "test")
        with self.assertRaises(SystemExit):
            bc.routing_data(bad, "test")

    def test_auto_name_is_reserved_in_catalog_and_claude_aliases(self) -> None:
        for mutate in (
            lambda d: d["catalog"].__setitem__("auto", {"model": "opencode_go/step-5"}),
            lambda d: d["claude_aliases"].__setitem__("auto", "planner"),
        ):
            bad = auto_spec()
            mutate(bad)
            with self.subTest(bad=bad["catalog"].keys()):
                with self.assertRaises(SystemExit):
                    bc.build(bad, "test")


if __name__ == "__main__":
    unittest.main()
