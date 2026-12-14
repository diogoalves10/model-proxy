"""Tests for alias_endpoint: GET /model-proxy/aliases on a real FastAPI app.

No litellm.proxy import in tests; register() is exercised with a fake module
in sys.modules. The routing fixture has no off-peak group, so the JSON is the
same at any time of day (clock-independent).
"""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import alias_endpoint  # noqa: E402
from fastapi import HTTPException, Request  # noqa: E402


def fake_auth(request: Request) -> bool:
    if request.headers.get("authorization") != "Bearer test-key":
        raise HTTPException(status_code=401, detail="nope")
    return True


ROUTING = {
    "profile": "test",
    "offpeak_aliases": [],
    "peak": {},
    "aliases": {
        "planner": {"chain": ["kimi-k3.1-pro", "glm-5.4"], "use": "planning"},
        "executor": {"chain": ["step-5", "minimax-m4"], "use": "writing code"},
    },
}
EXPECTED = {
    "version": 1,
    "profile": "test",
    "aliases": {
        "planner": {"model": "kimi-k3.1-pro", "fallbacks": ["glm-5.4"], "offpeak": False, "use": "planning"},
        "executor": {"model": "step-5", "fallbacks": ["minimax-m4"], "offpeak": False, "use": "writing code"},
    },
}


class EndpointTests(unittest.TestCase):
    def _client(self, routing):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        app = FastAPI()
        alias_endpoint.add_route(app, fake_auth)
        client = TestClient(app, raise_server_exceptions=False)
        return app, client

    def test_401_without_key_200_with_key(self) -> None:
        _, client = self._client(ROUTING)
        with patch.object(alias_endpoint, "load_routing", return_value=ROUTING):
            denied = client.get("/model-proxy/aliases")
            self.assertEqual(denied.status_code, 401)
            ok = client.get("/model-proxy/aliases", headers={"Authorization": "Bearer test-key"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json(), EXPECTED)

    def test_empty_routing_is_200_with_empty_aliases(self) -> None:
        _, client = self._client(ROUTING)
        with patch.object(alias_endpoint, "load_routing", return_value={}):
            ok = client.get("/model-proxy/aliases", headers={"Authorization": "Bearer test-key"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json(), {"version": 1, "profile": None, "aliases": {}})

    def test_add_route_twice_adds_one_route(self) -> None:
        app, _ = self._client(ROUTING)
        alias_endpoint.add_route(app, fake_auth)
        mine = [r for r in app.routes if getattr(r, "path", None) == "/model-proxy/aliases"]
        self.assertEqual(len(mine), 1)

    def test_register_without_proxy_module_does_nothing(self) -> None:
        with patch.dict(sys.modules):
            sys.modules.pop("litellm.proxy.proxy_server", None)
            out = StringIO()
            with redirect_stdout(out):
                alias_endpoint.register()
            self.assertEqual(out.getvalue(), "")

    def test_register_with_broken_fake_proxy_prints_once(self) -> None:
        broken = types.ModuleType("litellm.proxy.proxy_server")  # no .app attribute
        with patch.dict(sys.modules, {"litellm.proxy.proxy_server": broken}):
            with patch.object(alias_endpoint, "_reported", False):
                out = StringIO()
                with redirect_stdout(out):
                    alias_endpoint.register()
                    alias_endpoint.register()
                lines = [line for line in out.getvalue().splitlines() if line.startswith("[aliases]")]
        self.assertEqual(len(lines), 1)
        self.assertIn("AttributeError", lines[0])

    def test_hook_still_loads_when_the_endpoint_module_is_missing(self) -> None:
        # Load litellm first: patch.dict(sys.modules) would drop modules imported inside it.
        import opencode_session  # noqa: F401

        # Loaded from the file, as LiteLLM does with callbacks.
        spec = importlib.util.spec_from_file_location("hook_under_test", ROOT / "opencode_session.py")
        hook = importlib.util.module_from_spec(spec)
        out = StringIO()
        with patch.dict(sys.modules, {"alias_endpoint": None}), redirect_stdout(out):
            spec.loader.exec_module(hook)
        self.assertIsInstance(hook.proxy_handler_instance, hook.OpencodeSessionHook)
        self.assertEqual(out.getvalue().count("[aliases] endpoint not registered: "), 1)


if __name__ == "__main__":
    unittest.main()
