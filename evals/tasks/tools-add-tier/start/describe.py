"""Human-readable profile summary."""

from profiles_data import PROFILES, TIERS


def describe_profile(name, data=None):
    """Return summary lines, one per tier, in tier order plus profile."""
    source = PROFILES if data is None else data
    if name not in source:
        raise ValueError(f"unknown profile: {name}")
    lines = [f"profile: {name}"]
    for tier in TIERS:
        lines.append(f"{tier}: {source[name][tier][0]}")
    return "\n".join(lines)
