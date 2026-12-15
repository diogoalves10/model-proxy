"""Build the final config dict from profile data."""

from profiles_data import PROFILES, TIERS

FALLBACKS = {}


def build_profile(name, data=None):
    """Return {"profile": name, "tiers": {...}} for one profile."""
    source = PROFILES if data is None else data
    if name not in source:
        raise ValueError(f"unknown profile: {name}")
    tiers = {}
    for tier in TIERS:
        tiers[tier] = list(source[name][tier])
    return {"profile": name, "tiers": tiers}
