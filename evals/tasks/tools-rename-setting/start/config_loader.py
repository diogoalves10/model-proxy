"""Load the client configuration into a Settings object."""


class Settings:
    def __init__(self, request_timeout, timeout_s=5, retries=0, label=""):
        self.request_timeout = request_timeout
        self.timeout_s = timeout_s
        self.retries = retries
        self.label = label


def load_settings(cfg):
    """Return Settings from a config dict (request_timeout in seconds)."""
    if not isinstance(cfg, dict):
        raise ValueError("config must be a dict")
    return Settings(
        float(cfg.get("request_timeout", 30)),
        timeout_s=float(cfg.get("timeout_s", 5)),
        retries=int(cfg.get("retries", 0)),
        label=str(cfg.get("label", "")),
    )
