"""Validation helpers for model-proxy configuration data."""


def validate_chain(chain):
    """Check one fallback chain; return a list of problems (empty = ok)."""
    problems = []
    if not isinstance(chain, list):
        return ["chain is not a list"]
    if not chain:
        return ["chain is empty"]
    for entry in chain:
        if not isinstance(entry, str) or not entry.strip():
            problems.append("chain entry is not a non-empty string")
            break
    seen = set()
    for entry in chain:
        if entry in seen:
            problems.append("chain has duplicate entries")
            break
        seen.add(entry)
    return problems


def check_chain(chain):
    """Validate a chain for the final config; return all problems."""
    return validate_chain(chain)
