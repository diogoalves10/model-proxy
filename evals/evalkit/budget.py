"""Budget (quota) guard for the eval harness.

Runs before every batch (see the runner). It executes
``scripts/usage.ps1 -Raw`` and inspects the three windows
(rolling/weekly/monthly). The run stops when the monthly percent
reaches the threshold, when any window's status is not ``"ok"``, or
when the usage cannot be read at all (never continue blind).

Note: retries inside a batch do not bypass this guard, but usage can
grow by at most one batch after a check (the guard only samples
between batches).

All failure reasons are short fixed strings: the raw output of the
usage script is never included (it could contain secrets or noise).
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "BudgetUnreadable",
    "GuardResult",
    "validate_max_month_percent",
    "parse_usage",
    "parse_usage_text",
    "default_run_usage",
    "check_budget",
    "BudgetGuard",
]

_WINDOWS = ("rolling", "weekly", "monthly")
_USAGE_TIMEOUT_S = 60


class BudgetUnreadable(Exception):
    """The usage reading could not be obtained (missing/timeout/bad exit)."""


@dataclass(frozen=True)
class GuardResult:
    """Outcome of a budget check. ``ok`` False means: stop the run."""

    ok: bool
    reason: str
    monthly_percent: float | None = None


def validate_max_month_percent(n: object) -> float:
    """Validate a ``--max-month-percent`` value: ``0 < n <= 100``."""
    if isinstance(n, bool) or not isinstance(n, (int, float)):
        raise ValueError("max month percent must be a number")
    try:
        value = float(n)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("max month percent must be a number") from exc
    if not math.isfinite(value):
        raise ValueError("max month percent must be finite")
    if not (0.0 < value <= 100.0):
        raise ValueError("max month percent must satisfy 0 < n <= 100")
    return value


def _bad(reason: str) -> GuardResult:
    return GuardResult(ok=False, reason=reason, monthly_percent=None)


def _percent_invalid(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return True
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return True
    return not math.isfinite(number) or number < 0


def parse_usage(data: object, max_month_percent: float = 70) -> GuardResult:
    """Validate a parsed usage payload. Never raises for bad data."""
    threshold = validate_max_month_percent(max_month_percent)
    if not isinstance(data, dict):
        return _bad("usage data is not an object")
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return _bad("usage.usage is missing or not an object")
    percents: dict[str, float] = {}
    for window in _WINDOWS:
        entry = usage.get(window)
        if not isinstance(entry, dict):
            return _bad(f"usage.{window} is missing or not an object")
        status = entry.get("status")
        if status != "ok":
            return _bad(f"usage.{window}.status is not ok")
        if "percent" not in entry:
            return _bad(f"usage.{window}.percent is missing")
        percent = entry["percent"]
        if _percent_invalid(percent):
            return _bad(
                f"usage.{window}.percent is not a finite non-negative number"
            )
        percents[window] = float(percent)
    monthly = percents["monthly"]
    if monthly >= threshold:
        return GuardResult(
            ok=False,
            reason=f"monthly usage {monthly:g}% >= limit {threshold:g}%",
            monthly_percent=monthly,
        )
    return GuardResult(ok=True, reason="ok", monthly_percent=monthly)


def parse_usage_text(text: object, max_month_percent: float = 70) -> GuardResult:
    """Parse raw usage-script output, then validate it (see ``parse_usage``)."""
    threshold = validate_max_month_percent(max_month_percent)
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError:
            return _bad("usage output is not valid UTF-8")
    if not isinstance(text, str) or not text.strip():
        return _bad("usage output is empty")
    try:
        data = json.loads(text)
    except ValueError:
        return _bad("usage output is not valid JSON")
    return parse_usage(data, threshold)


def default_run_usage(root: str | Path) -> dict:
    """Run ``scripts/usage.ps1 -Raw`` and return the parsed JSON object.

    Raises ``BudgetUnreadable`` (with a short reason, no raw output) on a
    missing powershell/script, non-zero exit, timeout, or invalid JSON.
    """
    base = Path(root)
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if powershell is None:
        raise BudgetUnreadable("powershell not found")
    script = base / "scripts" / "usage.ps1"
    if not script.is_file():
        raise BudgetUnreadable("scripts/usage.ps1 not found")
    try:
        proc = subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-Raw",
            ],
            cwd=str(base),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_USAGE_TIMEOUT_S,
        )
    except FileNotFoundError:
        raise BudgetUnreadable("powershell not found") from None
    except subprocess.TimeoutExpired:
        raise BudgetUnreadable("usage script timed out") from None
    except OSError as exc:
        raise BudgetUnreadable(f"usage script could not run ({type(exc).__name__})") from None
    if proc.returncode != 0:
        raise BudgetUnreadable("usage script failed (non-zero exit)")
    output = proc.stdout or ""
    if not output.strip():
        raise BudgetUnreadable("usage output is empty")
    try:
        data = json.loads(output)
    except ValueError:
        raise BudgetUnreadable("usage output is not valid JSON") from None
    return data


def check_budget(
    *,
    max_month_percent: float = 70,
    runner: Callable | None = None,
    root: str | Path | None = None,
) -> GuardResult:
    """Run the guard once. ``runner`` (injectable for tests) returns the
    parsed usage dict (or raw text), or raises ``BudgetUnreadable``."""
    threshold = validate_max_month_percent(max_month_percent)
    if runner is None:
        if root is None:
            raise ValueError("check_budget needs a runner or a root directory")
        runner = lambda: default_run_usage(root)  # noqa: E731
    try:
        data = runner()
    except BudgetUnreadable as exc:
        reason = str(exc).strip() or "usage unreadable"
        return GuardResult(
            ok=False, reason=f"usage unreadable: {reason}", monthly_percent=None
        )
    except Exception as exc:  # a broken runner must still stop blind runs
        return GuardResult(
            ok=False,
            reason=f"usage unreadable: runner raised {type(exc).__name__}",
            monthly_percent=None,
        )
    if isinstance(data, (str, bytes)):
        return parse_usage_text(data, threshold)
    return parse_usage(data, threshold)


class BudgetGuard:
    """Reusable guard: holds the threshold and the usage runner.

    ``runner`` is a zero-argument callable returning the parsed usage
    dict (or raw text); the default runs ``scripts/usage.ps1`` under
    ``root``.
    """

    def __init__(
        self,
        max_month_percent: float = 70,
        runner: Callable | None = None,
        *,
        root: str | Path | None = None,
    ) -> None:
        self.max_month_percent = validate_max_month_percent(max_month_percent)
        self.runner = runner
        self.root = root

    def check(self) -> GuardResult:
        """Run one budget check with this guard's settings."""
        return check_budget(
            max_month_percent=self.max_month_percent,
            runner=self.runner,
            root=self.root,
        )

    __call__ = check
