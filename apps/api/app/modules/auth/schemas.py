from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.common.schemas import Accepted, ApiModel

ConsentPurpose = Literal["terms", "health_data", "ai_coach", "analytics", "marketing"]


class ConsentInput(ApiModel):
    purpose: ConsentPurpose
    document_version: str
    granted: bool


class Consent(ConsentInput):
    recorded_at: datetime


class RegisterRequest(ApiModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=10, max_length=128)
    date_of_birth: date = Field(description="Must be 18 or older (science spec §2.1)")
    timezone: str
    consents: list[ConsentInput] = Field(description="`terms` and `health_data` are required")


class LoginRequest(ApiModel):
    email: str
    password: str
    device_label: str | None = None


class RefreshRequest(ApiModel):
    refresh_token: str


class TokenPair(ApiModel):
    access_token: str
    refresh_token: str = Field(description="Single use. Reuse revokes the whole token family.")
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Access token lifetime in seconds")


class User(ApiModel):
    id: UUID
    email: str
    email_verified: bool
    status: Literal["active", "locked", "pending_deletion"]
    created_at: datetime


class UserUpdate(ApiModel):
    email: str | None = None
    current_password: str | None = None
    new_password: str | None = Field(default=None, min_length=10, max_length=128)


class Preferences(ApiModel):
    unit_system: Literal["metric", "imperial"] = "metric"
    bmi_cutoff_set: Literal["who", "asian", "india"] = "who"
    bmr_equation: Literal["mifflin_st_jeor", "katch_mcardle"] = Field(
        default="mifflin_st_jeor",
        description=(
            "Katch-McArdle is used only when a measured or user-entered body-fat value "
            "exists; otherwise Mifflin-St Jeor is used and the result says so."
        ),
    )
    day_type_targets_enabled: bool = False
    maintenance_auto_adjust: bool = False
    exercise_calories_added: Literal[False] = Field(
        default=False, description="Fixed by policy: logged workouts never add calories (ADR 0005)"
    )
    cycle_aware_mode: bool = False


class ExportJob(Accepted):
    download_url: str | None = Field(default=None, description="Short-lived signed URL when done")
