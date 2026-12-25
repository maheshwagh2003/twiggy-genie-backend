"""Single source of truth for allergen vocabulary. Used by profiles, search and the policy engine."""
import re

_GROUPS = {
    "peanut": ("peanut", "peanuts", "groundnut", "groundnuts", "monkey_nut"),
    "tree_nut": ("tree_nut", "tree_nuts", "treenut", "treenuts", "almond", "almonds", "cashew", "cashews",
                 "walnut", "walnuts", "pistachio", "pistachios", "hazelnut", "hazelnuts", "pecan"),
    "dairy": ("dairy", "milk", "lactose", "cheese", "butter", "ghee", "cream", "curd", "yogurt", "yoghurt", "paneer"),
    "gluten": ("gluten", "wheat", "maida", "barley", "rye"),
    "egg": ("egg", "eggs"),
    "soy": ("soy", "soya", "soybean", "soybeans"),
    "shellfish": ("shellfish", "prawn", "prawns", "shrimp", "crab", "lobster"),
    "fish": ("fish",),
    "sesame": ("sesame", "til"),
}
_TERM_TO_TAGS: dict[str, tuple[str, ...]] = {t: (tag,) for tag, terms in _GROUPS.items() for t in terms}
_TERM_TO_TAGS.update({"nut": ("peanut", "tree_nut"), "nuts": ("peanut", "tree_nut")})  # ambiguous: block both

KNOWN_TAGS = frozenset(_GROUPS)


def _key(term: str) -> str:
    return re.sub(r"[\s\-]+", "_", term.strip().lower())


def canonicalize(term: str) -> tuple[str, ...]:
    """Map a user/dataset term to canonical tags. Unknown terms are kept verbatim (and matched verbatim),
    so an allergen we don't recognise can still block a dish that carries the same tag."""
    k = _key(term)
    return _TERM_TO_TAGS.get(k, (k,)) if k else ()


def canonicalize_many(terms) -> list[str]:
    out: list[str] = []
    for t in terms or []:
        if not isinstance(t, str):
            continue
        for tag in canonicalize(t):
            if tag not in out:
                out.append(tag)
    return out