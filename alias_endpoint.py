"""GET /model-proxy/aliases: real model behind each alias right now.

Registered on the LiteLLM FastAPI app by opencode_session.py (the proxy hook).
Importing litellm.proxy.proxy_server here would be slow and could be circular,
so register() looks the app up in sys.modules instead and stays silent when
not inside the proxy (unit tests). Never raises: the hook must always load.
"""

from __future__ import annotations

import sys
from typing import Any

from routing import alias_report, load_routing

PATH = "/model-proxy/aliases"

_reported = False


def add_route(app: Any, auth: Any) -> None:
    """Adds GET PATH to `app` behind `auth`; no-op if the path is already there."""
    from fastapi import Depends

    if any(getattr(r, "path", None) == PATH for r in getattr(app, "routes", [])):
        return

    def handler() -> dict[str, Any]:
        return alias_report(load_routing())

    app.get(PATH, dependencies=[Depends(auth)])(handler)


def register() -> None:
    """Registers the route on the running proxy app, if inside it. Never raises."""
    global _reported
    try:
        module = sys.modules.get("litellm.proxy.proxy_server")
        if module is None:
            return
        app = module.app
        from litellm.proxy.auth.user_api_key_auth import user_api_key_auth

        add_route(app, user_api_key_auth)
    except Exception as exc:  # noqa: BLE001 - logging once, proxy keeps starting
        if not _reported:
            _reported = True
            print(f"[aliases] endpoint not registered: {type(exc).__name__}: {exc}", flush=True)
