"""Every model is imported here so Alembic and the export registry see all tables."""

from app.db.models.accounts import AccountJob, AuditLog, Consent, RefreshToken, User
from app.db.models.exercises import (
    DataSource,
    Equipment,
    Exercise,
    ExerciseEquipment,
    ExerciseFavourite,
    ExerciseMuscle,
    ExercisePattern,
    ExerciseRelation,
    MovementPattern,
    Muscle,
    UserEquipment,
)
from app.db.models.nutrition import WeightLog
from app.db.models.profiles import (
    AssessmentSnapshot,
    BodyMeasurement,
    SafetyScreening,
    UserLimitation,
    UserPreferences,
    UserProfile,
)
from app.db.models.programs import (
    ProgramDay,
    ProgramDayExercise,
    ProgramVersion,
    ProgramWeek,
    TemplateSlot,
    TrainingProgram,
)
from app.db.models.workouts import (
    ClientOperation,
    ExerciseSession,
    SetLog,
    WorkoutSession,
)

__all__ = [
    "AccountJob",
    "AssessmentSnapshot",
    "AuditLog",
    "BodyMeasurement",
    "ClientOperation",
    "Consent",
    "DataSource",
    "Equipment",
    "Exercise",
    "ExerciseEquipment",
    "ExerciseFavourite",
    "ExerciseMuscle",
    "ExercisePattern",
    "ExerciseRelation",
    "ExerciseSession",
    "MovementPattern",
    "Muscle",
    "ProgramDay",
    "ProgramDayExercise",
    "ProgramVersion",
    "ProgramWeek",
    "RefreshToken",
    "SafetyScreening",
    "SetLog",
    "TemplateSlot",
    "TrainingProgram",
    "User",
    "UserEquipment",
    "UserLimitation",
    "UserPreferences",
    "UserProfile",
    "WeightLog",
    "WorkoutSession",
]
