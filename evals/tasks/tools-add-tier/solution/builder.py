"""Build the final config dict from profile data."""

from profiles_data import PROFILES, TIERS

FALLBACKS = {"review": ["planner"]}


def build_profile(name, data=None):
    """Return {"profile": name, "tiers": {...}} for one profile.

    review falls back to the profile's planner chain when the profile
    does not define review itself.
    """
    source = PROFILES if data is None else data
    if name not in source:
        raise ValueError(f"unknown profile: {name}")
    profile = source[name]
    tiers = {}
    for tier in TIERS:
        if tier == "review" and "review" not in profile:
            tiers[tier] = list(profile["planner"])
        else:
            tiers[tier] = list(profile[tier])
    return {"profile": name, "tiers": tiers}
