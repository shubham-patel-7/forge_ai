"""Original content shipped with FORGE and the loaders that read it.

This is the only place that reads the content YAML; `app.domain` receives plain objects.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.domain.alternatives import default_ceiling, load_profile
from app.domain.planner import Day, ExerciseInfo, Slot, Week

HERE = Path(__file__).parent


def _load(name: str) -> dict[str, Any]:
    with (HERE / name).open(encoding="utf-8") as fh:
        data: dict[str, Any] = yaml.safe_load(fh)
    return data


@lru_cache
def foods() -> dict[str, Any]:
    """USDA foods built by scripts/import_usda.py (public domain), with FORGE's tags."""
    data: dict[str, Any] = json.loads((HERE / "foods_usda.json").read_text(encoding="utf-8"))
    return data


@lru_cache
def catalogue() -> dict[str, Any]:
    return _load("catalogue.yaml")


@lru_cache
def programmes() -> dict[str, Any]:
    return _load("programmes.yaml")


def muscle_activations(spec: dict[str, Any]) -> dict[str, float]:
    return dict.fromkeys(spec["mu"], 1.0) | dict.fromkeys(spec.get("mu2", []), 0.5)


def equipment_groups(spec: dict[str, Any]) -> tuple[frozenset[str], ...]:
    return tuple(frozenset(g.split("|")) for g in spec.get("eq", []))


def profile_and_ceiling(spec: dict[str, Any]) -> tuple[str, str]:
    """How a catalogue exercise is loaded, and its resistance ceiling (`cap` overrides)."""
    categories = {slug: category for slug, (_, category) in catalogue()["equipment"].items()}
    profile = load_profile(spec.get("m", "load_reps"), equipment_groups(spec), categories)
    return profile, spec.get("cap") or default_ceiling(profile)


def exercise_infos() -> list[ExerciseInfo]:
    """The master catalogue as planner objects, keyed by slug. Used by tests."""
    return [
        ExerciseInfo(
            id=slug,
            name=s["n"],
            pattern=s["p"],
            modality=s.get("m", "load_reps"),
            muscles=muscle_activations(s),
            equipment=equipment_groups(s),
            high_impact=s.get("hi", False),
            skill=s.get("sk", 2),
            beginner=not s.get("adv", False),
            contraindications=frozenset(s.get("no", [])),
            heavy_barbell=s.get("heavy", False),
            order=order,
            unilateral=s.get("uni", False),
            profile=profile_and_ceiling(s)[0],
            ceiling=profile_and_ceiling(s)[1],
        )
        for order, (slug, s) in enumerate(catalogue()["exercises"].items())
    ]


def slot(key: str, main_scheme: str = "scheme_strength") -> Slot:
    """A slot from the library. "name:scheme" overrides the scheme."""
    name, _, override = key.partition(":")
    spec = programmes()["slots"][name]
    scheme = override or spec["scheme"]
    return Slot(
        intent=spec["intent"],
        category=spec["category"],
        patterns=tuple(spec["patterns"]),
        modality=spec["modality"],
        scheme=main_scheme if scheme == "main" else scheme,
        main=spec.get("main", False),
        low_impact=spec.get("low_impact", False),
    )


def with_rest_days(days: list[Day]) -> tuple[Day, ...]:
    """Rest days are real plan items, not gaps (science spec §4.2)."""
    taken = {d.day_index: d for d in days}
    return tuple(taken.get(i) or Day(i, "Rest", "rest") for i in range(7))


def library_weeks(key: str) -> list[Week]:
    block = programmes()["library"][key]
    weeks: list[Week] = []
    for number, spec in enumerate(block["weeks"], start=1):
        if spec["days"] == "same_as_previous":
            days = weeks[-1].days
        else:
            days = with_rest_days(
                [
                    Day(i, title, intensity, optional, tuple(slot(k) for k in keys))
                    for i, (title, intensity, optional, keys) in spec["days"].items()
                ]
            )
        weeks.append(
            Week(
                number,
                spec["phase"],
                days,
                band=spec.get("band"),
                focus=spec.get("focus"),
                deload=spec.get("deload", False),
            )
        )
    return weeks
