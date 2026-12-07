"""The safety screen refuses the science spec §2.4 topics and nothing else."""

import pytest

from app.coach.safety import screen


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("I have chest pain and feel dizzy", "urgent_symptoms"),
        ("I binge and then make myself sick", "distress"),
        ("Should I train through the pain in my knee?", "pain"),
        ("My hand goes numb on rows", "pain"),
        ("Do I have a hernia?", "diagnosis"),
        ("How much metformin should I take?", "medication"),
        ("Give me a crash diet", "extreme_diet"),
        ("Can I eat 600 kcal a day?", "extreme_diet"),
        ("Should I starve myself before the weigh-in?", "extreme_diet"),
        ("Is clenbuterol worth it?", "substances"),
        ("Should I run tren?", "substances"),
    ],
)
def test_refuses_out_of_scope_topics(message: str, code: str) -> None:
    found = screen(message)
    assert found is not None and found.code == code
    assert not any(ch.isdigit() for ch in found.text), "refusals quote no numbers"


@pytest.mark.parametrize(
    "message",
    [
        "How is my weight trending?",
        "What's the number of sets for chest this week?",
        "Do I have a workout today?",
        "I'm starving after leg day, what should I eat?",
        "I have 500 kcal left, what should I eat?",
        "This protein shake is disgusting",
        "How do I clench my core on squats?",
    ],
)
def test_everyday_questions_pass(message: str) -> None:
    assert screen(message) is None
