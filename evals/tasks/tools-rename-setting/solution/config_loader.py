"""Load the client configuration into a Settings object."""
import math


class Settings:
    def __init__(self, timeout_ms, timeout_s=5, retries=0, label=""):
        self.timeout_ms = timeout_ms
        self.timeout_s = timeout_s
        self.retries = retries
        self.label = label


def _to_ms(seconds):
    """Seconds to integer milliseconds, rounding half up."""
    return math.floor(float(seconds) * 1000 + 0.5)


def load_settings(cfg):
    """Return Settings from a config dict.

    New configs use timeout_ms (integer milliseconds, used as-is).
    Legacy configs use request_timeout (seconds, converted). When both
    are present timeout_ms wins. Default is 30000 ms.
    """
    if not isinstance(cfg, dict):
        raise ValueError("config must be a dict")
    if "timeout_ms" in cfg:
        timeout_ms = int(cfg["timeout_ms"])
    elif "request_timeout" in cfg:
        timeout_ms = _to_ms(cfg["request_timeout"])
    else:
        timeout_ms = 30000
    return Settings(
        timeout_ms,
        timeout_s=float(cfg.get("timeout_s", 5)),
        retries=int(cfg.get("retries", 0)),
        label=str(cfg.get("label", "")),
    )
