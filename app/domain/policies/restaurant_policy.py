from app.domain.policies.types import Violation


def check_open(restaurant) -> Violation | None:
    if not restaurant.is_open:
        return Violation("restaurant_closed", f"{restaurant.name} is currently closed and not taking orders")
    return None
