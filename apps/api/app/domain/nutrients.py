"""Gram-based nutrient arithmetic (science spec §6.2, §6.5). Pure.

Foods store nutrients per 100 g in one state (raw, cooked or as sold). Nothing here converts
between states silently: the only conversion is `raw_grams_for_cooked`, which needs an
explicit yield factor (cooked weight / raw weight).
"""

from collections.abc import Iterable
from dataclasses import dataclass, fields

from app.domain.science_config import ScienceDefaults


@dataclass(frozen=True, slots=True)
class Nutrients:
    energy_kcal: float = 0.0
    protein_g: float = 0.0
    fat_g: float = 0.0
    carbs_g: float = 0.0
    fibre_g: float = 0.0

    def __add__(self, other: "Nutrients") -> "Nutrients":
        return Nutrients(*(getattr(self, f.name) + getattr(other, f.name) for f in fields(self)))

    def scaled(self, factor: float) -> "Nutrients":
        return Nutrients(*(getattr(self, f.name) * factor for f in fields(self)))

    def rounded(self, digits: int = 1) -> "Nutrients":
        return Nutrients(*(round(getattr(self, f.name), digits) for f in fields(self)))


def for_grams(per_100g: Nutrients, grams: float) -> Nutrients:
    if grams <= 0:
        raise ValueError("grams must be positive")
    return per_100g.scaled(grams / 100)


def total(items: Iterable[Nutrients]) -> Nutrients:
    out = Nutrients()
    for item in items:
        out = out + item
    return out


def recipe(
    ingredients: Iterable[tuple[Nutrients, float]], servings: int, cooked_weight_g: float | None
) -> tuple[Nutrients, Nutrients | None]:
    """Per serving, and per 100 g of the cooked dish when its weight is known.

    Ingredients are weighed in the state their food record describes (usually raw); water
    lost or gained in cooking changes the weight, not the nutrients.
    """
    if servings < 1:
        raise ValueError("servings must be at least 1")
    whole = total(for_grams(n, g) for n, g in ingredients)
    per_100 = whole.scaled(100 / cooked_weight_g) if cooked_weight_g else None
    return whole.scaled(1 / servings), per_100


def atwater_kcal(n: Nutrients) -> float:
    return 4 * n.protein_g + 4 * n.carbs_g + 9 * n.fat_g


def energy_mismatch(n: Nutrients, cfg: ScienceDefaults) -> bool:
    """Stated energy far from 4/4/9: flagged for review, never corrected (science spec §6.2)."""
    computed = atwater_kcal(n)
    reference = max(n.energy_kcal, computed)
    if reference < 20:  # water, tea, spices: percentages are meaningless this close to zero
        return False
    return abs(n.energy_kcal - computed) / reference * 100 > cfg.nut("atwater_mismatch_pct")


def raw_grams_for_cooked(cooked_g: float, yield_factor: float) -> float:
    if yield_factor <= 0:
        raise ValueError("yield_factor must be positive")
    return cooked_g / yield_factor
