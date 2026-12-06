"""A number that says where it came from (rule 8)."""

from dataclasses import dataclass
from typing import Literal

Source = Literal["measured", "calculated", "estimated", "user_entered"]


@dataclass(frozen=True, slots=True)
class Labelled:
    value: float
    unit: str
    source: Source
    formula_name: str | None = None
    formula_version: str | None = None
    caveat: str | None = None
