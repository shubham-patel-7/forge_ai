"""Open Food Facts barcode lookup (ODbL). Only the barcode is sent; nothing about the user."""

import asyncio
import json
import urllib.error
import urllib.request
from dataclasses import dataclass

from app.config import get_settings

SOURCE = {
    "name": "Open Food Facts",
    "licence": "Open Database License (ODbL) 1.0",
    "licence_url": "https://opendatacommons.org/licenses/odbl/1-0/",
    "attribution_text": "Product data from Open Food Facts (openfoodfacts.org), "
    "available under the Open Database License.",
    "share_alike": True,
}
FIELDS = "product_name,brands,nutriments,serving_quantity,allergens_tags"
TIMEOUT_S = 5
# A generic client name: no personal or account details go to the third party.
USER_AGENT = "FORGE-AI/0.2 (fitness app; barcode lookup)"
ALLERGENS = {
    "en:milk": "dairy",
    "en:eggs": "egg",
    "en:fish": "fish",
    "en:gluten": "gluten",
    "en:nuts": "nuts",
    "en:peanuts": "peanuts",
    "en:sesame-seeds": "sesame",
    "en:crustaceans": "shellfish",
    "en:molluscs": "shellfish",
    "en:soybeans": "soy",
}


@dataclass(frozen=True, slots=True)
class Product:
    name: str
    brand: str | None
    energy_kcal: float
    protein_g: float
    fat_g: float
    carbs_g: float
    fibre_g: float | None
    serving_g: float | None
    allergens: tuple[str, ...]


class OffUnavailableError(Exception):
    """The service could not be reached; different from "no such product"."""


def _number(n: dict[str, object], key: str) -> float | None:
    value = n.get(key)
    try:
        return float(value) if value is not None else None  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def parse(payload: dict[str, object]) -> Product | None:
    """A product with the four core nutrients per 100 g, or None. Values are never guessed."""
    if payload.get("status") != 1 or not isinstance(payload.get("product"), dict):
        return None
    p: dict[str, object] = payload["product"]  # type: ignore[assignment]
    n: dict[str, object] = p.get("nutriments") or {}  # type: ignore[assignment]
    core = [
        _number(n, k)
        for k in ("energy-kcal_100g", "proteins_100g", "fat_100g", "carbohydrates_100g")
    ]
    name = str(p.get("product_name") or "").strip()
    if not name or any(v is None or v < 0 for v in core):
        return None
    raw_tags = p.get("allergens_tags")
    tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else []
    return Product(
        name=name[:160],
        brand=(str(p.get("brands") or "").split(",")[0].strip() or None),
        energy_kcal=core[0],  # type: ignore[arg-type]
        protein_g=core[1],  # type: ignore[arg-type]
        fat_g=core[2],  # type: ignore[arg-type]
        carbs_g=core[3],  # type: ignore[arg-type]
        fibre_g=_number(n, "fiber_100g"),
        serving_g=_number(p, "serving_quantity"),
        allergens=tuple(sorted({ALLERGENS[t] for t in tags if t in ALLERGENS})),
    )


def _get(url: str) -> dict[str, object]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            data: dict[str, object] = json.loads(response.read())
            return data
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"status": 0}
        raise OffUnavailableError(str(exc)) from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise OffUnavailableError(str(exc)) from exc


async def lookup(code: str) -> Product | None:
    settings = get_settings()
    if not settings.open_food_facts_enabled:
        return None
    url = f"{settings.open_food_facts_url}/api/v2/product/{code}.json?fields={FIELDS}"
    return parse(await asyncio.to_thread(_get, url))
