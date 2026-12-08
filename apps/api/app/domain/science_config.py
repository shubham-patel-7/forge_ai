"""Schema for science defaults. Pure: parses a mapping, does no file or network I/O.

The file is read by `app.science`; engines receive a `ScienceDefaults` instance.
"""

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

SUPPORTED_SCHEMA_VERSION = 1


class ScienceValue(BaseModel):
    """One evidence-graded default (science spec, "How to use this document" #1)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: float | int | str | list[float]
    unit: str = Field(min_length=1)
    evidence_grade: str = Field(pattern=r"^[ABC](/[ABC])?$")
    source: str = Field(min_length=3)
    reviewed_by: str | None = None
    reviewed_at: date | None = None

    @model_validator(mode="after")
    def _review_fields_travel_together(self) -> "ScienceValue":
        if (self.reviewed_by is None) != (self.reviewed_at is None):
            raise ValueError("reviewed_by and reviewed_at must both be set or both be null")
        return self

    @property
    def is_reviewed(self) -> bool:
        return self.reviewed_by is not None

    def number(self) -> float:
        if isinstance(self.value, bool) or not isinstance(self.value, int | float):
            raise TypeError(f"expected a number, got {type(self.value).__name__}")
        return float(self.value)

    def numbers(self) -> tuple[float, ...]:
        if not isinstance(self.value, list):
            raise TypeError(f"expected a list of numbers, got {type(self.value).__name__}")
        return tuple(float(v) for v in self.value)


class ScienceDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int
    safety_rails: dict[str, ScienceValue]
    assessment: dict[str, ScienceValue] = Field(default_factory=dict)
    training: dict[str, ScienceValue] = Field(default_factory=dict)
    alternatives: dict[str, ScienceValue] = Field(default_factory=dict)
    pattern_similarity: dict[str, ScienceValue] = Field(default_factory=dict)
    profile_similarity: dict[str, ScienceValue] = Field(default_factory=dict)
    progression: dict[str, ScienceValue] = Field(default_factory=dict)
    nutrition: dict[str, ScienceValue] = Field(default_factory=dict)
    coach: dict[str, ScienceValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known_schema(self) -> "ScienceDefaults":
        if self.schema_version != SUPPORTED_SCHEMA_VERSION:
            raise ValueError(f"unsupported schema_version {self.schema_version}")
        if not self.safety_rails:
            raise ValueError("safety_rails must not be empty")
        return self

    def rail(self, key: str) -> float:
        """Numeric value of a safety rail. Unknown keys fail loudly: never fall back to a guess."""
        try:
            return self.safety_rails[key].number()
        except KeyError:
            raise KeyError(f"unknown safety rail: {key}") from None

    def assessment_number(self, key: str) -> float:
        """Numeric assessment default (science spec §3). Unknown keys fail loudly."""
        try:
            return self.assessment[key].number()
        except KeyError:
            raise KeyError(f"unknown assessment default: {key}") from None

    def assessment_numbers(self, key: str) -> tuple[float, ...]:
        """A list-valued assessment default, e.g. the coefficients of one equation."""
        try:
            return self.assessment[key].numbers()
        except KeyError:
            raise KeyError(f"unknown assessment default: {key}") from None

    def training_number(self, key: str) -> float:
        """Numeric training default (science spec §4). Unknown keys fail loudly."""
        try:
            return self.training[key].number()
        except KeyError:
            raise KeyError(f"unknown training default: {key}") from None

    def training_numbers(self, key: str) -> tuple[float, ...]:
        try:
            return self.training[key].numbers()
        except KeyError:
            raise KeyError(f"unknown training default: {key}") from None

    def alt(self, key: str) -> ScienceValue:
        """An alternatives-engine default (build plan §5.3). Unknown keys fail loudly."""
        try:
            return self.alternatives[key]
        except KeyError:
            raise KeyError(f"unknown alternatives default: {key}") from None

    def prog(self, key: str) -> float:
        """A progression, record or readiness default (build plan §5.4). Unknown keys fail."""
        try:
            return self.progression[key].number()
        except KeyError:
            raise KeyError(f"unknown progression default: {key}") from None

    def nut(self, key: str) -> float:
        """A nutrition, maintenance or diet-plan default (science spec §6-7). Unknown keys fail."""
        try:
            return self.nutrition[key].number()
        except KeyError:
            raise KeyError(f"unknown nutrition default: {key}") from None

    def coach_number(self, key: str) -> float:
        """A coach insight-rule threshold (build plan M8). Unknown keys fail loudly."""
        try:
            return self.coach[key].number()
        except KeyError:
            raise KeyError(f"unknown coach default: {key}") from None

    def nut_range(self, key: str) -> tuple[float, float]:
        low, high = self.nutrition[key].numbers()
        return low, high

    def pair(self, table: str, a: str, b: str) -> float:
        """Similarity of two different values; 1 when equal, 0 when the pair is not listed."""
        if a == b:
            return 1.0
        pairs = self.pattern_similarity if table == "pattern" else self.profile_similarity
        found = pairs.get(f"{a}|{b}") or pairs.get(f"{b}|{a}")
        return found.number() if found else 0.0

    def unreviewed(self) -> list[str]:
        return sorted(k for k, v in self.safety_rails.items() if not v.is_reviewed)

    def unreviewed_assessment(self) -> list[str]:
        return sorted(k for k, v in self.assessment.items() if not v.is_reviewed)


def parse_science_defaults(raw: dict[str, Any]) -> ScienceDefaults:
    return ScienceDefaults.model_validate(raw)
