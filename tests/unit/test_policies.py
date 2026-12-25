from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app.domain.calculators.eta_calculator import estimate_eta, haversine_km
from app.domain.policies.allergen_policy import check_allergens
from app.domain.policies.budget_policy import check_budget, requires_high_value_confirmation
from app.domain.policies.diet_policy import check_diet, stricter_diet
from app.domain.policies.evaluate import evaluate_orderable
from app.simulator.order_simulator import reached_stages
from datetime import datetime, timedelta, timezone


@pytest.mark.parametrize("diet,vt,jain,ok", [
    ("veg", "veg", False, True), ("veg", "egg", False, False), ("veg", "nonveg", False, False),
    ("eggetarian", "egg", False, True), ("eggetarian", "nonveg", False, False),
    ("nonveg", "nonveg", False, True),
    ("jain", "veg", True, True), ("jain", "veg", False, False), ("jain", "egg", True, False),
])
def test_diet_matrix(diet, vt, jain, ok):
    assert (check_diet(diet, vt, jain) is None) == ok


def test_stricter_diet_never_loosens():
    assert stricter_diet("veg", "nonveg") == "veg"
    assert stricter_diet("nonveg", "jain") == "jain"
    assert stricter_diet("jain", None) == "jain"


def test_allergens():
    assert check_allergens(["peanut"], ["peanut", "dairy"]).code == "allergen_violation"
    assert check_allergens(["Peanuts"], ["peanut"]).code == "allergen_violation"
    assert check_allergens(["peanut"], ["dairy"]) is None
    assert check_allergens(["peanut"], None).code == "allergen_unknown"   # fail closed
    assert check_allergens([], None) is None                              # nothing to verify


def test_budget_and_high_value():
    assert check_budget(Decimal("300"), Decimal("250")).code == "budget_exceeded"
    assert check_budget(Decimal("300"), None) is None
    assert not requires_high_value_confirmation(Decimal("2000"))
    assert requires_high_value_confirmation(Decimal("2000.01"))


def test_orderable_reports_closed_unavailable_diet_allergen():
    dish = NS(name="X", veg_type="nonveg", jain_friendly=False, allergens=["peanut"], available=False)
    codes = [v.code for v in evaluate_orderable(diet="veg", allergens=["peanut"], dish=dish,
                                                restaurant=NS(name="R", is_open=False))]
    assert codes == ["restaurant_closed", "dish_unavailable", "diet_violation", "allergen_violation"]


def test_eta_formula():
    assert haversine_km(19.0, 72.8, 19.0, 72.8) == 0
    assert estimate_eta([10, 20], 5.0, 20.0, 5) == 40   # 20 prep + 5 handling + 15 travel
    assert estimate_eta([10], 0.0, 20.0, 5) == 16       # travel never below 1 minute


def test_simulator_progression():
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    names = lambda m, **kw: [s for s, _ in reached_stages(t0, 20, t0 + timedelta(minutes=m), enabled=True, speed=1.0, **kw)]
    assert names(0) == ["PLACED"]
    assert names(2) == ["PLACED", "ACCEPTED"]
    assert names(4) == ["PLACED", "ACCEPTED", "PREPARING"]
    assert names(13)[-1] == "OUT_FOR_DELIVERY"
    assert names(21) == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    off = reached_stages(t0, 20, t0 + timedelta(hours=5), enabled=False, speed=1.0)
    assert [s for s, _ in off] == ["PLACED"]