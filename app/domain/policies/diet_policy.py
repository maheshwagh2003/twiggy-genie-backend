from app.domain.policies.types import Violation

# profile diet -> dish veg_types it may eat
_ALLOWED = {
    "veg": {"veg"},
    "jain": {"veg"},  # plus jain_friendly, checked below
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}
_STRICTNESS = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}


def stricter_diet(profile_diet: str, requested: str | None) -> str:
    """A search/tool argument can tighten the diet but never loosen the profile's."""
    if requested is None or requested not in _STRICTNESS:
        return profile_diet
    return profile_diet if _STRICTNESS[profile_diet] >= _STRICTNESS[requested] else requested


def check_diet(diet: str, veg_type: str, jain_friendly: bool) -> Violation | None:
    allowed = _ALLOWED.get(diet)
    if allowed is None:  # unknown diet value: fail closed
        return Violation("diet_violation", f"Unknown diet '{diet}'")
    if veg_type not in allowed:
        return Violation("diet_violation", f"Not suitable for a {diet} diet ({veg_type} dish)")
    if diet == "jain" and jain_friendly is not True:
        return Violation("diet_violation", "Not marked Jain-friendly")
    return None