"""Profile catalog lookup by canonical model name."""

from names import canonical_model_name
from profiles_data import PROFILES


def lookup_profile(model_name):
    """Return the profile dict for ``model_name``, or None if unknown.

    The lookup key is the canonical form of the requested name; the
    catalog keys are canonical by construction.
    """
    key = canonical_model_name(model_name)
    return PROFILES.get(key)
