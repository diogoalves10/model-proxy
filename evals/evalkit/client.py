"""HTTP client for the local LiteLLM proxy (stdlib urllib only).

- ``retries`` is the number of RETRY attempts after the first try, so
  the maximum number of HTTP attempts is ``retries + 1``.
- Latency is the duration of the successful HTTP attempt only; failed
  attempts and backoff sleeps are reported as ``retry_count`` and
  ``retry_wait_s``.
- Served model: LiteLLM rewrites the body ``model`` to the alias the
  client asked for, so it says nothing about what answered. The served
  model comes from the ``x-litellm-model-name`` header (for example
  ``opencode_go/step-5``); when absent, ``x-litellm-model-id`` is mapped
  through the model-info map built by ``fetch_model_info()``; otherwise
  it is ``None`` (unknown).
- Backoff: exponential from 1 second doubling per retry
  (``min(60, 2**k) + jitter``), unless a valid ``Retry-After`` header
  (seconds, capped at 60) is present, which takes precedence. ``jitter``
  is an injected zero-argument callable returning extra seconds.
- The API key comes from ``LITELLM_MASTER_KEY`` in the environment (or
  the ``api_key`` constructor argument, test injection only). It is
  never a CLI argument; a missing key fails fast with ``SetupError``.
- Only loopback base URLs are accepted so the key never leaves the
  machine. Requests never use a proxy and never follow redirects.
"""
from __future__ import annotations

import http.client
import json
import math
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_TIMEOUT_S",
    "ChatResponse",
    "ClientError",
    "TransientError",
    "RequestError",
    "AuthError",
    "SetupError",
    "redact",
    "validate_base_url",
    "HttpClient",
    "normalize_served_name",
    "served_equal",
    "conflicts",
    "build_model_info_map",
    "name_targets",
    "resolve_model_info",
]

DEFAULT_TIMEOUT_S = 600.0

DEFAULT_BASE_URL = "http://127.0.0.1:4000"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_TRANSIENT_STATUSES = frozenset({408, 409, 429})
_SK_RE = re.compile(r"sk-[A-Za-z0-9_\-]{8,}")
_BEARER_RE = re.compile(r"Bearer\s+\S+", re.IGNORECASE)


class ClientError(Exception):
    """Base class for all client errors. Messages are always redacted."""


class SetupError(ClientError):
    """Missing key, bad base URL, or unknown model name (exit-2 signal)."""


class TransientError(ClientError):
    """A transient failure that exhausted all retries."""

    def __init__(
        self,
        message: str = "",
        *,
        retry_count: int = 0,
        retry_wait_s: float = 0.0,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.retry_count = int(retry_count)
        self.retry_wait_s = float(retry_wait_s)
        self.status = status


class RequestError(ClientError):
    """A non-transient HTTP error (4xx other than 401/403, or 3xx)."""

    def __init__(
        self,
        message: str = "",
        *,
        status: int | None = None,
        retry_count: int = 0,
        retry_wait_s: float = 0.0,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry_count = int(retry_count)
        self.retry_wait_s = float(retry_wait_s)


class AuthError(ClientError):
    """HTTP 401/403. The runner aborts the whole run (exit 2)."""

    def __init__(
        self,
        message: str = "",
        *,
        status: int | None = None,
        retry_count: int = 0,
        retry_wait_s: float = 0.0,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry_count = int(retry_count)
        self.retry_wait_s = float(retry_wait_s)


@dataclass
class ChatResponse:
    """One successful chat completion."""

    content: str
    tool_calls: list[dict[str, str]] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0
    cost: float | None = None
    cost_unknown: bool = True
    served_model: str | None = None
    finish_reason: str | None = None
    retry_count: int = 0
    retry_wait_s: float = 0.0
    model_requested: str = ""


def redact(text: object, key: str | None = None) -> str:
    """Redact secrets from ``text`` and cap the result at 300 chars.

    Replaces the exact ``key`` (when given) with ``***``, ``Bearer``
    tokens with ``Bearer ***`` and ``sk-...`` strings with ``sk-***``.
    """
    out = "" if text is None else str(text)
    if key:
        out = out.replace(str(key), "***")
    out = _BEARER_RE.sub("Bearer ***", out)
    out = _SK_RE.sub("sk-***", out)
    return out[:300]


def validate_base_url(base: str) -> str:
    """Return the normalised base URL, or raise ``SetupError``.

    Only loopback hosts (127.0.0.1, localhost, ::1) over http/https are
    accepted; credentials in the URL are rejected.
    """
    if base is None or not isinstance(base, str) or not base.strip():
        raise SetupError("base URL must be a non-empty string")
    parsed = urllib.parse.urlparse(base.strip())
    if parsed.scheme.lower() not in ("http", "https"):
        raise SetupError("base URL must use http or https")
    if "@" in parsed.netloc:
        raise SetupError("base URL must not contain credentials")
    host = parsed.hostname
    if host is None or host.lower() not in _LOOPBACK_HOSTS:
        raise SetupError(
            "base URL host must be loopback (127.0.0.1, localhost or ::1)"
        )
    try:
        _port = parsed.port
    except ValueError as exc:
        raise SetupError("base URL port is invalid") from exc
    normalised = f"{parsed.scheme.lower()}://{parsed.netloc}"
    if parsed.path and parsed.path != "/":
        normalised += parsed.path.rstrip("/")
    return normalised


def _is_transient_status(status: int) -> bool:
    return status in _TRANSIENT_STATUSES or 500 <= status <= 599


def _header_get(headers: object, name: str) -> str | None:
    """Case-insensitive header lookup on HTTPMessage/dict-like headers."""
    if headers is None:
        return None
    getter = getattr(headers, "get", None)
    if callable(getter):
        try:
            value = getter(name)
        except Exception:
            value = None
        if value is not None:
            return str(value)
    items = getattr(headers, "items", None)
    if callable(items):
        try:
            for key, value in items():
                if str(key).lower() == name.lower():
                    return str(value)
        except Exception:
            return None
    return None


def _parse_cost(headers: object) -> tuple[float | None, bool]:
    """Cost from ``x-litellm-response-cost``; unknown unless a float."""
    raw = _header_get(headers, "x-litellm-response-cost")
    if raw is None:
        return None, True
    text = raw.strip()
    if not text or text.lower() == "none":
        return None, True
    try:
        value = float(text)
    except ValueError:
        return None, True
    if not math.isfinite(value) or value < 0:
        return None, True
    return value, False


def _parse_retry_after(headers: object) -> float | None:
    """``Retry-After`` as seconds (int), or None when absent/invalid."""
    raw = _header_get(headers, "Retry-After")
    if raw is None:
        return None
    try:
        seconds = int(raw.strip())
    except (ValueError, AttributeError):
        return None
    return float(seconds)


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) else 0
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return 0
    return 0


def _call_jitter(jitter: Callable[[], float]) -> float:
    """Call the zero-argument jitter callable; return a sane value >= 0."""
    try:
        result = float(jitter())
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(result) or result < 0:
        return 0.0
    return result


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Never follow redirects; a 3xx surfaces as an HTTPError."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


class _MalformedResponse(Exception):
    """Internal: a 200 body that is not a usable chat completion."""


def _parse_tool_calls(raw: object) -> list[dict[str, str]]:
    calls: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return calls
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        func = entry.get("function")
        if not isinstance(func, dict):
            func = {}
        args = func.get("arguments", "")
        if isinstance(args, str):
            arguments = args
        elif args is None:
            arguments = ""
        else:
            arguments = json.dumps(args)
        call_id = entry.get("id", "")
        name = func.get("name", "")
        calls.append(
            {
                "id": call_id if isinstance(call_id, str) else str(call_id),
                "name": name if isinstance(name, str) else str(name),
                "arguments": arguments,
            }
        )
    return calls


def _parse_chat_payload(
    payload: object,
    headers: object,
    *,
    latency_s: float,
    retry_count: int,
    retry_wait_s: float,
    model_requested: str,
    model_id_map: dict[str, str] | None = None,
) -> ChatResponse:
    if not isinstance(payload, dict):
        raise _MalformedResponse("response body is not a JSON object")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise _MalformedResponse("response body has no choices")
    choice = choices[0]
    if not isinstance(choice, dict):
        raise _MalformedResponse("response choice is not an object")
    message = choice.get("message")
    if not isinstance(message, dict):
        raise _MalformedResponse("response choice has no message object")
    content = message.get("content")
    if content is None:
        content_text = ""
    elif isinstance(content, str):
        content_text = content
    else:
        content_text = str(content)
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    cost, cost_unknown = _parse_cost(headers)
    # The body "model" is only the alias the client asked for: never
    # use it. The served model is the x-litellm-model-name header, else
    # x-litellm-model-id mapped through model_info.id -> litellm model.
    served_model: str | None = None
    name_header = _header_get(headers, "x-litellm-model-name")
    if name_header is not None and name_header.strip():
        served_model = name_header.strip()
    else:
        id_header = _header_get(headers, "x-litellm-model-id")
        if id_header is not None and id_header.strip() and model_id_map:
            mapped = model_id_map.get(id_header.strip())
            if mapped:
                served_model = mapped
    finish = choice.get("finish_reason")
    return ChatResponse(
        content=content_text,
        tool_calls=_parse_tool_calls(message.get("tool_calls")),
        prompt_tokens=_int_or_zero(usage.get("prompt_tokens", 0)),
        completion_tokens=_int_or_zero(usage.get("completion_tokens", 0)),
        latency_s=float(latency_s),
        cost=cost,
        cost_unknown=cost_unknown,
        served_model=served_model,
        finish_reason=finish if isinstance(finish, str) else None,
        retry_count=int(retry_count),
        retry_wait_s=float(retry_wait_s),
        model_requested=model_requested,
    )


def _read_error_body(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read()
    except Exception:
        return ""
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return str(raw)


def normalize_served_name(name: object) -> str:
    """Normalise a served model name: lower-case, strip provider prefix."""
    if name is None:
        return ""
    text = str(name).strip().lower()
    if "/" in text:
        remainder = text.split("/", 1)[1].strip()
        if remainder:
            text = remainder
    return text


def served_equal(a: object, b: object) -> bool:
    """True when both names normalise to the same non-empty string."""
    left = normalize_served_name(a)
    right = normalize_served_name(b)
    return bool(left and right and left == right)


def conflicts(task_models_served, judge_served_targets) -> bool:
    """True when any normalised served name appears on both sides."""
    left = {normalize_served_name(n) for n in (task_models_served or ())}
    right = {normalize_served_name(n) for n in (judge_served_targets or ())}
    left.discard("")
    right.discard("")
    return bool(left & right)


def _model_info_entries(payload: object) -> list[dict]:
    """Normalise a /v1/model/info payload to a list of entry dicts."""
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return [e for e in data if isinstance(e, dict)]
        if isinstance(payload.get("model_name"), str):
            return [payload]
        return []
    if isinstance(payload, list):
        return [e for e in payload if isinstance(e, dict)]
    return []


def _litellm_model(entry: dict) -> str | None:
    params = entry.get("litellm_params")
    if isinstance(params, dict):
        model = params.get("model")
        if isinstance(model, str) and model.strip():
            return model.strip()
    return None


def build_model_info_map(payload: object) -> dict[str, set[str]]:
    """Build proxy ``model_name`` -> {normalised served targets}.

    A name is known only if it is a ``model_name`` of the proxy: the
    map never gains upstream names, normalised names or synthetic
    ``@offpeak`` keys. Keys are the model names as listed (lower-cased
    for lookup); values are ``litellm_params.model`` normalised
    (provider prefix stripped, lower-cased), falling back to the
    ``model_name`` itself when no upstream model is present.
    """
    result: dict[str, set[str]] = {}
    for entry in _model_info_entries(payload):
        model_name = entry.get("model_name")
        if not isinstance(model_name, str) or not model_name.strip():
            continue
        key = model_name.strip().lower()
        served_raw = _litellm_model(entry) or model_name.strip()
        target = normalize_served_name(served_raw)
        if not target:
            continue
        result.setdefault(key, set()).add(target)
    return result


def build_model_id_map(payload: object) -> dict[str, str]:
    """Map ``model_info.id`` -> raw ``litellm_params.model`` for headers."""
    out: dict[str, str] = {}
    for entry in _model_info_entries(payload):
        info = entry.get("model_info")
        model_id = info.get("id") if isinstance(info, dict) else entry.get("id")
        litellm_model = _litellm_model(entry)
        if isinstance(model_id, str) and model_id.strip() and litellm_model:
            out[model_id.strip()] = litellm_model
    return out


def name_targets(name: object, info_map: dict[str, set[str]] | None) -> set[str]:
    """Normalised served targets for a proxy ``model_name``.

    The targets of the group ``name`` plus those of ``<name>@offpeak``
    when that group exists. Unknown names return an empty set so
    callers can refuse to start (see ``resolve_model_info``).
    """
    if name is None or info_map is None:
        return set()
    raw_name = str(name).strip()
    if not raw_name:
        return set()
    targets: set[str] = set()
    for cand in (raw_name.lower(), (raw_name + "@offpeak").lower()):
        values = info_map.get(cand)
        if values:
            targets |= values
    return {t for t in targets if t}


def resolve_model_info(client_obj: HttpClient, names) -> dict[str, set[str]]:
    """Fetch /v1/model/info via ``client_obj`` and verify every name.

    ``names`` is a single name or an iterable of names; each must be a
    known proxy ``model_name`` (see ``name_targets``), otherwise
    ``SetupError`` is raised. The client keeps the id map built here
    for later served-model detection. Returns the alias -> targets map.
    """
    fetch = getattr(client_obj, "fetch_model_info", None)
    if not callable(fetch):
        raise SetupError("client has no fetch_model_info method")
    payload = fetch()
    if isinstance(payload, (str, bytes)):
        try:
            payload = json.loads(payload)
        except ValueError as exc:
            raise TransientError("model info response is not valid JSON") from exc
    info_map = build_model_info_map(payload)
    wanted = [names] if isinstance(names, str) else list(names)
    unknown = [str(n) for n in wanted if not name_targets(n, info_map)]
    if unknown:
        raise SetupError(
            redact("model name(s) unknown to proxy: " + ", ".join(unknown))
        )
    # Keep the id -> upstream map on the client for header resolution.
    try:
        client_obj._model_id_map = build_model_id_map(payload)  # type: ignore[attr-defined]
    except Exception:
        pass
    return info_map


class HttpClient:
    """Chat-completions client for the local proxy. See module docstring."""

    def __init__(
        self,
        base_url: str | None = DEFAULT_BASE_URL,
        api_key: str | None = None,
        retries: int = 3,
        timeout: float = DEFAULT_TIMEOUT_S,
        max_tokens: int = 16000,
        temperature: float | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        jitter: Callable | None = None,
    ) -> None:
        self.base_url = validate_base_url(
            DEFAULT_BASE_URL if base_url is None else base_url
        )
        if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
            raise ValueError("retries must be a non-negative integer")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            raise ValueError("timeout must be a positive number")
        if not math.isfinite(float(timeout)) or float(timeout) <= 0:
            raise ValueError("timeout must be a positive number")
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer")
        if temperature is not None:
            if isinstance(temperature, bool) or not isinstance(temperature, (int, float)):
                raise ValueError("temperature must be a number or None")
            if not math.isfinite(float(temperature)):
                raise ValueError("temperature must be a finite number")
        resolved_key = api_key if api_key is not None else os.environ.get("LITELLM_MASTER_KEY")
        if resolved_key is None or not str(resolved_key).strip():
            raise SetupError(
                "missing API key: set LITELLM_MASTER_KEY in the environment "
                "(never pass it as a CLI argument)"
            )
        self.retries = retries
        self.timeout = float(timeout)
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._api_key = str(resolved_key).strip()
        self._sleep = sleep
        self._clock = clock
        self._jitter: Callable[[], float] = (
            jitter if jitter is not None else (lambda: random.uniform(0.0, 0.25))
        )
        self._model_id_map: dict[str, str] = {}
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirectHandler()
        )

    def __repr__(self) -> str:
        return f"HttpClient(base_url={self.base_url!r})"

    def _headers(self, session_id: str = "") -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
        }
        if session_id:
            headers["x-opencode-session"] = str(session_id)
        return headers

    def _delay(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None and math.isfinite(retry_after):
            return min(60.0, max(0.0, float(retry_after)))
        base = min(60.0, 1.0 * (2**attempt))
        return base + _call_jitter(self._jitter)

    def complete(
        self,
        messages: list[dict],
        model: str,
        tools: list[dict] | None = None,
        session_id: str = "",
    ) -> ChatResponse:
        """POST /v1/chat/completions with retries. See module docstring."""
        if not self._api_key:
            raise SetupError(
                "missing API key: set LITELLM_MASTER_KEY in the environment"
            )
        payload: dict[str, object] = {
            "model": model,
            "messages": messages,
            "max_tokens": self.max_tokens,
        }
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        body = json.dumps(payload).encode("utf-8")
        url = self.base_url + "/v1/chat/completions"
        retry_count = 0
        retry_wait_s = 0.0

        for attempt in range(self.retries + 1):

            def _fail_transient(message: str, retry_after: float | None = None) -> None:
                nonlocal retry_count, retry_wait_s
                if attempt >= self.retries:
                    raise TransientError(
                        redact(message, self._api_key),
                        retry_count=retry_count,
                        retry_wait_s=retry_wait_s,
                    )
                delay = self._delay(attempt, retry_after)
                retry_count += 1
                retry_wait_s += delay
                self._sleep(delay)

            start = self._clock()
            headers: object = None
            raw: bytes = b""
            try:
                request = urllib.request.Request(
                    url,
                    data=body,
                    headers={**self._headers(session_id), "Content-Type": "application/json"},
                    method="POST",
                )
                with self._opener.open(request, timeout=self.timeout) as response:
                    headers = response.headers
                    raw = response.read()
                    if isinstance(raw, str):
                        raw = raw.encode("utf-8")
            except urllib.error.HTTPError as exc:
                status = int(exc.code)
                error_headers = exc.headers
                error_text = _read_error_body(exc)
                message = f"HTTP {status}: {error_text}" if error_text else f"HTTP {status}"
                message = redact(message, self._api_key)
                if status in (401, 403):
                    raise AuthError(
                        message,
                        status=status,
                        retry_count=retry_count,
                        retry_wait_s=retry_wait_s,
                    ) from None
                if _is_transient_status(status):
                    _fail_transient(message, _parse_retry_after(error_headers))
                    continue
                raise RequestError(
                    message,
                    status=status,
                    retry_count=retry_count,
                    retry_wait_s=retry_wait_s,
                ) from None
            except (
                urllib.error.URLError,
                TimeoutError,
                ConnectionError,
                http.client.HTTPException,
                OSError,
            ) as exc:
                _fail_transient(f"connection error: {exc}")
                continue

            latency_s = self._clock() - start
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                _fail_transient("response body is not valid JSON")
                continue
            try:
                return _parse_chat_payload(
                    parsed,
                    headers,
                    latency_s=latency_s,
                    retry_count=retry_count,
                    retry_wait_s=retry_wait_s,
                    model_requested=model,
                    model_id_map=self._model_id_map or None,
                )
            except _MalformedResponse as exc:
                _fail_transient(str(exc))
                continue
        raise TransientError(  # pragma: no cover - loop always returns/raises
            redact("request failed", self._api_key),
            retry_count=retry_count,
            retry_wait_s=retry_wait_s,
        )

    def http_get(self, path: str) -> object:
        """GET ``path`` (e.g. ``/v1/model/info``); parsed JSON returned.

        Single attempt: 401/403 -> ``AuthError``, other HTTP errors ->
        ``RequestError``, transient statuses / network / bad JSON ->
        ``TransientError``.
        """
        if not self._api_key:
            raise SetupError(
                "missing API key: set LITELLM_MASTER_KEY in the environment"
            )
        suffix = path if path.startswith("/") else "/" + path
        url = self.base_url + suffix
        request = urllib.request.Request(
            url, headers=self._headers(), method="GET"
        )
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                raw = response.read()
                if isinstance(raw, str):
                    raw = raw.encode("utf-8")
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            error_text = _read_error_body(exc)
            message = f"HTTP {status}: {error_text}" if error_text else f"HTTP {status}"
            message = redact(message, self._api_key)
            if status in (401, 403):
                raise AuthError(message, status=status) from None
            if _is_transient_status(status):
                raise TransientError(message, status=status) from None
            raise RequestError(message, status=status) from None
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.HTTPException,
            OSError,
        ) as exc:
            raise TransientError(
                redact(f"connection error: {exc}", self._api_key)
            ) from None
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise TransientError("response body is not valid JSON") from None

    def fetch_model_info(self) -> object:
        """GET /v1/model/info; returns the parsed payload.

        Also refreshes the id -> upstream map used to resolve the
        ``x-litellm-model-id`` header when no name header is present.
        """
        payload = self.http_get("/v1/model/info")
        try:
            self._model_id_map = build_model_id_map(payload)
        except Exception:
            pass
        return payload
