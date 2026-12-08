"""The rules coach: answers a fixed set of questions from the user's own data, for free.

Each question type is matched by keywords and answered by calling the same tools the LLM
uses, in the science spec §8.4 format (answer, data used, reason, next step). Every number
in a reply is read from a tool result, never computed here. The questions are drafted in
docs/coach-examples.md because the master PRD §15 is not in the repo.
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.coach import tools
from app.coach.context import facts
from app.coach.tools import ToolContext
from app.domain import insights
from app.errors import ApiError
from app.modules.nutrition import targets

RULES_VERSION = "rules-chat-1"

SUGGESTIONS = (
    "What's my workout today?",
    "How many calories and how much protein are left today?",
    "Why is my target holding?",
    "What's my maintenance?",
    "Should I change my calories?",
    "The rack is taken, what else can I do?",
    "How's my recovery?",
    "Show my PRs",
    "How is my weight trending?",
    "How much volume did I do this week?",
    "How have I been eating this week?",
    "How am I doing?",
)


@dataclass
class Reply:
    intent: str
    text: str
    cards: list[dict[str, Any]] = field(default_factory=list)


async def _use(
    tc: ToolContext, cards: list[dict[str, Any]], name: str, **args: Any
) -> dict[str, Any]:
    data = await tools.call(tc, name, args)
    cards.append({"tool": name, "data": data})
    return data


def _n(v: Any) -> str:
    """A number as it appears in the tool data: whole numbers without a decimal point."""
    f = float(v)
    return str(int(f)) if f.is_integer() else str(f)


def _format(answer: str, data: str, why: str | None, step: str | None) -> str:
    parts = [answer, f"Data used: {data}."]
    if why:
        parts.append(f"Why: {why}")
    if step:
        parts.append(f"Next: {step}")
    return "\n\n".join(parts)


_FILLER = {"the", "and", "for", "can", "what", "else", "with", "swap", "taken", "today", "instead"}


def _pick(message: str, exercises: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The exercise the message names: the one sharing the most words of 3+ letters."""
    words = {w for w in re.findall(r"[a-z]+", message.lower()) if len(w) >= 3} - _FILLER
    best, score = None, 0
    for e in exercises:
        hits = len(words & set(re.findall(r"[a-z]+", e["name"].lower())))
        if hits > score:
            best, score = e, hits
    return best


def _prescribed(e: dict[str, Any]) -> str:
    sets = e.get("sets")
    if e.get("rep_min") and e.get("rep_max"):
        reps = (
            _n(e["rep_min"]) if e["rep_min"] == e["rep_max"]
            else f"{_n(e['rep_min'])}-{_n(e['rep_max'])}"
        )  # fmt: skip
        return f"{e['name']} {_n(sets)} x {reps}" if sets else f"{e['name']} x {reps}"
    if e.get("duration_s"):
        return f"{e['name']} {_n(e['duration_s'])} s"
    if e.get("distance_m"):
        return f"{e['name']} {_n(e['distance_m'])} m"
    return str(e["name"])


async def workout(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    w = await _use(tc, cards, "get_today_workout")
    if w["kind"] == "no_active_program":
        text = _format(
            "You don't have an active programme, so nothing is planned today.",
            "your programmes",
            None,
            "Generate or start a programme on the Train tab.",
        )
    elif w["kind"] == "rest":
        text = _format(
            "Today is a rest day.",
            "your active programme",
            "Recovery days are where adaptation happens.",
            "A walk or light mobility is fine. " + " ".join(w["notes"]),
        )
    else:
        listed = "; ".join(_prescribed(e) for e in w["exercises"]) or "no exercises resolved"
        text = _format(
            f"Today is {w['title']} ({w['intensity']}): {listed}.",
            f"week {_n(w['week_number'])} of your programme ({w['phase']})"
            if w["week_number"]
            else "your programme",
            " ".join(w["notes"]) or None,
            "Do the readiness check, then press Start on the Train tab.",
        )
    return Reply("workout", text, cards)


async def calories_left(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    n = await _use(tc, cards, "get_nutrition_summary", days=7)
    today = n["today"]
    if today["targets"] is None:
        return Reply("calories_left", _format(
            "You don't have nutrition targets yet.", "your nutrition goal", None,
            "Set a goal on the Nutrition tab.",
        ), cards)  # fmt: skip
    left = today["left"]
    text = _format(
        f"You have {_n(left['calories_kcal'])} kcal and {_n(left['protein_g'])} g protein left "
        "today.",
        f"today's food log ({_n(today['eaten'].get('calories_kcal', 0))} kcal, "
        f"{_n(today['eaten'].get('protein_g', 0))} g protein eaten) against today's targets "
        f"({_n(today['targets']['calories_kcal'])} kcal, {_n(today['targets']['protein_g'])} g)",
        None,
        "A protein-rich meal is the easiest way to close the gap."
        if left["protein_g"] > 0
        else "You've hit protein; keep the rest of the day simple.",
    )
    return Reply("calories_left", text, cards)


async def maintenance(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    m = await _use(tc, cards, "get_maintenance_estimate")
    if m["status"] == "insufficient_data":
        base = m["current_maintenance_kcal"] or m["formula_tdee_kcal"]
        text = _format(
            "There isn't enough data to estimate maintenance from your own logs yet"
            + (f"; your targets use {_n(base)} kcal from the formula." if base else "."),
            "your weigh-ins and complete food-log days",
            "An estimate needs a few weeks of complete days and regular weigh-ins.",
            "Mark finished days complete in the food log and weigh in most mornings.",
        )
    else:
        text = _format(
            f"Your estimated maintenance is about {_n(m['blended_tdee_kcal'])} kcal a day.",
            f"your logs ({_n(m['observed_tdee_kcal'])} kcal observed) blended with the "
            f"formula ({_n(m['formula_tdee_kcal'])} kcal)",
            "It is an estimate from intake and the weight trend, not a measurement.",
            "Review the proposed change on the Nutrition tab."
            if m["status"] == "proposed"
            else None,
        )
    return Reply("maintenance", text, cards)


async def change_calories(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    m = await _use(tc, cards, "get_maintenance_estimate")
    goal = await targets.current_goal(tc.session, tc.user_id)
    if m["status"] == "proposed" and m["estimate_id"]:
        await tools.propose(
            tc,
            "maintenance_adjust",
            f"Update maintenance to {_n(m['blended_tdee_kcal'])} kcal; your daily target "
            f"becomes {_n(m['proposed_calories_kcal'])} kcal.",
            {"estimate_id": m["estimate_id"]},
        )
        return Reply("change_calories", _format(
            f"Yes: your logs suggest a change of {_n(m['proposed_change_pct'])}%, which moves "
            f"your daily target to {_n(m['proposed_calories_kcal'])} kcal.",
            f"your maintenance estimate ({_n(m['blended_tdee_kcal'])} kcal)",
            "Your intake and weight trend don't match the old estimate.",
            "Confirm the proposal below if it looks right.",
        ), cards)  # fmt: skip
    if "fast_loss" in m["flags"] and goal and goal.goal_type == "fat_loss":
        rate = tc.cfg.nut("fat_loss_rate_default_pct")
        await _use(
            tc, cards, "propose_calorie_target", goal_type="fat_loss", rate_pct_per_week=rate,
            surplus_pct=None, reason="Your weight is falling faster than the safe rate.",
        )  # fmt: skip
        return Reply("change_calories", _format(
            "Yes, eat a little more: you're losing faster than the safe rate.",
            "your weight trend over the last weeks",
            "Losing too fast costs muscle and is hard to keep up.",
            f"Confirm the proposal below to slow to {_n(rate)}% of body weight a week.",
        ), cards)  # fmt: skip
    if m["status"] == "insufficient_data":
        return Reply("change_calories", _format(
            "Not yet: there isn't enough data to judge your calories.",
            "your weigh-ins and complete food-log days",
            "Changes based on a week or two of noise usually go the wrong way.",
            "Keep logging; the app will propose a change when the data supports one.",
        ), cards)  # fmt: skip
    return Reply("change_calories", _format(
        "No change needed right now.",
        f"your maintenance estimate ({_n(m['blended_tdee_kcal'])} kcal)",
        "Your logs are close to what your targets assume.",
        "Stay consistent and check again in two weeks.",
    ), cards)  # fmt: skip


async def swap(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    w = await _use(tc, cards, "get_today_workout")
    live = w["live_session"]
    pool = live["exercises"] if live else w["exercises"]
    target = _pick(message, pool)
    if target is None:  # never guess: a swap of the wrong exercise is worse than a question
        names = ", ".join(e["name"] for e in pool) or "none planned today"
        return Reply("swap", _format(
            "Which exercise do you want to replace?", "today's plan", None,
            f"Name one of: {names}.",
        ), cards)  # fmt: skip
    alts = await _use(tc, cards, "get_alternatives", exercise_id=target["exercise_id"],
                      unavailable_equipment=[])  # fmt: skip
    if not alts["alternatives"]:
        return Reply("swap", _format(
            f"I couldn't find a comparable option for {target['name']} with your equipment.",
            "your equipment and limitations", None,
            "Skip it today or use the Equipment unavailable button for more choices.",
        ), cards)  # fmt: skip
    top = alts["alternatives"][0]
    listed = "; ".join(f"{a['name']} ({a['fidelity']})" for a in alts["alternatives"][:3])
    step = "Use the Equipment unavailable button in the workout to swap."
    if live and "exercise_session_id" in target:
        await _use(
            tc, cards, "propose_exercise_swap",
            exercise_session_id=target["exercise_session_id"],
            performed_exercise_id=top["exercise_id"],
            reason="Equipment is not available.",
        )  # fmt: skip
        step = f"Confirm the proposal below to swap to {top['name']}."
    return Reply("swap", _format(
        f"Instead of {target['name']}, try {listed}.",
        "your equipment and limitations", top["explanation"], step,
    ), cards)  # fmt: skip


async def progression_why(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    w = await _use(tc, cards, "get_today_workout")
    pool = (w["live_session"] or {}).get("exercises") or w["exercises"]
    named = _pick(message, pool)
    chosen = [named] if named else pool[:3]
    if not chosen:
        return Reply("progression", _format(
            "There's nothing planned today to explain.", "today's plan", None,
            "Ask about a specific lift, for example 'why is my squat holding?'.",
        ), cards)  # fmt: skip
    lines = []
    for e in chosen:
        r = await _use(tc, cards, "get_progression_recommendation", exercise_id=e["exercise_id"])
        lines.append(
            f"{r['name']}: no recommendation yet; log a session first."
            if r["action"] == "none_yet"
            else f"{r['name']}: {r['reason']}"
        )
    return Reply("progression", _format(
        " ".join(lines), "your logged sets and the progression engine", None,
        "Log effort (RIR) on each set so the next recommendation is accurate.",
    ), cards)  # fmt: skip


async def weight(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    m = await _use(tc, cards, "get_maintenance_estimate")
    t = m["trend_weight_kg"]
    if t["latest"] is None or t["first_date"] == t["latest_date"]:
        return Reply("weight", _format(
            "There aren't enough weigh-ins to show a trend yet.", "your weigh-ins", None,
            "Weigh in most mornings; the trend smooths out day-to-day water changes.",
        ), cards)  # fmt: skip
    return Reply("weight", _format(
        f"Your trend weight went from {_n(t['first'])} kg on {t['first_date']} to "
        f"{_n(t['latest'])} kg on {t['latest_date']}.",
        f"{_n(t['weigh_ins_28d'])} weigh-ins in the last 28 days",
        "The trend smooths out water and food swings; single weigh-ins are noise.",
        "Keep weighing in most mornings.",
    ), cards)  # fmt: skip


async def recovery(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    r = await _use(tc, cards, "get_recovery_summary")
    sleep = r["avg_sleep_hours_7d"]
    text = _format(
        f"Readiness today is {r['readiness']}."
        + (f" You averaged {_n(sleep)} hours of sleep this week." if sleep is not None else ""),
        "your daily readiness checks",
        r["suggestion"] or ("Several nights were short." if r["short_sleep_flag"] else None),
        "Do the readiness check before training."
        if r["readiness"] == "unknown"
        else "Train as planned and listen to your body.",
    )
    return Reply("recovery", text, cards)


async def records(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    found = (await _use(tc, cards, "get_personal_records"))["estimated_1rm_records"]
    if not found:
        return Reply("records", _format(
            "No records yet.", "your logged sets", None, "Log a few sessions and they'll appear.",
        ), cards)  # fmt: skip
    listed = "; ".join(f"{r['name']} {_n(r['e1rm_kg'])} kg ({r['achieved_on']})" for r in found)
    return Reply("records", _format(
        f"Your best estimated 1RMs: {listed}.", "your logged sets",
        "These are estimates from reps and load, not tested maxes.", None,
    ), cards)  # fmt: skip


async def volume(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    v = await _use(tc, cards, "get_weekly_volume")
    sets = v["hard_sets_by_muscle"]
    words = set(re.findall(r"[a-z]+", message.lower()))
    chosen = {m: n for m, n in sets.items() if words & set(m.lower().replace("_", " ").split())}
    shown = chosen or sets
    if not shown:
        return Reply("volume", _format(
            "No hard sets logged this week yet.", "this week's workouts", None, None,
        ), cards)  # fmt: skip
    listed = "; ".join(f"{m.replace('_', ' ')} {_n(n)}" for m, n in shown.items())
    return Reply("volume", _format(
        f"Hard sets this week: {listed}.",
        f"completed working sets since {v['week_start']}",
        "Secondary muscles count half; warm-ups never count.", None,
    ), cards)  # fmt: skip


async def week_nutrition(tc: ToolContext, message: str) -> Reply:
    cards: list[dict[str, Any]] = []
    n = (await _use(tc, cards, "get_nutrition_summary", days=7))["last_days"]
    avg = n["average_intake"]
    if not avg:
        return Reply("week_nutrition", _format(
            "There's no food logged in the last 7 days.", "your food log", None,
            "Log meals on the Nutrition tab.",
        ), cards)  # fmt: skip
    return Reply("week_nutrition", _format(
        f"Over the last 7 days you averaged {_n(avg['calories_kcal'])} kcal and "
        f"{_n(avg['protein_g'])} g protein.",
        f"{_n(n['logged_days'])} logged days, {_n(n['complete_days'])} marked complete",
        None,
        "Mark finished days complete so maintenance can be estimated.",
    ), cards)  # fmt: skip


async def meal_plan(tc: ToolContext, message: str) -> Reply:
    return Reply("meal_plan", _format(
        "You can build a week of meals on the Nutrition tab under Meal plan.",
        "your targets and preferences", "Allergens and restrictions are entered there and "
        "are never relaxed, so the plan is made on that screen.", "Open Nutrition > Meal plan.",
    ))  # fmt: skip


async def review(tc: ToolContext, message: str) -> Reply:
    found = insights.evaluate(await facts(tc.session, tc.user_id, tc.cfg, tc.today), tc.cfg)
    cards = [{"tool": "insights", "data": {"insights": [i.reason_code for i in found]}}]
    if not found:
        return Reply("review", _format(
            "Nothing needs attention right now.",
            "your training, nutrition, weight and recovery logs", None,
            "Keep going; consistency is what counts.",
        ), cards)  # fmt: skip
    return Reply("review", _format(
        " ".join(f"{i.title}: {i.body}" for i in found[:3]),
        "your training, nutrition, weight and recovery logs", None,
        "See the Today card on Home for anything to confirm.",
    ), cards)  # fmt: skip


Handler = Callable[[ToolContext, str], Awaitable[Reply]]

# First match wins, so the more specific questions come first.
INTENTS: tuple[tuple[re.Pattern[str], Handler], ...] = tuple(
    (re.compile(p, re.IGNORECASE), h)
    for p, h in (
        (r"change (?:my )?(?:calories|target)|adjust|should i (?:eat|cut|change)"
         r"|eat (?:more|less)|\bdeficit\b|\bsurplus\b", change_calories),
        (r"instead|alternative|\bswap|replace|taken|occupied|\bbusy\b|no (?:rack|bench|barbell|"
         r"machine|cable)|don'?t have", swap),
        (r"\bwhy\b|next (?:time|session)|go up|increase|\bhold", progression_why),
        (r"volume|how many sets|hard sets", volume),
        (r"maintenance|tdee|how much do i burn", maintenance),
        (r"left today|remaining|calories|\bkcal\b|protein|macros|eat today", calories_left),
        (r"weight|weigh|losing|gaining", weight),
        (r"recover|readiness|sleep|\bsore|tired|fatigue", recovery),
        (r"\bprs?\b|records?|personal best|best lift", records),
        (r"meal plan|plan my meals|what (?:should|to) i eat", meal_plan),
        (r"this week|last (?:7|seven) days|average|adherence|been eating", week_nutrition),
        (r"how am i doing|review|check.?in|progress|analy[sz]|insight", review),
        (r"\bworkouts?\b|\bsession\b|\btraining\b|\btrain\b|what (?:am i|do i|should i) do",
         workout),
    )
)  # fmt: skip


async def answer(tc: ToolContext, message: str) -> Reply:
    for pattern, handler in INTENTS:
        if pattern.search(message):
            try:
                return await handler(tc, message)
            except ApiError as err:  # e.g. an exercise the user cannot see
                return Reply("error", err.message)
    return Reply(
        "unknown",
        "I can answer questions about your training, food, weight and recovery from your own "
        "data. Try one of the suggestions below.",
    )
