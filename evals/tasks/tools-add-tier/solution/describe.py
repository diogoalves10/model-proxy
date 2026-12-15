"""Human-readable profile summary."""

from profiles_data import PROFILES, TIERS


def describe_profile(name, data=None):
    """Return summary lines, one per tier, in tier order plus profile.

    review shows the profile's review chain, or the planner chain when
    review is not defined (the fallback).
    """
    source = PROFILES if data is None else data
    if name not in source:
        raise ValueError(f"unknown profile: {name}")
    profile = source[name]
    lines = [f"profile: {name}"]
    for tier in TIERS:
        if tier == "review" and "review" not in profile:
            chain = profile["planner"]
        else:
            chain = profile[tier]
        lines.append(f"{tier}: {chain[0]}")
    return "\n".join(lines)
