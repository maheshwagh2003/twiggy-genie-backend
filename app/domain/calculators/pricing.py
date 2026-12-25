from dataclasses import dataclass
from decimal import Decimal

_CENT = Decimal("0.01")


@dataclass(frozen=True)
class Totals:
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal


def compute_totals(subtotal: Decimal, delivery_fee: Decimal) -> Totals:
    subtotal = subtotal.quantize(_CENT)
    fee = delivery_fee.quantize(_CENT) if subtotal > 0 else Decimal("0.00")
    return Totals(subtotal, fee, subtotal + fee)