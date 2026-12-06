"""Shared API types. All quantities are metric; clients convert for display (rule 9)."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page[T](ApiModel):
    """Cursor pagination. Pass `next_cursor` back as `cursor` to get the next page."""

    items: list[T]
    next_cursor: str | None = None


Source = Literal["measured", "calculated", "estimated", "user_entered"]
IntensityTag = Literal["heavy", "moderate", "easy", "play", "rest"]
LoggingModality = Literal[
    "load_reps",
    "bodyweight_reps",
    "assisted_reps",
    "timed",
    "distance_time",
    "jump",
    "throw",
    "cardio_zone",
    "mobility",
    "free_activity",
]
SetType = Literal["warmup", "working", "drop", "failure"]
SetStatus = Literal["pending", "completed", "skipped"]
Fidelity = Literal["close", "partial", "loose"]
ExperienceLevel = Literal["beginner", "intermediate", "advanced"]
EvidenceGrade = Annotated[str, Field(pattern=r"^[ABC](/[ABC])?$")]

Cursor = Annotated[str | None, Field(description="Opaque cursor from a previous page")]
Limit = Annotated[int, Field(ge=1, le=100)]


class LabelledValue(ApiModel):
    """A number that says where it came from (rule 8). Estimates are never shown as measurements."""

    value: float
    unit: str
    source: Source
    formula_name: str | None = None
    formula_version: str | None = None
    caveat: str | None = None


class Timestamps(ApiModel):
    created_at: datetime
    updated_at: datetime


class LocalDay(ApiModel):
    local_date: date
    timezone: str = Field(description="IANA timezone, e.g. Asia/Kolkata")


class Accepted(ApiModel):
    job_id: UUID
    status: Literal["queued", "running", "done", "failed"]


class RailNotice(ApiModel):
    """Tells the user a safety rail changed their request (science spec §2)."""

    rail: str
    requested: float
    applied: float
    message: str


class SafetyNotice(ApiModel):
    """Tells the user a safety rule is shaping what they see (science spec §2)."""

    code: str
    message: str
