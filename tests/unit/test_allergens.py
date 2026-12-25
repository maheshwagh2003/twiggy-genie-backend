import glob
import json
from pathlib import Path

import pytest

from app.domain.allergens import KNOWN_TAGS, canonicalize, canonicalize_many
from app.domain.policies.allergen_policy import check_allergens
from app.agent.confirmation import is_affirmative


def test_synonyms_expand():
    assert canonicalize("nuts") == ("peanut", "tree_nut")
    assert canonicalize("Tree Nuts") == ("tree_nut",)
    assert canonicalize("milk") == ("dairy",) and canonicalize("prawns") == ("shellfish",)
    assert canonicalize("wheat") == ("gluten",) and canonicalize("Soya") == ("soy",)
    assert canonicalize("kryptonite") == ("kryptonite",)          # unknown terms are kept verbatim
    assert canonicalize_many(["nuts", "peanut", "Eggs"]) == ["peanut", "tree_nut", "egg"]


def test_policy_uses_synonyms():
    assert check_allergens(["nuts"], ["peanut"]).code == "allergen_violation"
    assert check_allergens(["milk"], ["dairy"]).code == "allergen_violation"
    assert check_allergens(["prawn"], ["dairy"]) is None


def test_every_dataset_allergen_tag_is_known():
    paths = glob.glob(str(Path(__file__).parents[3] / "dataset" / "raw" / "**" / "dishes.json"), recursive=True)
    if not paths:
        pytest.skip("dataset not present")
    tags = {a for d in json.load(open(paths[0], encoding="utf-8")) for a in d["allergens"]}
    unknown = {t for t in tags if not set(canonicalize(t)) <= KNOWN_TAGS}
    assert not unknown, f"add these dataset allergen tags to app/domain/allergens.py: {sorted(unknown)}"


@pytest.mark.parametrize("text,expected", [
    ("haan kar do", True), ("bilkul, order kar do", True), ("theek hai", True), ("हाँ, ऑर्डर कर दो", True),
    ("बिल्कुल", True), ("nahi ruko", False), ("नहीं", False), ("haan but make it two", False),
])
def test_hinglish_approvals(text, expected):
    assert is_affirmative(text) is expected