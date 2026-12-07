"""Build app/seed/foods_usda.json from USDA FoodData Central SR Legacy CSVs (public domain).

    uv run python scripts/import_usda.py ../../data/raw/usda/sr_legacy/<unzipped folder>

Takes only the foods listed in app/seed/food_picks.yaml. Nutrients come from USDA and are
never edited here (science spec §6.5). Cooked foods linked to a raw one get a yield factor
from protein mass balance (raw protein / cooked protein), labelled as calculated.
"""

import csv
import json
import sys
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent.parent
PICKS = HERE / "app/seed/food_picks.yaml"
OUT = HERE / "app/seed/foods_usda.json"
NUTRIENTS = {
    "1008": "energy_kcal",
    "1003": "protein_g",
    "1004": "fat_g",
    "1005": "carbs_g",
    "1079": "fibre_g",
    "2000": "sugars_g",
    "1258": "saturated_fat_g",
    "1093": "sodium_mg",
}
MAX_USDA_PORTIONS = 4
MIN_PROTEIN_FOR_YIELD = 2.0  # below this the mass balance is too noisy to use
YIELD_FORMULA = "protein_mass_balance/1"


def _rows(folder: Path, name: str) -> csv.DictReader[str]:
    return csv.DictReader((folder / name).open(encoding="utf-8"))


def _portion_label(row: dict[str, str], units: dict[str, str]) -> str:
    """ "1 cup", "1 large", "1 piece": USDA amount, unit (when known) and its description."""
    unit = units.get(row["measure_unit_id"], "")
    parts = [row["amount"].removesuffix(".0"), "" if unit == "undetermined" else unit,
             row["modifier"], row["portion_description"]]  # fmt: skip
    return " ".join(" ".join(parts).split())[:60]


def build(folder: Path) -> list[dict[str, Any]]:
    picks = yaml.safe_load(PICKS.read_text())
    wanted = {str(p["fdc"]): p for p in picks["foods"]}
    if len(wanted) != len(picks["foods"]):
        raise SystemExit("food_picks.yaml lists a food twice")
    names = {
        r["fdc_id"]: r["description"] for r in _rows(folder, "food.csv") if r["fdc_id"] in wanted
    }
    if missing := set(wanted) - set(names):
        raise SystemExit(f"not in this USDA release: {sorted(missing)}")
    values: dict[str, dict[str, float]] = {i: {} for i in wanted}
    for r in _rows(folder, "food_nutrient.csv"):
        if r["fdc_id"] in wanted and r["nutrient_id"] in NUTRIENTS:
            values[r["fdc_id"]][NUTRIENTS[r["nutrient_id"]]] = float(r["amount"])
    units = {r["id"]: r["name"] for r in _rows(folder, "measure_unit.csv")}
    portions: dict[str, list[dict[str, Any]]] = {i: [] for i in wanted}
    for r in _rows(folder, "food_portion.csv"):
        if r["fdc_id"] in wanted and len(portions[r["fdc_id"]]) < MAX_USDA_PORTIONS:
            grams = float(r["gram_weight"])
            if grams > 0:
                label = _portion_label(r, units)
                portions[r["fdc_id"]].append({"label": label, "grams": grams, "draft": False})

    foods = []
    for fdc, pick in wanted.items():
        found = values[fdc]
        for core in ("energy_kcal", "protein_g", "fat_g", "carbs_g"):
            if core not in found:
                raise SystemExit(f"{fdc} has no {core} in USDA: never invent nutrient values")
        servings = [
            {"label": m["label"], "grams": float(m["grams"]), "draft": bool(m.get("draft")),
             "default": bool(m.get("default"))}
            for m in pick.get("measures", [])
        ] + portions[fdc]  # fmt: skip
        seen: set[str] = set()
        servings = [s for s in servings if not (s["label"] in seen or seen.add(s["label"]))]  # type: ignore[func-returns-value]
        yield_factor = None
        raw = pick.get("raw")
        if raw is not None:
            if str(raw) not in wanted:
                raise SystemExit(f"{fdc}: raw counterpart {raw} is not in the picks")
            p_raw, p_cooked = values[str(raw)]["protein_g"], found["protein_g"]
            if p_raw >= MIN_PROTEIN_FOR_YIELD and p_cooked >= MIN_PROTEIN_FOR_YIELD:
                yield_factor = round(p_raw / p_cooked, 2)
        foods.append({
            "external_id": fdc,
            "name": pick["name"],
            "usda_name": names[fdc],
            "state": pick["state"],
            "raw_external_id": str(raw) if raw is not None else None,
            "yield_factor": yield_factor,
            "yield_formula": YIELD_FORMULA if yield_factor else None,
            "per_100g": {k: found[k] for k in sorted(found)},
            "servings": servings,
            "diet": pick["diet"],
            "allergens": sorted(pick.get("allergens", [])),
            "tags": sorted(pick.get("tags", [])),
            "roles": pick.get("roles", []),
            "region": pick.get("region"),
            "cost": pick.get("cost", 2),
            "prep_min": pick.get("prep", 10),
            "step": pick.get("step"),
        })  # fmt: skip
    return sorted(foods, key=lambda f: f["name"])


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    foods = build(Path(sys.argv[1]))
    picks = yaml.safe_load(PICKS.read_text())
    payload = {"source": picks["source"], "roles": picks["roles"], "foods": foods}
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {len(foods)} foods to {OUT.relative_to(HERE)}")


if __name__ == "__main__":
    main()
