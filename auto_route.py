"""Rule-based choice of model tier for the ``auto`` alias.

Pure logic, no LiteLLM and no printing: a request dict in, ``(tier, rule)``
out. The config comes from the ``auto_route`` block in profiles.yaml (copied
into routing.json by build_config.py). Malformed input degrades to the
executor tier instead of raising, so a routing failure never breaks a request.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import unicodedata
from collections import OrderedDict

from tools_log import tool_names

TIERS = ("planner", "executor", "fast", "trivial")
DEFAULT_TIER = "executor"

_WRAPPERS = (
    "system-reminder",
    "command-name",
    "command-message",
    "local-command-stdout",
    "local-command-caveat",
)
_MEDIA_TYPES = frozenset(
    ("image", "image_url", "document", "input_audio", "audio", "file")
)
_CURLY = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
_WS = re.compile(r"\s+")
_INTENTS = ("plan", "edit", "search", "trivial")


def _norm(text) -> str:
    """Lowercase, drop accents, straighten curly quotes.

    Whitespace runs containing a line break collapse to one newline, the
    others to one space, so a line break stays visible to the intent rules.
    """
    if not isinstance(text, str):
        return ""
    if text.isascii():
        t = text.lower()  # NFKD and the curly-quote map are identity on ASCII
    else:
        t = unicodedata.normalize("NFKD", text.translate(_CURLY))
        t = t.encode("ascii", "ignore").decode("ascii").lower()
    return _WS.sub(lambda m: "\n" if "\n" in m.group() or "\r" in m.group() else " ", t).strip()


def _flat(text) -> str:
    """_norm with every whitespace run as a single space (for phrase checks)."""
    return " ".join(_norm(text).split())


def _strip_tags(text: str, tags) -> str:
    """Remove each ``<tag>...</tag>`` span; an unclosed tag runs to the end."""
    for tag in tags:
        open_tag, close_tag = "<" + tag + ">", "</" + tag + ">"
        parts, pos = [], 0
        while True:
            start = text.find(open_tag, pos)
            if start == -1:
                parts.append(text[pos:])
                break
            parts.append(text[pos:start])
            end = text.find(close_tag, start + len(open_tag))
            if end == -1:
                break
            pos = end + len(close_tag)
        text = "".join(parts)
    return text


def _block_texts(content) -> list:
    """Text of each text block in a content shape (str, one block, list)."""
    if isinstance(content, str):
        return [content]
    blocks = content if isinstance(content, list) else [content]
    out = []
    for block in blocks:
        if isinstance(block, str):
            out.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                out.append(text)
    return out


def _raw_text(content) -> str:
    return "\n".join(_block_texts(content))


def _user_text(msg) -> str:
    """User text of a message: text blocks minus the Claude Code wrappers."""
    if not isinstance(msg, dict):
        return ""
    return _strip_tags(_raw_text(msg.get("content")), _WRAPPERS).strip()


def _chars(value) -> int:
    """Length of all string values; a media dict counts 6000 chars (1500 tokens)."""
    if isinstance(value, str):
        return len(value)
    if isinstance(value, dict):
        if value.get("type") in _MEDIA_TYPES:
            return 6000
        return sum(_chars(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return sum(_chars(v) for v in value)
    return 0


def _has_tool_result(msg) -> bool:
    if not isinstance(msg, dict):
        return False
    content = msg.get("content")
    blocks = content if isinstance(content, list) else [content]
    return any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks)


def _reminder_insides(raw: str) -> list:
    """Contents of each <system-reminder> block, in order."""
    insides, pos = [], 0
    open_tag, close_tag = "<system-reminder>", "</system-reminder>"
    while True:
        start = raw.find(open_tag, pos)
        if start == -1:
            break
        body = start + len(open_tag)
        end = raw.find(close_tag, body)
        if end == -1:
            insides.append(raw[body:])
            break
        insides.append(raw[body:end])
        pos = end + len(close_tag)
    return insides


_TOP_KEYS = {
    "planner_context_tokens", "small_context_tokens", "background",
    "loop_phrases", "plan_mode", "subagent", "tools", "words", "jev",
}
_SECTIONS = {
    "background": {"system_phrases", "user_phrases"},
    "plan_mode": {"on", "off"},
    "subagent": {"headers", "system_phrases", "planner_phrases"},
    "tools": {"read_only", "read_files", "edit"},
    "words": {"plan", "edit", "search", "trivial", "noun_markers", "negations", "connectors"},
}


def validate(config) -> list:
    """Human-readable auto_route config problems ([] when valid). Never raises.

    The optional `jev` block (jev_client.py) is validated by that module; a
    missing block is fine (Jev off), a present-but-wrong one is a problem.
    """
    problems: list = []
    try:
        if not isinstance(config, dict):
            return ["auto_route config must be a dict"]
        unknown = sorted(str(k) for k in config if k not in _TOP_KEYS)
        if unknown:
            problems.append(f"unknown auto_route keys: {', '.join(unknown)}")
        for name in sorted(_TOP_KEYS - {"jev"} - set(config)):
            problems.append(f"{name} must be present")
        if "jev" in config:
            from jev_client import validate_jev

            problems.extend(validate_jev(config.get("jev")))

        def check_list(path, value):
            if not isinstance(value, list):
                problems.append(f"{path} must be a list")
                return
            if not value:
                problems.append(f"{path} must be a non-empty list")
            seen = set()
            for item in value:
                if not isinstance(item, str) or not _flat(item):
                    problems.append(f"{path} entries must be non-blank strings")
                    continue
                term = _flat(item)
                if term in seen:
                    problems.append(f"duplicate entry {term!r} in {path}")
                seen.add(term)

        values = {}
        for name in ("planner_context_tokens", "small_context_tokens"):
            value = config.get(name)
            if isinstance(value, bool) or not isinstance(value, int):
                problems.append(f"{name} must be an integer")
            elif value <= 0:
                problems.append(f"{name} must be > 0")
            else:
                values[name] = value
        if len(values) == 2 and values["small_context_tokens"] >= values["planner_context_tokens"]:
            problems.append("small_context_tokens must be less than planner_context_tokens")

        check_list("loop_phrases", config.get("loop_phrases"))
        for section, allowed in _SECTIONS.items():
            value = config.get(section)
            if not isinstance(value, dict):
                problems.append(f"{section} must be a dict")
                continue
            extra = sorted(str(k) for k in set(value) - allowed)
            if extra:
                problems.append(f"{section} unknown keys: {', '.join(extra)}")
            for key in sorted(allowed - set(value)):
                problems.append(f"{section} missing keys: {key}")
            for key in sorted(allowed & set(value)):
                check_list(f"{section}.{key}", value[key])

        words = config.get("words")
        if isinstance(words, dict):
            seen_terms: dict = {}
            for intent in _INTENTS:
                entries = words.get(intent)
                if not isinstance(entries, list):
                    continue
                for item in entries:
                    if not isinstance(item, str):
                        continue
                    term = _flat(item)
                    other = seen_terms.get(term)
                    if term and other is not None and other != intent:
                        problems.append(f"duplicate term {term!r} in words.{other} and words.{intent}")
                    elif term:
                        seen_terms.setdefault(term, intent)
    except Exception:  # noqa: BLE001 - validate must never raise
        problems.append("invalid auto_route config")
    return sorted(set(problems))


_PREP_CACHE: dict = {}


def _prep(config):
    """Normalised prepared config (cached by content), or None if invalid."""
    try:
        key = json.dumps(config, sort_keys=True, default=str)
    except Exception:  # noqa: BLE001
        key = repr(config)
    if key in _PREP_CACHE:
        return _PREP_CACHE[key]
    if validate(config):
        return None
    words = config["words"]
    term_map: dict = {}
    for intent in _INTENTS:
        for item in words[intent]:
            term_map[_flat(item)] = intent
    terms = sorted(term_map, key=lambda t: (-len(t), t))
    pieces = [r"\s".join(re.escape(part) for part in term.split(" ")) for term in terms]
    pattern = re.compile(r"(?<![\w/\\.#@-])(?:" + "|".join(pieces) + r")(?![\w/\\-]|\.\w)")
    prepared = {
        "planner_tokens": config["planner_context_tokens"],
        "small_tokens": config["small_context_tokens"],
        "bg_system": [_flat(p) for p in config["background"]["system_phrases"]],
        "bg_user": [_flat(p) for p in config["background"]["user_phrases"]],
        "loop": [_flat(p) for p in config["loop_phrases"]],
        "plan_on": [_flat(p) for p in config["plan_mode"]["on"]],
        "plan_off": [_flat(p) for p in config["plan_mode"]["off"]],
        "sub_headers": [h.strip().lower() for h in config["subagent"]["headers"]],
        "sub_system": [_flat(p) for p in config["subagent"]["system_phrases"]],
        "sub_planner": [_flat(p) for p in config["subagent"]["planner_phrases"]],
        "read_only": {t.strip().lower() for t in config["tools"]["read_only"]},
        "read_files": {t.strip().lower() for t in config["tools"]["read_files"]},
        "edit_tools": {t.strip().lower() for t in config["tools"]["edit"]},
        "pattern": pattern,
        "term_map": term_map,
        "noun_markers": {_flat(m) for m in words["noun_markers"]},
        "negations": {_flat(n) for n in words["negations"]},
        "connectors": {_flat(c) for c in words["connectors"]},
    }
    if len(_PREP_CACHE) > 8:
        _PREP_CACHE.clear()
    _PREP_CACHE[key] = prepared
    return prepared


def _remove_fences(text: str) -> str:
    """Remove fenced code blocks: each ``` to the next ``` (or the end)."""
    parts, pos = [], 0
    while True:
        start = text.find("```", pos)
        if start == -1:
            parts.append(text[pos:])
            break
        parts.append(text[pos:start])
        end = text.find("```", start + 3)
        if end == -1:
            break
        pos = end + 3
    return "".join(parts)


def _prev_words(text: str, pos: int, count: int = 2) -> list:
    return re.findall(r"[\w']+", text[max(0, pos - 60):pos])[-count:]


def _second_request(s: str, start: int, prep) -> bool:
    """A plan/edit term that starts a second request after search/trivial wording.

    True when the last word before the term is a connector ("and fix it",
    "and how do we fix it": connector within the last four words), or the
    last non-space character before it is "," ";" "." or a line break.
    """
    before = s[:start].rstrip(" ")
    if before and before[-1] in ",;.\n":
        return True
    return any(w in prep["connectors"] for w in _prev_words(s, start, 4))


def _intent(text, prep) -> str | None:
    """Wording intent of the last real user message: plan/edit/search/trivial/None."""
    if not isinstance(text, str) or not text:
        return None
    t = _remove_fences(text)
    if len(t) > 2500:
        t = t[:2000] + " " + t[-500:]
    s = _norm(t)
    candidates = []
    for match in prep["pattern"].finditer(s):
        term = " ".join(match.group().split())
        intent = prep["term_map"].get(term)
        if intent is None:
            continue
        prev = _prev_words(s, match.start())
        if any(w in prep["negations"] for w in prev):
            continue
        if " " not in term and prev and prev[-1] in prep["noun_markers"]:
            continue
        candidates.append((match.start(), match.end(), intent))
    if not candidates:
        return None
    first = candidates[0]
    if first[2] in ("plan", "edit"):
        return first[2]
    for start, _end, intent in candidates[1:]:
        if intent not in ("plan", "edit"):
            continue
        if first[2] == "trivial":
            # Text after the first ":" or line break that follows a trivial
            # term is material for that term ("Write a commit message for:
            # fix the parser"), not a request of its own. The suppression
            # ends at the next sentence boundary ("." or ";" or a line
            # break after the marker): a term after one is a new sentence
            # and goes through the second-request test below as usual.
            between = s[first[1]:start]
            marker = min((i for i, ch in enumerate(between) if ch in ":\n"),
                         default=-1)
            if marker != -1:
                tail_at = marker + 1
                if between[marker] == ":":
                    while tail_at < len(between) and between[tail_at] == "\n":
                        tail_at += 1
                tail = between[tail_at:]
                if "." not in tail and ";" not in tail and "\n" not in tail:
                    continue
        if _second_request(s, start, prep):
            return intent
    return first[2]


def _analyze(data, prep) -> dict:
    """Request analysis: texts, loop state, plan mode, size, tools, intent."""
    d = data if isinstance(data, dict) else {}
    messages = d.get("messages") if isinstance(d.get("messages"), list) else []
    roles, user_texts, loop_flags = [], [], []
    for msg in messages:
        role = msg.get("role") if isinstance(msg, dict) else ""
        role = role if isinstance(role, str) else ""
        roles.append(role)
        utext = _user_text(msg) if role == "user" else ""
        user_texts.append(utext)
        flat = _flat(utext) if utext else ""
        loop_flags.append(bool(flat) and any(flat.startswith(p) for p in prep["loop"]))

    real = [i for i in range(len(messages))
            if roles[i] == "user" and user_texts[i] and not loop_flags[i]]
    last_idx = real[-1] if real else None
    is_loop = False
    if last_idx is not None:
        is_loop = any(
            roles[i] in ("assistant", "tool") or _has_tool_result(messages[i]) or loop_flags[i]
            for i in range(last_idx + 1, len(messages))
        )
    # Plan-mode markers count only in the current turn: system/developer
    # messages and <system-reminder> insides from the last real user message
    # onwards (plus a system/developer message immediately before it, sent
    # with the turn, e.g. a role-system reminder in the middle of the
    # conversation). A marker in an earlier user message must not leak
    # into a later new-user-message turn that merely appends to the tail.
    sources = []
    if last_idx is not None:
        turn_start = last_idx
        if turn_start > 0 and roles[turn_start - 1] in ("system", "developer"):
            turn_start -= 1
        for i in range(turn_start, len(messages)):
            msg, role = messages[i], roles[i]
            if not isinstance(msg, dict):
                continue
            if role in ("system", "developer"):
                flat = _flat(_raw_text(msg.get("content")))
                if flat:
                    sources.append(flat)
            elif role == "user":
                for inside in _reminder_insides(_raw_text(msg.get("content"))):
                    flat = _flat(inside)
                    if flat:
                        sources.append(flat)

    def _last_kind_of(source):
        hits = []
        for phrase in prep["plan_on"]:
            at = source.find(phrase)
            while at != -1:
                hits.append((at, "on"))
                at = source.find(phrase, at + 1)
        for phrase in prep["plan_off"]:
            at = source.find(phrase)
            while at != -1:
                hits.append((at, "off"))
                at = source.find(phrase, at + 1)
        kind = None
        for _at, hit in sorted(hits):
            kind = hit
        return kind

    last_kind = None
    for source in sources:
        kind = _last_kind_of(source)
        if kind is not None:
            last_kind = kind
    if last_kind is None:
        # No marker in the current turn: the top-level system is only a
        # fallback, so any turn marker (including an "off") supersedes it
        # and a permanent top-level "on" can still be turned off later.
        last_kind = _last_kind_of(_flat(_raw_text(d.get("system"))))

    blocks = list(_block_texts(d.get("system")))
    for msg, role in zip(messages, roles):
        if isinstance(msg, dict) and role in ("system", "developer"):
            blocks.extend(_block_texts(msg.get("content")))

    last_text = user_texts[last_idx] if last_idx is not None else ""
    return {
        "is_loop": is_loop,
        "plan_on": last_kind == "on",
        "tokens": (_chars(d.get("system")) + _chars(messages) + _chars(d.get("tools"))) // 4,
        "names": [n.lower() for n in tool_names(data)],
        "system_blocks": [b for b in (_flat(b) for b in blocks) if b],
        "last_flat": _flat(last_text),
        "last_text": last_text,
        "first_real_text": user_texts[real[0]] if real else "",
        "intent": _intent(last_text, prep) if last_idx is not None else None,
    }


def _apply(a: dict, prep: dict, headers: dict, remembered) -> tuple:
    """The routing rules, in order, over a finished _analyze()."""
    est = a["tokens"]
    bg_system = any(
        block.startswith(p) or p in block[:300]
        for block in a["system_blocks"] for p in prep["bg_system"]
    )
    if (not a["names"] and bg_system) or any(
        a["last_flat"].startswith(p) for p in prep["bg_user"]
    ):
        return ("fast", "background_large") if est > prep["small_tokens"] else ("trivial", "background")
    if est >= prep["planner_tokens"]:
        return ("planner", "context")
    if remembered is not None and a["is_loop"]:
        return (remembered, "tool_loop")

    headers_hit = any(headers.get(h) for h in prep["sub_headers"])
    system_hit = any(
        ("cc_is_subagent=true" in b and "billing-header" in b)
        or any(b.startswith(p) for p in prep["sub_system"])
        for b in a["system_blocks"]
    )
    if headers_hit or system_hit:
        if any(b.startswith(p) for b in a["system_blocks"] for p in prep["sub_planner"]):
            return ("planner", "subagent_plan")
        if not a["plan_on"] and a["intent"] == "edit" and any(n in prep["edit_tools"] for n in a["names"]):
            return ("executor", "subagent_edit")
        return ("fast", "subagent")
    if a["plan_on"]:
        return ("planner", "plan_mode")
    if a["intent"] == "plan":
        return ("planner", "plan_words")
    names = a["names"]
    if (names and all(n in prep["read_only"] for n in names)
            and any(n in prep["read_files"] for n in names)
            and a["intent"] not in ("search", "trivial")):
        return ("planner", "read_only_tools")
    if a["intent"] == "edit":
        return ("executor", "edit_words")
    if a["intent"] == "trivial" and est <= prep["small_tokens"]:
        return ("trivial", "trivial_words")
    if a["intent"] == "search" and est <= prep["small_tokens"]:
        return ("fast", "search_words")
    return (DEFAULT_TIER, "default")


def _headers(headers) -> dict:
    """Header names lowercased, values stripped strings ("" when empty)."""
    out = {}
    if not isinstance(headers, dict):
        return out
    for key, value in headers.items():
        if isinstance(key, bytes):
            key = key.decode("latin-1", "ignore")
        if isinstance(key, str):
            out[key.lower().strip()] = value.strip() if isinstance(value, str) else ("" if value is None else str(value))
    return out


def classify(data, config, headers=None) -> tuple:
    """Stateless routing: (tier, rule); ("executor", "no_config"/"error") on trouble."""
    try:
        prep = _prep(config)
        if prep is None:
            return (DEFAULT_TIER, "no_config")
        return _apply(_analyze(data, prep), prep, _headers(headers), None)
    except Exception:  # noqa: BLE001 - routing must never break a request
        return (DEFAULT_TIER, "error")


class AutoRouter:
    """Stateful routing: a tool loop keeps the tier chosen for its conversation.

    The optional Jev classifier (jev_client.py) may be injected as `jev`: when
    it answers confidently the tier is Jev's and the source is "jev", otherwise
    the rules above decide with source "rules". Jev is consulted only through
    `decide_with_sources`; the plain `decide`/`classify` stay rules-only so the
    existing callers and tests are untouched.
    """

    _FORGET = frozenset(("background", "background_large", "error", "no_config"))

    def __init__(self, max_keys: int = 1000, jev=None) -> None:
        try:
            max_keys = int(max_keys)
        except Exception:  # noqa: BLE001
            max_keys = 1000
        self.max_keys = max_keys if max_keys > 0 else 1000
        self._mem: OrderedDict = OrderedDict()
        self._jev = jev
        # Guards _mem: the hook may resolve `auto` from worker threads (see
        # opencode_session) while the event loop reads/writes it too.
        self._mem_lock = threading.Lock()

    def __len__(self) -> int:
        with self._mem_lock:
            return len(self._mem)

    def decide(self, data, config, session_id, headers=None) -> tuple:
        """Sticky routing; never raises and never keeps message text in memory."""
        try:
            prep = _prep(config)
            if prep is None:
                return (DEFAULT_TIER, "no_config")
            hdrs = _headers(headers)
            analysis = _analyze(data, prep)
            # Only the configured agent-ID headers split the sticky memory;
            # ordinary headers such as User-Agent must never do so.
            agent = tuple(
                (h, hdrs[h]) for h in prep["sub_headers"] if hdrs.get(h)
            )
            digest = hashlib.sha256(
                analysis["first_real_text"].encode("utf-8", "ignore")
            ).hexdigest()
            key = ("" if session_id is None else str(session_id), agent, digest)
            with self._mem_lock:
                remembered = self._mem.get(key)
            result = _apply(analysis, prep, hdrs, remembered)
            if result[1] not in self._FORGET:
                with self._mem_lock:
                    self._mem[key] = result[0]
                    self._mem.move_to_end(key)
                    while len(self._mem) > self.max_keys:
                        self._mem.popitem(last=False)
            return result
        except Exception:  # noqa: BLE001
            return (DEFAULT_TIER, "error")

    def decide_with_sources(self, data, config, session_id, headers=None) -> tuple:
        """Like `decide`, plus the source: (tier, rule, source).

        source is "jev" when the injected Jev client answered confidently,
        else "rules". Jev sits in front of the wording/default rules, not in
        front of the deterministic explicit signals. It is consulted only
        through the injected client and only when the analysis shows a fresh
        user turn whose rule outcome is not in `_SKIP_JEV_RULES`: a tool-loop
        continuation, a background call, an over-the-context-bar request,
        plan mode, a subagent outcome or the read-only-tools outcome skips
        Jev entirely (no network call) and keeps the sticky/rule outcome, so
        Jev can never silently leave plan mode, break the cache or spend a
        call on a turn the rules already decided deterministically.
        """
        try:
            tier, rule = self.decide(data, config, session_id, headers)
            try:
                jev = getattr(self, "_jev", None)
                if jev is None:
                    return (tier, rule, "rules")
                # Stateless re-analysis: same prep path as decide(), no Jev.
                prep = _prep(config)
                if prep is None:
                    return (tier, rule, "rules")
                analysis = _analyze(data, prep)
                if analysis["is_loop"]:
                    return (tier, rule, "rules")
                # No real user text means there is nothing to classify: a
                # malformed or user-less body (data=None, {}, messages=[],
                # non-string content) must not spend a Jev call or let Jev
                # override the rules' executor answer.
                if not str(analysis.get("last_text") or "").strip():
                    return (tier, rule, "rules")
                if rule in _SKIP_JEV_RULES:
                    return (tier, rule, "rules")
                jtier, source = jev.classify(
                    config,
                    analysis.get("last_text", ""),
                    len(analysis["names"]),
                    analysis["tokens"],
                )
                if source == "jev" and jtier in TIERS:
                    # Keep the sticky memory in sync with the tier actually
                    # used, so the following tool-loop turns (which skip Jev)
                    # stay on it.
                    try:
                        hdrs = _headers(headers)
                        agent = tuple(
                            (h, hdrs[h]) for h in prep["sub_headers"] if hdrs.get(h)
                        )
                        digest = hashlib.sha256(
                            analysis["first_real_text"].encode("utf-8", "ignore")
                        ).hexdigest()
                        key = ("" if session_id is None else str(session_id), agent, digest)
                        with self._mem_lock:
                            self._mem[key] = jtier
                            self._mem.move_to_end(key)
                            while len(self._mem) > self.max_keys:
                                self._mem.popitem(last=False)
                    except Exception:  # noqa: BLE001
                        pass
                    return (jtier, "jev", "jev")
                return (tier, rule, "rules")
            except Exception:  # noqa: BLE001 - Jev must never break routing
                return (tier, rule, "rules")
        except Exception:  # noqa: BLE001 - routing must never break a request
            return (DEFAULT_TIER, "error", "rules")


# Rules whose turns Jev must not spend a call on. Jev sits in front of the
# wording/default rules only; these deterministic explicit signals always win:
# background calls are trivial/fast by construction, an over-threshold
# context is planner by construction, plan mode must not be silently left,
# subagent identities (plan/edit) are explicit, and all-read-only tools mean
# planning/reviewing. Tool loops are skipped separately in
# decide_with_sources (rule "tool_loop" plus the is_loop check).
_SKIP_JEV_RULES = frozenset((
    "background", "background_large", "context",
    "plan_mode", "subagent_plan", "subagent_edit", "subagent", "read_only_tools",
))
