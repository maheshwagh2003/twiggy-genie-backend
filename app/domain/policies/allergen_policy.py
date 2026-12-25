from app.domain.allergens import canonicalize_many
from app.domain.policies.types import Violation


def check_allergens(user_allergens, dish_allergens) -> Violation | None:
    wanted = set(canonicalize_many(user_allergens or []))
    if not wanted:
        return None  # no restriction, nothing to verify
    if not isinstance(dish_allergens, (list, tuple)):
        # restriction exists but the dish data is missing/unknown: FAIL CLOSED
        return Violation("allergen_unknown", "Allergen information is unavailable, so safety can't be verified")
    hits = sorted(wanted & set(canonicalize_many(dish_allergens)))
    if hits:
        return Violation("allergen_violation", f"Contains {', '.join(hits)}")
    return None