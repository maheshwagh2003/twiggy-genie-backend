from app.domain.policies.allergen_policy import check_allergens
from app.domain.policies.diet_policy import check_diet
from app.domain.policies.restaurant_policy import check_open
from app.domain.policies.types import Violation


def evaluate_suitability(*, diet: str, allergens, dish) -> list[Violation]:
    """Personal suitability only (diet + allergens). Used to annotate menus."""
    out = [check_diet(diet, dish.veg_type, dish.jain_friendly), check_allergens(allergens, dish.allergens)]
    return [v for v in out if v]


def evaluate_orderable(*, diet: str, allergens, dish, restaurant) -> list[Violation]:
    """Everything that must hold before a dish may be in a cart / order."""
    out: list[Violation] = []
    v = check_open(restaurant)
    if v:
        out.append(v)
    if not dish.available:
        out.append(Violation("dish_unavailable", f"{dish.name} is currently unavailable"))
    out.extend(evaluate_suitability(diet=diet, allergens=allergens, dish=dish))
    return out