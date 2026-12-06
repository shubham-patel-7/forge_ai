"""Nutrition tables. M1 creates `weight_logs` only; the rest arrive in M6 and M7."""

from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, Numeric, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OwnedMixin, TimestampMixin, in_set


class WeightLog(Base, IdMixin, TimestampMixin, OwnedMixin):
    """One weigh-in per local day. The only place body weight is stored (docs/erd.md §6)."""

    __tablename__ = "weight_logs"

    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    # Filled by the trend engine in M6. Null means "no trend yet", never a copy of the raw value.
    trend_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    trend_formula_version: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default="user_entered")
    day_flag: Mapped[str] = mapped_column(Text, nullable=False, server_default="none")

    __table_args__ = (
        UniqueConstraint("user_id", "local_date"),
        CheckConstraint("weight_kg > 25 AND weight_kg < 400", name="weight_range"),
        CheckConstraint(in_set("source", ("measured", "user_entered")), name="source"),
        CheckConstraint(in_set("day_flag", ("none", "travel", "illness")), name="day_flag"),
    )
