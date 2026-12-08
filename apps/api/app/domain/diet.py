"""Weekly meal-plan generator (science spec §6.5). Pure and deterministic.

1. Hard filters remove foods: diet type, allergens, restrictions, dislikes. They are never
   relaxed to hit a target.
2. Each meal is a template of roles (grain, main, veg, ...). Foods for a role rotate through
   the week, preferring the user's region, budget and cooking time; a main dish appears at
   most `diet_max_same_main_per_week` times.
3. Gram amounts for the day are solved together against the day's targets (coordinate
   descent on a weighted least-squares error, inside each role's portion bounds), then
   rounded to practical steps. Fruit and vegetables get at least the daily floor.
4. Nutrients come only from the food records. A day that cannot land in tolerance is
   reported as such, never padded with invented values.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from app.domain.macros import Macros
from app.domain.nutrients import Nutrients, for_grams, raw_grams_for_cooked, total
from app.domain.science_config import ScienceDefaults

GENERATOR_VERSION = "diet-1"
DietType = Literal["vegan", "vegetarian", "eggetarian", "non_vegetarian"]
Restriction = Literal["no_beef", "no_pork", "halal", "jain"]
ALLERGENS = ("dairy", "egg", "fish", "gluten", "nuts", "peanuts", "sesame", "shellfish", "soy")

DIET_CLASSES: dict[str, frozenset[str]] = {
    "vegan": frozenset({"vegan"}),
    "vegetarian": frozenset({"vegan", "vegetarian"}),
    "eggetarian": frozenset({"vegan", "vegetarian", "egg"}),
    "non_vegetarian": frozenset({"vegan", "vegetarian", "egg", "meat", "fish"}),
}
# Restriction -> food tags or diet classes it excludes. Halal certification of meat is not
# modelled: only pork is removed, and the app says so.
RESTRICTION_TAGS: dict[str, frozenset[str]] = {
    "no_beef": frozenset({"beef"}),
    "no_pork": frozenset({"pork"}),
    "halal": frozenset({"pork"}),
    "jain": frozenset({"root", "honey", "meat", "fish", "egg"}),
}
MEALS: dict[int, tuple[str, ...]] = {
    2: ("lunch", "dinner"),
    3: ("breakfast", "lunch", "dinner"),
    4: ("breakfast", "lunch", "snack", "dinner"),
    5: ("breakfast", "snack", "lunch", "snack", "dinner"),
    6: ("breakfast", "snack", "lunch", "snack", "dinner", "snack"),
}
TEMPLATES: dict[str, tuple[str, ...]] = {
    "breakfast": ("b_grain", "b_protein", "fruit"),
    "lunch": ("grain", "main", "veg", "dairy", "fat"),
    "dinner": ("grain", "main", "veg", "fat"),
}
SNACKS = (("shake", "fruit"), ("nuts", "fruit"), ("dairy", "fruit"))
FRUIT_VEG = ("fruit", "veg")
BUDGET = {"low": 1, "medium": 2, "high": 3}
# Error weights: calories and protein matter most; protein above target is cheap.
WEIGHTS = {"energy_kcal": 3.0, "protein_g": 3.0, "fat_g": 1.0, "carbs_g": 1.0}
PROTEIN_OVER_WEIGHT = 0.3
SWEEPS = 200
MAIN_SPARE = 2


@dataclass(frozen=True, slots=True)
class Food:
    id: str
    name: str
    state: str
    per_100g: Nutrients
    diet: str
    allergens: frozenset[str] = frozenset()
    tags: frozenset[str] = frozenset()
    roles: tuple[str, ...] = ()
    region: str | None = None
    cost: int = 2
    prep_min: int = 10
    serving_label: str | None = None
    serving_g: float | None = None
    plan_by_serving: bool = False
    raw_id: str | None = None
    yield_factor: float | None = None


@dataclass(frozen=True, slots=True)
class Portion:
    min_g: float
    max_g: float
    step_g: float


@dataclass(frozen=True, slots=True)
class Request:
    diet_type: DietType
    allergens: frozenset[str] = frozenset()
    restrictions: frozenset[str] = frozenset()
    dislikes: frozenset[str] = frozenset()
    meals_per_day: int = 3
    max_cooking_minutes: int | None = None
    budget: str | None = None
    region: str | None = None
    seed: int = 0


@dataclass(frozen=True, slots=True)
class Item:
    food: Food
    grams: float
    role: str


@dataclass(frozen=True, slots=True)
class Meal:
    slot: str
    position: int
    items: tuple[Item, ...]


@dataclass(frozen=True, slots=True)
class Day:
    index: int
    meals: tuple[Meal, ...]
    totals: Nutrients
    target: Macros
    within_tolerance: bool


@dataclass(frozen=True, slots=True)
class Plan:
    days: tuple[Day, ...]
    within_tolerance: bool
    missing_roles: tuple[str, ...] = field(default_factory=tuple)


def allowed(food: Food, req: Request) -> bool:
    """The hard filters. Never relaxed."""
    if food.diet not in DIET_CLASSES[req.diet_type]:
        return False
    if food.allergens & req.allergens or food.id in req.dislikes:
        return False
    for r in req.restrictions:
        banned = RESTRICTION_TAGS.get(r, frozenset())
        if food.tags & banned or food.diet in banned:
            return False
    return True


def _penalty(food: Food, req: Request) -> int:
    score = 0
    if req.budget and food.cost > BUDGET[req.budget]:
        score += 1
    if req.max_cooking_minutes is not None and food.prep_min > req.max_cooking_minutes:
        score += 1
    if req.region and food.region != req.region:
        score += 1
    return score


def _rank(food: Food, role: str, req: Request) -> tuple[int, float, str]:
    """Best fit first. Mains carry the day's protein, so protein-dense ones lead."""
    density = 4 * food.per_100g.protein_g / max(food.per_100g.energy_kcal, 1)
    return _penalty(food, req), -density if role == "main" else 0.0, food.name


def _pools(foods: Sequence[Food], req: Request, needed: Mapping[str, int]) -> dict[str, list[Food]]:
    """Candidates per role, best-fitting first; at least `needed` of them when available."""
    ok = [f for f in foods if allowed(f, req)]
    pools: dict[str, list[Food]] = {}
    for role, least in needed.items():
        ranked = sorted((f for f in ok if role in f.roles), key=lambda f: _rank(f, role, req))
        if not ranked:
            continue
        best = _penalty(ranked[0], req)
        keep = [f for f in ranked if _penalty(f, req) == best]
        pool = keep if len(keep) >= least else ranked[: max(least, len(keep))]
        # Mains: the most protein-dense few, enough for the variety rule plus some spare.
        pools[role] = pool[: least + MAIN_SPARE] if role == "main" else pool
    return pools


def _slots(meals_per_day: int) -> list[tuple[str, tuple[str, ...]]]:
    out: list[tuple[str, tuple[str, ...]]] = []
    snack = 0
    for slot in MEALS[meals_per_day]:
        if slot == "snack":
            out.append((slot, SNACKS[snack % len(SNACKS)]))
            snack += 1
        else:
            two_meals = meals_per_day == 2 and slot == "lunch"  # fruit moves to lunch
            out.append((slot, (*TEMPLATES[slot], "fruit") if two_meals else TEMPLATES[slot]))
    return out


def _bounds(food: Food, role: str, portions: Mapping[str, Portion]) -> Portion:
    p = portions[role]
    if food.plan_by_serving and food.serving_g:
        g = food.serving_g
        return Portion(g, max(g, (p.max_g // g) * g), g)
    return p


KEYS = tuple(WEIGHTS)


def _goals(target: Macros) -> list[float]:
    return [max(_goal(target, k), 1.0) for k in KEYS]


def _goal(target: Macros, key: str) -> float:
    return {"energy_kcal": target.calories_kcal, "protein_g": target.protein_g,
            "fat_g": target.fat_g, "carbs_g": target.carbs_g}[key]  # fmt: skip


def _error(got: Sequence[float], goals: Sequence[float]) -> float:
    err = 0.0
    for k, key in enumerate(KEYS):
        r = (got[k] - goals[k]) / goals[k]
        w = PROTEIN_OVER_WEIGHT if key == "protein_g" and r > 0 else WEIGHTS[key]
        err += w * r * r
    return err


def _solve(items: Sequence[tuple[Food, Portion]], target: Macros) -> list[float]:
    goals = _goals(target)
    a = [[getattr(f.per_100g, key) / 100 for key in KEYS] for f, _ in items]  # per gram
    xs = [(p.min_g + p.max_g) / 2 for _, p in items]
    got = [sum(a[j][k] * xs[j] for j in range(len(xs))) for k in range(len(KEYS))]

    def move(j: int, new: float) -> None:
        for k in range(len(KEYS)):
            got[k] += a[j][k] * (new - xs[j])
        xs[j] = new

    for _ in range(SWEEPS):
        for j, (_, p) in enumerate(items):
            grad = hess = 0.0
            for k, key in enumerate(KEYS):
                r = (got[k] - goals[k]) / goals[k]
                w = PROTEIN_OVER_WEIGHT if key == "protein_g" and r > 0 else WEIGHTS[key]
                grad += 2 * w * r * a[j][k] / goals[k]
                hess += 2 * w * (a[j][k] / goals[k]) ** 2
            if hess > 0:
                move(j, min(p.max_g, max(p.min_g, xs[j] - grad / hess)))
    # Round to practical steps, then nudge one step at a time while the error falls.
    for j, (_, p) in enumerate(items):
        move(
            j, min(p.max_g, max(p.min_g, p.min_g + p.step_g * round((xs[j] - p.min_g) / p.step_g)))
        )
    best = _error(got, goals)
    improved = True
    while improved:
        improved = False
        for j, (_, p) in enumerate(items):
            for d in (p.step_g, -p.step_g):
                before = xs[j]
                if p.min_g <= before + d <= p.max_g:
                    move(j, before + d)
                    e = _error(got, goals)
                    if e < best - 1e-12:
                        best, improved = e, True
                        break
                    move(j, before)
    return xs


def within(got: Nutrients, target: Macros, cfg: ScienceDefaults) -> bool:
    kcal_tol = cfg.nut("diet_kcal_tolerance_pct") / 100
    macro_tol = cfg.nut("diet_macro_tolerance_pct") / 100
    return (
        abs(got.energy_kcal - target.calories_kcal) <= kcal_tol * target.calories_kcal
        and got.protein_g >= cfg.nut("diet_protein_min_pct") / 100 * target.protein_g
        and abs(got.fat_g - target.fat_g) <= macro_tol * target.fat_g
        and abs(got.carbs_g - target.carbs_g) <= macro_tol * max(target.carbs_g, 1)
    )


def generate(
    foods: Sequence[Food],
    portions: Mapping[str, Portion],
    req: Request,
    day_targets: Sequence[Macros],
    cfg: ScienceDefaults,
) -> Plan:
    if req.meals_per_day not in MEALS:
        raise ValueError("meals_per_day must be between 2 and 6")
    slots = _slots(req.meals_per_day)
    max_main = int(cfg.nut("diet_max_same_main_per_week"))
    mains_a_day = sum(r == "main" for _, roles in slots for r in roles)
    needed = {r: 1 for _, roles in slots for r in roles}
    needed["main"] = -(-mains_a_day * len(day_targets) // max_main)  # ceiling
    pools = _pools(foods, req, needed)
    missing = tuple(sorted(r for r in needed if r not in pools))
    used: dict[str, int] = {}
    days: list[Day] = []
    floor_fv = cfg.nut("diet_fruit_veg_g_per_day")
    for d, target in enumerate(day_targets):
        chosen: list[tuple[int, str, Food, str]] = []  # (meal position, slot, food, role)
        today_mains: set[str] = set()
        for pos, (slot, roles) in enumerate(slots):
            for k, role in enumerate(roles):
                pool = pools.get(role)
                if not pool:
                    continue
                start = (req.seed + d * 7 + pos * 3 + k) % len(pool)
                for step in range(len(pool)):
                    food = pool[(start + step) % len(pool)]
                    if role != "main" or (
                        used.get(food.id, 0) < max_main and food.id not in today_mains
                    ):
                        break
                if role == "main":
                    used[food.id] = used.get(food.id, 0) + 1
                    today_mains.add(food.id)
                chosen.append((pos, slot, food, role))
        bounded = [(f, _bounds(f, role, portions)) for _, _, f, role in chosen]
        fv = [i for i, (_, _, _, role) in enumerate(chosen) if role in FRUIT_VEG]
        if fv:  # raise the minimums so fruit and vegetables reach the daily floor
            short = floor_fv - sum(bounded[i][1].min_g for i in fv)
            for i in fv:
                f, p = bounded[i]
                lift = min(p.max_g - p.min_g, max(0.0, short / len(fv)))
                bounded[i] = (f, Portion(p.min_g + lift, p.max_g, p.step_g))
        grams = _solve(bounded, target)
        items = [Item(f, g, role) for (_, _, f, role), g in zip(chosen, grams, strict=True)]
        placed = list(zip((c[0] for c in chosen), items, strict=True))
        meals = tuple(
            Meal(slot, pos, tuple(it for p, it in placed if p == pos))
            for pos, (slot, _) in enumerate(slots)
        )
        got = total(for_grams(i.food.per_100g, i.grams) for i in items)
        days.append(Day(d, meals, got, target, within(got, target, cfg)))
    return Plan(tuple(days), all(day.within_tolerance for day in days), missing)


def shopping_list(plan: Plan, foods: Mapping[str, Food]) -> list[tuple[Food, float]]:
    """Weekly amounts to buy. Cooked foods with a known yield are bought raw, converted
    explicitly; the rest are listed in the state they are eaten."""
    need: dict[str, float] = {}
    for day in plan.days:
        for meal in day.meals:
            for item in meal.items:
                food = item.food
                if food.raw_id and food.yield_factor and food.raw_id in foods:
                    key, grams = food.raw_id, raw_grams_for_cooked(item.grams, food.yield_factor)
                else:
                    key, grams = food.id, item.grams
                need[key] = need.get(key, 0.0) + grams
    rounded = [(foods[k], float(-(-g // 10) * 10)) for k, g in need.items()]  # up to 10 g
    return sorted(rounded, key=lambda fg: fg[0].name)


def food_from_record(record: Mapping[str, Any], food_id: str, raw_id: str | None = None) -> Food:
    """Build a planner food from an import or database record (no I/O)."""
    n = record["per_100g"]
    default = next((s for s in record.get("servings", []) if s.get("default")), None)
    return Food(
        id=food_id,
        name=record["name"],
        state=record["state"],
        per_100g=Nutrients(
            n["energy_kcal"], n["protein_g"], n["fat_g"], n["carbs_g"], n.get("fibre_g") or 0.0
        ),
        diet=record["diet"],
        allergens=frozenset(record.get("allergens", [])),
        tags=frozenset(record.get("tags", [])),
        roles=tuple(record.get("roles", [])),
        region=record.get("region"),
        cost=int(record.get("cost", 2)),
        prep_min=int(record.get("prep_min", 10)),
        serving_label=default["label"] if default else None,
        serving_g=float(default["grams"]) if default else None,
        plan_by_serving=record.get("step") == "serving",
        raw_id=raw_id,
        yield_factor=record.get("yield_factor"),
    )
