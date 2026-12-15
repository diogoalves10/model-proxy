"""Canonical model-name handling for the proxy config builder."""


def canonical_model_name(name):
    """Return the canonical form of a model name.

    The canonical form strips ONE provider prefix before the first
    "/", strips a trailing "@offpeak" suffix and lower-cases the
    result. Anything after the first "/" is kept whole.
    """
    text = str(name).strip()
    if "/" in text:
        text = text.split("/", 1)[1]
    if text.lower().endswith("@offpeak"):
        text = text[: -len("@offpeak")]
    return text.lower()
