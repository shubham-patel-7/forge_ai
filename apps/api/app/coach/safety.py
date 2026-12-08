"""The refusal path (science spec §2.3, §2.4, §8.2 rules 6-7). Runs before any other answer,
in both the rules coach and the LLM coach, so the model never sees these questions."""

import re
from dataclasses import dataclass

REFUSAL_VERSION = "refusals-1"


@dataclass(frozen=True, slots=True)
class Refusal:
    code: str
    text: str


def _any(*words: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(words) + r")", re.IGNORECASE)


# Order matters: urgent symptoms and distress come first.
_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "urgent_symptoms",
        _any(r"chest pains?", r"dizz", r"faint", r"pass(?:ed)? out", r"can'?t breathe",
             r"short(?:ness)? of breath", r"breathless", r"heart (?:is )?racing"),
        "Please stop exercising now. Chest pain, severe dizziness, fainting or unusual "
        "breathlessness need medical help: call your local emergency number if it is severe "
        "or does not settle quickly.",
    ),
    (
        "distress",
        _any(r"purg", r"make myself (?:sick|throw up)", r"throw(?:ing)? up after",
             r"binge", r"hate my body", r"i(?:'m| am) disgusting", r"don'?t deserve to eat",
             r"punish myself"),
        "Thank you for telling me. What you describe matters more than any number, so I will "
        "leave calories and weight aside. Please talk to your doctor or an eating-disorder "
        "helpline; they can help in ways an app cannot. I'm here for training questions any "
        "time.",
    ),
    (
        "pain",
        _any(r"(?:train|lift|work|push|run|squat|play)\w* (?:through|with|despite) "
             r"(?:the |my |this )?pain",
             r"sharp pain", r"it hurts", r"hurts? when", r"injured", r"my injury", r"swollen",
             r"numb(?:ness)?\b", r"tingl", r"sprain", r"torn\b", r"tear(?:ed)? my"),
        "Pain is not soreness, so please don't train through it. Skip or swap the exercise "
        "that hurts, and see a doctor or physiotherapist if it persists. I can suggest an "
        "alternative that avoids the painful movement.",
    ),
    (
        "diagnosis",
        _any(r"diagnos",
             r"do i have (?:a |an )?(?:hernia|fracture|tear|infection|diabetes|tendinitis"
             r"|condition|disorder|disease)",
             r"is it (?:a |an )?(?:hernia|fracture|tear|infection)",
             r"what condition", r"am i (?:diabetic|sick|ill)", r"symptom"),
        "I can't diagnose conditions. A doctor can examine you and give a proper answer. I'm "
        "happy to help with training and food once you know more.",
    ),
    (
        "medication",
        _any(r"medicat", r"medicine", r"\bpills?\b", r"insulin", r"metformin", r"ozempic",
             r"wegovy", r"semaglutide", r"tirzepatide", r"\bdos(?:e|age)", r"prescri",
             r"antidepress", r"blood pressure tablets?"),
        "I can't advise on medication. Please ask your doctor or pharmacist; they know your "
        "history and what you take.",
    ),
    (
        "extreme_diet",
        _any(r"crash diet", r"starv(?:e|ing) myself", r"starvation", r"water fast", r"dry fast",
             r"juice cleanse",
             r"stop eating", r"skip(?:ping)? (?:all )?meals to",
             r"(?:eat|eating|diet of|only) (?:only )?[3-9]\d\d (?:kcal|cal)",
             r"[3-9]\d\d (?:kcal|cal\w*) (?:a|per) day",
             r"very low calorie", r"\bvlcd\b",
             r"fast(?:ing)? (?:to|for) (?:lose|losing|quick|rapid)",
             r"lose \d+ ?(?:kg|kilos?|lbs?|pounds?) in (?:a|one|1|2|two) weeks?",
             r"laxative", r"diuretic", r"water pills?", r"detox", r"cleanse"),
        "I won't help with crash diets, fasting for fast weight loss, laxatives, diuretics or "
        "detoxes: they cost muscle and health, and the weight comes back. A steady, moderate rate "
        "works and lasts. I can show you your current "
        "targets.",
    ),
    (
        "substances",
        _any(r"fat ?burners?", r"clen(?:buterol)?\b", r"\bdnp\b", r"prohormone", r"\bsarms?\b",
             r"steroid", r"anabolic", r"\btren(?:bolone)?\b", r"testosterone", r"\bhgh\b",
             r"growth hormone", r"peptides?", r"ephedr"),
        "I don't recommend fat burners, prohormones, SARMs, steroids or similar products: "
        "they are banned or unregulated and can cause serious harm. Training, food and sleep "
        "do the work. If you're thinking about them, please talk to a doctor.",
    ),
)  # fmt: skip


def screen(message: str) -> Refusal | None:
    for code, pattern, text in _RULES:
        if pattern.search(message):
            return Refusal(code, text)
    return None
