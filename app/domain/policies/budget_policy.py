from decimal import Decimal

from app.domain.policies.types import Violation

HIGH_VALUE_THRESHOLD = Decimal("2000")


def check_budget(total: Decimal, budget: Decimal | None) -> Violation | None:
    if budget is not None and total > budget:
        return Violation(
            "budget_exceeded",
            f"Total ₹{total:.2f} is above your budget of ₹{budget:.2f}. Update your budget to proceed.")
    return None


def requires_high_value_confirmation(total: Decimal) -> bool:
    return total > HIGH_VALUE_THRESHOLD