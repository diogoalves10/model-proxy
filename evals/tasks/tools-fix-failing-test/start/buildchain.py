"""Assemble the final per-alias fallback chain for the proxy config."""

from names import canonical_model_name
from catalog import lookup_profile
from validate import check_chain


def build_chain(alias_chain, requested_model):
    """Return the validated fallback chain for one alias.

    ``alias_chain`` is the ordered list of candidate model names and
    ``requested_model`` is the model the alias asks for first. Every
    name must resolve to a known profile; an unknown name raises
    ValueError naming it. The result moves every free model (tier
    "free" in the catalog) to the front, keeping their relative
    order, then the requested model, then the remaining models in
    their original relative order. Duplicates are removed.
    """
    if not alias_chain:
        raise ValueError("chain is empty")
    chain = list(alias_chain)
    problems = check_chain(chain)
    if problems:
        raise ValueError("; ".join(problems))
    for name in chain:
        if lookup_profile(name) is None:
            raise ValueError(f"unknown model: {name}")
    free = []
    rest = []
    for name in chain:
        profile = lookup_profile(name)
        if profile is not None and profile.get("tier") == "free":
            free.append(name)
        elif name != requested_model:
            rest.append(name)
    ordered = free + [requested_model] + rest
    seen = set()
    out = []
    for name in ordered:
        if name not in seen:
            seen.add(name)
            out.append(name)
    return out
