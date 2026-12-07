"""The rules coach finds the exercise a message names, and never guesses one."""

from app.coach.rules_chat import _pick

TODAY = [
    {"name": n} for n in ("Seated arm-drive intervals", "Barbell back squat", "Sit-up", "Dead bug")
]


def test_picks_the_named_exercise() -> None:
    assert _pick("Sit-up is taken, swap it", TODAY) == {"name": "Sit-up"}
    assert _pick("no dead bug today", TODAY) == {"name": "Dead bug"}
    assert _pick("The squat rack is busy", TODAY) == {"name": "Barbell back squat"}


def test_names_nothing_gives_nothing() -> None:
    assert _pick("The rack is taken, what else can I do?", TODAY) is None
