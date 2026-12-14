"""Tests for routing.alias_report and build_config.routing_data (task A1).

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


if __name__ == "__main__":
    unittest.main()
