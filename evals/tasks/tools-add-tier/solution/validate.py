"""Structural validation of profile data."""

from profiles_data import TIERS

_REQUIRED = ("planner", "executor", "fast", "trivial")


def validate_profiles(data):
    """Return a list of problems (empty means ok).

    review is a known tier but optional: a profile without it falls
    back to planner at build time.
    """
    problems = []
    if not isinstance(data, dict):
        return ["profiles must be a dict"]
    for profile_name, tiers in data.items():
        if not isinstance(tiers, dict):
            problems.append(f"profile '{profile_name}' must be a dict")
            continue
        for tier in _REQUIRED:
            if tier not in tiers:
                problems.append(f"profile '{profile_name}' missing tier '{tier}'")
        for tier, chain in tiers.items():
            if tier not in TIERS:
                problems.append(f"profile '{profile_name}' has unknown tier '{tier}'")
                continue
            if not isinstance(chain, list) or not chain:
                problems.append(f"profile '{profile_name}' tier '{tier}' must be a non-empty list")
                continue
            if any(not isinstance(m, str) or not m for m in chain):
                problems.append(f"profile '{profile_name}' tier '{tier}' has a bad entry")
    return problems
