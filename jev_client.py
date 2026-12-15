"""Optional Jev (TypeSafe AI) classifier in front of the `auto` rules.

UNVERIFIED ADAPTER: there is no network access here and the official Jev docs
cannot be read, so the exact request/response format is not confirmed. The
only facts used are from docs/history/PLAN.md 2.3: early access at
console.typesafe.ai, endpoint POST https://api.typesafe.ai/v1/systemone,
model jev-latest, a "decision model" that takes a state (text/JSON) plus typed
questions and returns structured values with probabilities, and typed
questions such as `task_type: enum[plan, orchestrate, execute, trivial]`,
`complexity: enum[low, medium, high]`, `needs_long_context: bool`. The
payload/response shape in `_build_payload`/`_parse_response` is therefore a
best-effort guess kept in ONE small adapter, marked unverified: do not spread
it elsewhere, and fix it only after reading the official docs.

Off by default, doubly gated: the `jev` block under `auto_route` in
profiles.yaml (copied to routing.json) must set `enabled: true` AND the
`JEV_API_KEY` environment variable must be set. With either missing this
client makes NO network call ever (proved by tests).

Only a short summary is sent: the last real user message cut to a limit, the
number of tools and the estimated context size. Never the system prompt, tool
results or file content. Key-like strings, e-mails and user paths are redacted
before sending.

Hard limit 300 ms: a timeout, an error, an unknown value or a confidence
below the threshold all fall back to the rule-based router. A circuit breaker
stops trying for a while after repeated failures. This module never raises and
stays free of LiteLLM imports so it can be unit tested with fake answers.

`classify(...)` returns `(tier, source)` where source is "jev" when Jev chose
the tier and "rules" when the caller should use the rules. Token count and
tool count come from the caller (auto_route's analysis), so this module stays
decoupled from request parsing.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Tuple

API_URL = "https://api.typesafe.ai/v1/systemone"
MODEL = "jev-latest"
TIERS = ("planner", "executor", "fast", "trivial")
TASK_TYPES = ("plan", "orchestrate", "execute", "trivial")
DEFAULT_LIMIT_CHARS = 500
DEFAULT_TIMEOUT_MS = 300
HARD_TIMEOUT_MS = 300
DEFAULT_MIN_CONFIDENCE = 0.7
DEFAULT_FAILURE_THRESHOLD = 5
DEFAULT_COOLDOWN_SECONDS = 60.0

# --- privacy redaction -------------------------------------------------------
# Order matters: emails and paths before the generic Bearer/key-like patterns
# so a secret inside a path is still masked. Placeholders only, never the
# original text.
# \w is Unicode-aware for str patterns (Python 3 default), so accented
# local parts (e.g. "josé@...") are matched too.
_EMAIL_RE = re.compile(
    r"[\w.+-]+@(?:[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)"
)
# Windows paths: segments may contain spaces (e.g. "Alice Smith", "Program
# Files"). A space-bearing segment is only consumed when a separator follows
# it, or when the final segment ends in a dotted name (file.txt) or reaches
# the end of the text; a space-bearing final segment before prose is not
# consumed, so following words survive. Both "\" and "/" separators match.
_SEG = r"[^\s\\/\"'<>|]+"
# Bounded space-bearing segments: an unbounded "(?: SEG)*" backtracks
# cubically on repeated separators ("foo bar\" * 400 took ~0.35 s) because
# the engine retries every word count at every position. Two words per
# segment ("Alice Smith", "Program Files") covers the real cases.
_SPACE_SEG = _SEG + r"(?: " + _SEG + r"){0,2}"
_SPACE_SEG_LTD = _SPACE_SEG
_SEG_DOT = r"[^\s\\/\"'<>|]*\.[A-Za-z0-9]{1,10}"
_FINAL_EXT = r"(?:" + _SEG + r" ){0,2}" + _SEG_DOT
_WIN_DRIVE = r"(?i)\b[A-Za-z]:[\\/]+"
_WIN_PATH_RE = re.compile(
    _WIN_DRIVE + r"(?:"
    + r"(?:" + _SPACE_SEG + r"[\\/]+)*" + _FINAL_EXT + r"(?=[\s\"'<>)\]};,:.!?]|$)"
    + r"|(?:" + _SPACE_SEG + r"[\\/]+)+" + _SPACE_SEG + r"(?=$|[\"'\n\r])"
    + r"|(?:" + _SPACE_SEG + r"[\\/]+)+" + r"(?=$|[\s\"'<>])"
    + r"|(?:" + _SPACE_SEG + r"[\\/]+)*" + _SEG
    + r")"
)
# Drive-less Windows paths ("Users\alice\secret.txt", "Users/alice/x.py"):
# backslash form (any segment count); forward-slash form only with at least
# two separators and a dotted final segment, so prose like "read/write" and
# dates ("2026/12/15") survive.
_WIN_REL_PATH_RE = re.compile(
    r"(?<![\w.:/~-])"
    r"(?:"
    + r"(?:" + _SEG + r"\\){1,8}" + _SPACE_SEG_LTD + r"(?=$|[\"'\n\r])"
    + r"|(?:" + _SEG + r"[\\/]+){1,8}" + _SEG_DOT + r"(?=[\s\"'<>)\]};,:.!?]|$)"
    + r")"
)


def _mask_rel_paths(text: str) -> str:
    """Mask drive-less relative paths, keeping any prose lead-in and tail.

    A match may start at any word boundary before the path (space-bearing
    segments) and its last segment may annex following prose words. Trim
    the span from the left while a shorter suffix still matches and still
    contains a separator, then cut the trailing prose word(s) past the last
    separator when the final segment has no file extension.
    """
    out = text
    # Bound iterations by the separator count in the window: each match
    # contains at least one "\" or "/" that is replaced, so this cap stays
    # linear in the (already window-bounded) input size while never stopping
    # after 10 matches (the old range(10) leaked the remaining paths).
    # Scanning resumes right after each replacement (pos) instead of
    # restarting at 0, so the total search cost stays linear in the window
    # too (restarting per match is quadratic on inputs like "foo bar\\"
    # repeated, which the adversarial timing tests cover).
    sep_bound = out.count("\\") + out.count("/") + 1
    pos = 0
    for _ in range(sep_bound):
        m = _WIN_REL_PATH_RE.search(out, pos)
        if not m:
            break
        start, end = m.start(), m.end()
        # Left trim: keep dropping the first word while the remainder still
        # matches as a path ending exactly here (same end).
        while True:
            span = out[start:end]
            space = span.find(" ")
            if space == -1:
                break
            sub = _WIN_REL_PATH_RE.match(out, start + space + 1)
            if sub and sub.end() == end and ("\\" in sub.group(0) or "/" in sub.group(0)):
                start = start + space + 1
                continue
            break
        span = out[start:end]
        # Right trim: a dotted final segment ends the path; otherwise the
        # last word after the final separator is prose, not part of it.
        if "\\" in span or "/" in span:
            if "." not in span.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]:
                words = span.split(" ")
                if len(words) > 1:
                    end -= len(words[-1]) + 1
        out = out[:start] + "[path]" + out[end:]
        pos = start + len("[path]")
    return out
# Secret keyword/value forms. Quotes are optional around the keyword and
# around the value, and the value may hug the separator (`"k":"v"`), so
# JSON/YAML forms like `{"api_key": "abc..."}`, `'api_key': 'abc...'` and
# `'"password" is "hunter2"'` are masked too. Group 2 is the separator kept
# verbatim; the mask is always "[redacted]" (a trailing quote of the value
# is dropped with it). The token after an explicit secret keyword is masked
# regardless of digit/length: a short plain-word value ("password hunter",
# "secret abcdefgh") is still a secret when the keyword says so. False
# positives like "the secret sauce recipe" are preferable to leaks, so the
# bare form masks the next token unconditionally. (`key` alone is kept out
# of the bare form: "key thing"-style prose is common and `key` by itself
# is too generic; keyword colon/equals and "key is ..." forms still mask.)
# No leading \b on the secret-keyword patterns below: "_" is a word
# character, so \b can never match the keyword inside compound env-style
# names such as "client_secret=...", "JEV_API_KEY=...", "OPENCODE_API_KEY ..."
# or "refresh_token=...". The keyword may therefore follow "_" or other
# alphanumerics; any prefix ("JEV_", "OPENCODE_", "my_") stays outside the
# match. A keyword glued to more letters ("tokenizer", "passwords") still
# cannot match, because a separator (_QUOTED_KEYVAL_RE) or whitespace
# (_BARE_SECRET_RE) must follow the keyword.
_Q = r"[\"']?"
_SECRET_KW = (
    r"client[\s_-]?secret|secret(?:\s+key)?|password|passwd|token|access[\s_-]?token"
    r"|api[\s_-]?key|apikey|key|senha"
)
# Bare "<keyword> <value>" keywords: the explicit secret words, without the
# bare generic "key" (see above).
_BARE_SECRET_KW = (
    r"client[\s_-]?secret|secret(?:\s+key)?|password|passwd|access[\s_-]?token|token"
    r"|api[\s_-]?key|apikey|senha"
)
_BARE_SECRET_RE = re.compile(
    r"(?i)(" + _BARE_SECRET_KW + r")(\s+)(?!is\b)(\S+)"
)
_QUOTED_KEYVAL_RE = re.compile(
    r"(?i)(" + _Q + r"(?:" + _SECRET_KW + r")" + _Q + r")"
    r"(\s*[:=]\s*|\s+is\s*:?\s+)(" + _Q + r"\S+" + _Q + r")"
)
_IS_SECRET_RE = _QUOTED_KEYVAL_RE
# A quoted value is masked up to its closing quote, spaces included
# (`"password": "correct horse battery"`); `\\S+` above would stop at the
# first space.
_QUOTED_PHRASE_RE = re.compile(
    r"(?i)((?:" + _SECRET_KW + r")" + _Q + r"(?:\s*[:=]\s*|\s+is\s*:?\s+|\s+))"
    r"(?:\"[^\"\r\n]*\"|'[^'\r\n]*')"
)
# Looser joins: a keyword with a suffix ("secret-code is X"), "_is_" /
# "-is-" as the separator, and the Portuguese copula ("senha e X").
_LOOSE_SECRET_RE = re.compile(
    r"(?i)((?:" + _BARE_SECRET_KW + r")(?:[_-]\w{1,20})?"
    r"(?:[_-]is[_-]|\s+(?:is|e|\u00e9)\s*:?\s+|\s*[:=]\s*))\S+"
)
# Safety net for secrets no keyword announces: a long token that mixes
# letters and digits. It also hides commit hashes and long ids, which the
# classifier does not need.
_LONG_MIXED_RE = re.compile(
    r"(?<![A-Za-z0-9_+=-])(?=[A-Za-z_+=-]*[0-9])(?=[0-9_+=-]*[A-Za-z])[A-Za-z0-9_+=-]{20,}"
)
# Dot-relative paths ("./secret", "../secret", "./a/b.txt"): masked with or
# without an extension. The lookbehind keeps URL/word dots out; a plain
# "read/write" (no leading ./ or ../) is NOT matched and survives as prose.
_DOT_REL_PATH_RE = re.compile(
    r"(?<![\w.:/~-])(?:\.{1,2}/)+(?:[^\s\"'<>|/]+/)*[^\s\"'<>|/]+"
)
_UNC_PATH_RE = re.compile(r"\\\\[^\s\"'<>|]+")
_HOME_PATH_RE = re.compile(r"~[A-Za-z0-9._-]*(?:/[^\s\"'<>]+)+")
_POSIX_PATH_RE = re.compile(r"(?<![\w.:/~-])/(?:[^\s\"'<>]+/)+[^\s\"'<>]+")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/\-]{8,}")
# No leading \b on the keyword alternatives either (same reason: the
# keyword in "client_secret=..." / "JEV_API_KEY=..." is preceded by "_").
# The key-shape alternatives (sk-, ghp_, ...) keep their \b.
_KEY_LIKE_RE = re.compile(
    r"(?i)(?:\b(?:sk-[A-Za-z0-9_\-]{8,}|sk_(?:live|test)_[A-Za-z0-9_\-]{8,}"
    r"|ghp_[A-Za-z0-9]{8,}|gho_[A-Za-z0-9]{8,}"
    r"|github_pat_[A-Za-z0-9_]{8,}|AKIA[A-Z0-9]{16}|AIza[A-Za-z0-9_\-]{10,}"
    r"|xox[baprs]-[A-Za-z0-9\-]{8,})"
    r"|client[\s_-]?secret\s*[:=]\s*\S+|api[_-]?key\s*[:=]\s*\S+"
    r"|password\s*[:=]\s*\S+|secret\s*[:=]\s*\S+|token\s*[:=]\s*\S+"
    r"|senha\s*[:=]\s*\S+)"
)
_URL_CRED_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)[^\s\"'@/:]+(?::[^\s\"'@/]+)?@[^\s\"'/]+")


# Input window for redaction: a small multiple of `limit`. Regexes cost at
# least linear time in the scanned text, so a large paste must never be
# scanned whole (a 50 KB paste would block the proxy for minutes on the
# old unbounded patterns).
_WINDOW_MULTIPLE = 6


def _window(text: str, limit: int) -> str:
    """Cut `text` to a bounded window, dropping the last partial token.

    The window is `_WINDOW_MULTIPLE * limit` characters; when the text is
    longer, everything from the last whitespace/`/`/`\\` in the window
    onwards is dropped as well, so a secret split by the cut cannot leak a
    partial value (the tokens that survive are whole).
    """
    cap = _WINDOW_MULTIPLE * limit
    if len(text) <= cap:
        return text
    cut = text[:cap]
    last = max(cut.rfind(" "), cut.rfind("\n"), cut.rfind("\r"), cut.rfind("\t"),
               cut.rfind("/"), cut.rfind("\\"))
    if last > 0:
        cut = cut[:last]
    return cut


def redact(text: Any, limit: int = DEFAULT_LIMIT_CHARS) -> str:
    """Mask e-mails, user paths and key-like strings; cut to `limit` chars.

    Runs on a bounded window (see `_window`): the patterns never see more
    than `_WINDOW_MULTIPLE * limit` characters, so cost stays linear in the
    limit, and the last token at the cut is dropped whole.
    """
    if not isinstance(text, str):
        return ""
    try:
        lim = int(limit)
    except Exception:  # noqa: BLE001
        lim = DEFAULT_LIMIT_CHARS
    lim = lim if lim > 0 else DEFAULT_LIMIT_CHARS
    out = _URL_CRED_RE.sub(r"\1[redacted]@", _window(text, lim))
    out = _EMAIL_RE.sub("[email]", out)
    out = _HOME_PATH_RE.sub("[path]", out)
    out = _DOT_REL_PATH_RE.sub("[path]", out)
    out = _POSIX_PATH_RE.sub("[path]", out)
    out = _WIN_PATH_RE.sub("[path]", out)
    out = _mask_rel_paths(out)
    out = _UNC_PATH_RE.sub("[path]", out)
    out = _BEARER_RE.sub("Bearer [redacted]", out)
    out = _QUOTED_PHRASE_RE.sub(r"\1[redacted]", out)
    out = _LOOSE_SECRET_RE.sub(r"\1[redacted]", out)
    out = _KEY_LIKE_RE.sub("[redacted]", out)
    out = _IS_SECRET_RE.sub(r"\1\2[redacted]", out)
    out = _BARE_SECRET_RE.sub(r"\1\2[redacted]", out)
    out = _LONG_MIXED_RE.sub("[redacted]", out)
    return out[:lim]


def read_jev_config(auto_route: Any) -> dict[str, Any]:
    """Normalised `jev` settings from the `auto_route` block ({} when absent).

    Recognises only: enabled (bool), limit_chars (int > 0), timeout_ms (int
    in 1..300; the 300 ms hard limit is clamped here so a larger configured
    value can never be used), min_confidence (0..1), failure_threshold
    (int > 0), cooldown_seconds (number >= 0). Unknown keys are ignored here;
    `validate_jev` (used by build_config) is the strict check and rejects
    timeout_ms > 300 outright.
    """
    raw = auto_route.get("jev") if isinstance(auto_route, dict) else None
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    if isinstance(raw.get("enabled"), bool):
        out["enabled"] = raw["enabled"]
    for key, valid in (
        ("limit_chars", lambda v: not isinstance(v, bool) and isinstance(v, int) and v > 0),
        ("timeout_ms", lambda v: not isinstance(v, bool) and isinstance(v, int) and 0 < v <= HARD_TIMEOUT_MS),
        ("min_confidence", lambda v: not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 1),
        ("failure_threshold", lambda v: not isinstance(v, bool) and isinstance(v, int) and v > 0),
        ("cooldown_seconds", lambda v: not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) and v >= 0),
    ):
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and valid(value):
            out[key] = value
    return out


_JEV_KEYS = {"enabled", "limit_chars", "timeout_ms", "min_confidence", "failure_threshold", "cooldown_seconds"}


def validate_jev(raw: Any) -> list[str]:
    """Problems with the `jev` block ([] when valid or absent). Never raises."""
    if raw is None:
        return []
    problems: list[str] = []
    try:
        if not isinstance(raw, dict):
            return ["jev must be a dict"]
        unknown = sorted(str(k) for k in set(raw) - _JEV_KEYS)
        if unknown:
            problems.append(f"jev unknown keys: {', '.join(unknown)}")
        if "enabled" in raw and not isinstance(raw["enabled"], bool):
            problems.append("jev.enabled must be a boolean")
        for key in ("limit_chars", "failure_threshold"):
            if key in raw:
                value = raw[key]
                if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                    problems.append(f"jev.{key} must be a positive integer")
        if "timeout_ms" in raw:
            value = raw["timeout_ms"]
            if isinstance(value, bool) or not isinstance(value, int) or not (0 < value <= HARD_TIMEOUT_MS):
                problems.append(f"jev.timeout_ms must be an integer between 1 and {HARD_TIMEOUT_MS} (hard limit)")
        if "min_confidence" in raw:
            value = raw["min_confidence"]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
                problems.append("jev.min_confidence must be a finite number between 0 and 1")
        if "cooldown_seconds" in raw:
            value = raw["cooldown_seconds"]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                problems.append("jev.cooldown_seconds must be a finite number >= 0")
    except Exception:  # noqa: BLE001 - validate must never raise
        problems.append("invalid jev config")
    return sorted(set(problems))


def jev_enabled(config: Any, api_key: str | None = None) -> bool:
    """True only when `jev.enabled` is true AND a key is available.

    The key comes from `api_key` when given, else the JEV_API_KEY environment
    variable. With either missing this returns False and no network call is
    ever made.
    """
    try:
        cfg = read_jev_config(config)
        if not cfg.get("enabled"):
            return False
        key = api_key if api_key is not None else os.environ.get("JEV_API_KEY", "")
        return bool(str(key).strip())
    except Exception:  # noqa: BLE001
        return False


# --- unverified adapter (single place; see module docstring) -----------------
# The typed questions asked on every classify() call (PLAN 2.3).
QUESTIONS: dict[str, Any] = {
    "task_type": {"type": "enum", "values": list(TASK_TYPES)},
    "complexity": {"type": "enum", "values": ["low", "medium", "high"]},
    "needs_long_context": {"type": "bool"},
}


def _build_payload(summary: str, num_tools: int, context_tokens: int) -> dict[str, Any]:
    """UNVERIFIED: guessed shape from PLAN 2.3 (state + typed questions)."""
    return {
        "model": MODEL,
        "state": {
            "last_user_message": summary,
            "num_tools": num_tools,
            "context_tokens": context_tokens,
        },
        "questions": {name: dict(spec) for name, spec in QUESTIONS.items()},
    }


def _answer_value(answers: dict[str, Any], name: str) -> Any:
    item = answers.get(name)
    if isinstance(item, dict):
        if "value" in item:
            return item["value"]
        if "answer" in item:
            return item["answer"]
        return list(item.values())[0] if item else None
    return item


def _answers_of(body: Any) -> dict[str, Any] | None:
    if not isinstance(body, dict):
        return None
    for key in ("answers", "outputs", "result", "data"):
        value = body.get(key)
        if isinstance(value, dict):
            return value
    return body


def _parse_response(body: Any) -> Tuple[str, float, Any, Any] | None:
    """UNVERIFIED: pull (task_type, confidence, complexity, needs_long) out.

    Accepts the plausible shapes and nothing else; anything unrecognised
    returns None so the caller falls back to the rules. Confidence must be
    present, finite and in 0..1: missing/NaN/inf/>1 is an unknown answer.
    """
    answers = _answers_of(body)
    if not isinstance(answers, dict):
        return None
    item = answers.get("task_type")
    if isinstance(item, dict):
        value = _answer_value(answers, "task_type")
        confidence = item.get("confidence", item.get("probability"))
    else:
        value, confidence = None, None
    if not isinstance(value, str) or value not in TASK_TYPES:
        return None
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return None
    confidence = float(confidence)
    if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
        return None
    return (
        value,
        confidence,
        _answer_value(answers, "complexity"),
        _answer_value(answers, "needs_long_context"),
    )


def _tier_for(task_type: str, complexity: Any, needs_long_context: Any) -> str | None:
    """PLAN 2.3 mapping: plan|orchestrate or high -> planner; execute -> executor; trivial -> fast."""
    if task_type in ("plan", "orchestrate") or complexity == "high" or needs_long_context is True:
        return "planner"
    if task_type == "execute":
        return "executor"
    if task_type == "trivial":
        return "fast"
    return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: a redirect would forward the Authorization header."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


def _default_transport(url: str, payload: Dict[str, Any], api_key: str, timeout_seconds: float) -> Any:
    """One POST with urllib; returns the parsed JSON body.

    Redirects are refused (treated as a failure by the caller): default
    redirect handling would resend the Authorization header to the new URL.
    The per-socket `timeout_seconds` is only a hint here; `classify()`
    enforces the total deadline itself.
    """
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    opener = urllib.request.build_opener(_NoRedirect())
    with opener.open(request, timeout=timeout_seconds) as response:  # noqa: S310 - fixed https URL
        return json.loads(response.read().decode("utf-8", "replace"))


class JevClient:
    """Calls Jev behind the gates, with a 300 ms hard limit and a breaker.

    `transport(url, payload, api_key, timeout_seconds)` is injectable for
    tests; the default uses urllib. `clock` is injectable for the same reason
    (tests drive the breaker/cooldown without sleeping).
    """

    def __init__(
        self,
        transport=None,
        clock=None,
        *,
        api_key=None,
        url: str = API_URL,
    ) -> None:
        self._transport = transport or _default_transport
        self._clock = clock or time.monotonic
        self._api_key = api_key
        self._url = url
        self._failures = 0
        self._opened_until = None
        self._inflight = 0
        # Late transport threads still running past their deadline (bounded
        # in classify()): each holds one slot until it finishes.
        self._late = 0
        # One shared JevClient serves every proxy request (possibly from
        # several threads); all breaker state updates hold this lock.
        # Admission is atomic under this lock: a call counts against the
        # breaker before the network is touched, so concurrent callers cannot
        # stampede past an opening breaker; after cooldown only one probe
        # is admitted at a time.
        self._lock = threading.Lock()

    def _key(self) -> str:
        if self._api_key is not None:
            return str(self._api_key)
        return os.environ.get("JEV_API_KEY", "") or ""

    def _failed(self, threshold: int, cooldown: float) -> None:
        with self._lock:
            self._release_locked()
            self._failures += 1
            if self._failures >= threshold:
                self._opened_until = self._clock() + cooldown

    def _succeeded(self) -> None:
        with self._lock:
            self._release_locked()
            self._failures = 0
            self._opened_until = None

    def _release_locked(self) -> None:
        self._inflight = self._inflight - 1 if self._inflight > 0 else 0

    def _release(self) -> None:
        with self._lock:
            self._release_locked()

    def _release_admitted(self) -> None:
        """Release the caller's slot exactly once, only when admitted."""
        with self._lock:
            self._release_locked()

    def _breaker_open(self) -> bool:
        with self._lock:
            return self._opened_until is not None and self._clock() < self._opened_until

    def _try_admit(self, threshold: int) -> bool:
        """Atomically admit one call, or refuse it (breaker open/full).

        Limits in-flight calls to the remaining failure budget: once the
        count reaches the threshold most callers are refused at once, and
        after cooldown exactly one probe is admitted at a time.
        """
        with self._lock:
            now = self._clock()
            if self._opened_until is not None:
                if now < self._opened_until:
                    return False
                # Cooldown elapsed: exactly one half-open probe, others wait.
                if self._inflight >= 1:
                    return False
                self._inflight += 1
                return True
            if self._failures + self._inflight >= threshold:
                return False
            self._inflight += 1
            return True

    # Bound on transport threads that outlived their deadline. classify()
    # runs the transport on a daemon thread and stops waiting at the
    # deadline; if this many are still running, new calls fall back to the
    # rules without spawning another thread.
    MAX_LATE_THREADS = 8

    def _call_transport(self, payload, api_key, timeout_seconds) -> Any:
        """Run the transport on a daemon thread, waiting at most the deadline.

        The transport's own timeout is per socket operation (and excludes
        DNS), so a dripping server could hold a synchronous call far past
        300 ms. Here the wait is bounded by `timeout_seconds` total: at the
        deadline the late answer is discarded (the thread is a daemon and
        its result slot is dropped) and TimeoutError is raised. Raises,
        unchecked exceptions included, propagate to the caller.
        """
        box: dict[str, Any] = {}

        def run() -> None:
            try:
                box["body"] = self._transport(self._url, payload, api_key, timeout_seconds)
            except BaseException as exc:  # noqa: BLE001 - re-raised on the caller thread
                box["error"] = exc
            finally:
                with self._lock:
                    if self._late > 0:
                        self._late -= 1

        with self._lock:
            if self._late >= self.MAX_LATE_THREADS:
                raise TimeoutError("jev transport thread bound reached")
            self._late += 1
        t = threading.Thread(target=run, daemon=True, name="jev-transport")
        t.start()
        # The deadline is measured on the injectable clock when early results
        # are used by tests; real clocks: join with the real timeout.
        t.join(timeout_seconds)
        if t.is_alive():
            raise TimeoutError("jev transport exceeded its deadline")
        if "error" in box:
            raise box["error"]  # type: ignore[misc]
        return box.get("body")

    def classify(
        self,
        config: Any,
        last_user_text: Any,
        num_tools: Any,
        context_tokens: Any,
    ) -> tuple[str | None, str]:
        """(`tier`, "jev") on a confident Jev answer, else (None, "rules").

        Never raises and never calls the network unless
        `auto_route.jev.enabled` is true and JEV_API_KEY is set.

        Breaker accounting: only transport errors, timeouts and unparseable
        answers are failures. A valid but low-confidence (or unmapped)
        answer is a success for the breaker -- the service answered, it is
        merely uncertain -- and still falls back to the rules.
        """
        admitted = False
        settled = False  # _failed()/_succeeded() already released the slot
        try:
            cfg = read_jev_config(config)
            if not cfg.get("enabled"):
                return None, "rules"
            api_key = self._key().strip()
            if not api_key:
                return None, "rules"

            limit = int(cfg.get("limit_chars", DEFAULT_LIMIT_CHARS))
            # Hard 300 ms limit: clamped here even if a bad config slips past
            # validation, and the total deadline in _call_transport applies.
            timeout_ms = min(int(cfg.get("timeout_ms", DEFAULT_TIMEOUT_MS)), HARD_TIMEOUT_MS)
            if timeout_ms <= 0:
                timeout_ms = DEFAULT_TIMEOUT_MS
            min_confidence = float(cfg.get("min_confidence", DEFAULT_MIN_CONFIDENCE))
            threshold = int(cfg.get("failure_threshold", DEFAULT_FAILURE_THRESHOLD))
            cooldown = float(cfg.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS))
            if threshold < 1:
                threshold = DEFAULT_FAILURE_THRESHOLD
            if not math.isfinite(cooldown) or cooldown < 0:
                cooldown = DEFAULT_COOLDOWN_SECONDS
            # Refuse before admission/network: a non-string or blank input
            # has no summary to classify (redact() would return "" and the
            # old code still spent a network call on it).
            if not isinstance(last_user_text, str) or not last_user_text.strip():
                return None, "rules"
            summary = redact(last_user_text, limit)
            if not summary.strip():
                return None, "rules"
            # Atomic admission: the slot is taken under the lock before any
            # network call, so concurrent callers cannot stampede the breaker.
            if not self._try_admit(threshold):
                return None, "rules"
            admitted = True
            tools = int(num_tools) if isinstance(num_tools, int) and not isinstance(num_tools, bool) else 0
            tokens = int(context_tokens) if isinstance(context_tokens, int) and not isinstance(context_tokens, bool) else 0
            tools = tools if tools > 0 else 0
            tokens = tokens if tokens > 0 else 0
            payload = _build_payload(summary, tools, tokens)

            start = self._clock()
            try:
                body = self._call_transport(payload, api_key, timeout_ms / 1000.0)
            except BaseException:  # noqa: BLE001 - any transport error falls back
                self._failed(threshold, cooldown)
                settled = True
                admitted = False
                return None, "rules"
            if (self._clock() - start) * 1000 > timeout_ms:
                self._failed(threshold, cooldown)
                settled = True
                admitted = False
                return None, "rules"

            parsed = _parse_response(body)
            if parsed is None:
                self._failed(threshold, cooldown)
                settled = True
                admitted = False
                return None, "rules"
            task_type, confidence, complexity, needs_long = parsed
            tier = _tier_for(task_type, complexity, needs_long)
            if tier is None or confidence < min_confidence:
                # Valid answer, merely uncertain: success for the breaker,
                # fallback to the rules for this request.
                self._succeeded()
                settled = True
                admitted = False
                return None, "rules"
            self._succeeded()
            settled = True
            admitted = False
            return tier, "jev"
        except Exception:  # noqa: BLE001 - Jev must never break a request
            if admitted and not settled:
                # Release exactly once, and only our own slot: _failed() /
                # _succeeded() above already released (settled=True), and a
                # caller refused admission never held a slot to free.
                try:
                    self._release_admitted()
                except Exception:  # noqa: BLE001
                    pass
            return None, "rules"
