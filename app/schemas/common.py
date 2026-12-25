from decimal import Decimal
from enum import Enum
from typing import Annotated

from pydantic import BeforeValidator, PlainSerializer

from app.domain.allergens import canonicalize_many


class Diet(str, Enum):
    veg = "veg"
    jain = "jain"
    eggetarian = "eggetarian"
    nonveg = "nonveg"


_DIET_ALIASES = {
    "vegetarian": "veg", "veg": "veg",
    "egg": "eggetarian", "eggetarian": "eggetarian", "ovo": "eggetarian",
    "jain": "jain",
    "nonveg": "nonveg", "non_veg": "nonveg", "non-veg": "nonveg", "non veg": "nonveg",
    "non-vegetarian": "nonveg", "non vegetarian": "nonveg", "nonvegetarian": "nonveg",
}

_CITY_ALIASES = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "delhi": "Delhi", "new delhi": "Delhi", "ncr": "Delhi",
    "hyderabad": "Hyderabad",
    "chennai": "Chennai", "madras": "Chennai",
    "pune": "Pune", "poona": "Pune",
}
KNOWN_CITIES = sorted(set(_CITY_ALIASES.values()))


def canonical_city(value: str) -> str:
    s = " ".join(value.split())
    return _CITY_ALIASES.get(s.lower(), s)


def _norm_diet(v):
    if isinstance(v, str):
        return _DIET_ALIASES.get(v.strip().lower(), v)
    return v


def _norm_allergens(v):
    if v is None:
        return []
    if not isinstance(v, (list, tuple)):
        raise ValueError("allergens must be a list of strings")
    for item in v:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("allergens must be non-empty strings")
        if len(item.strip()) > 40:
            raise ValueError("allergen name too long")
    out = canonicalize_many(v)
    if len(out) > 20:
        raise ValueError("too many allergens")
    return out


def _norm_city(v):
    return canonical_city(v) if isinstance(v, str) else v


DietField = Annotated[Diet, BeforeValidator(_norm_diet)]
AllergenList = Annotated[list[str], BeforeValidator(_norm_allergens)]
CityField = Annotated[str, BeforeValidator(_norm_city)]

# Money is Decimal internally; JSON output is a plain number.
Money = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]