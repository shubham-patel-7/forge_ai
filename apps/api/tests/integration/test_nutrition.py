"""M6 + M7 through the API: goals and rails, maintenance proposals, food logging, barcodes,
recipes and diet plans. Every resource also gets a cross-user check (rule 4)."""

import asyncio
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.foods import off
from app.workers.tasks import _maintenance_for_all
from tests.integration.conftest import Account, onboard

V1 = "/api/v1"
TODAY = date.today()
TZ = "Asia/Kolkata"


def _goal(client: TestClient, account: Account, **over: Any) -> Any:
    body = {"goal_type": "maintenance", "starts_on": TODAY.isoformat()} | over
    return client.post(f"{V1}/nutrition/goals", headers=account.headers, json=body)


def _food(client: TestClient, account: Account, name: str) -> dict[str, Any]:
    items = client.get(
        f"{V1}/foods/search", headers=account.headers, params={"q": name.split(",")[0]}
    ).json()["items"]
    return next(f for f in items if f["name"] == name)


def _log(
    client: TestClient,
    account: Account,
    food_id: str | None,
    grams: float,
    on: date = TODAY,
    **over: Any,
) -> Any:
    body = {
        "id": str(uuid4()), "client_op_id": str(uuid4()), "local_date": on.isoformat(),
        "timezone": TZ, "meal_slot": "lunch", "food_item_id": food_id, "quantity_g": grams,
    } | over  # fmt: skip
    return client.post(f"{V1}/nutrition/food-log", headers=account.headers, json=body)


# --- goals, rails, screening ----------------------------------------------------------------


def test_goal_sets_reconciled_targets_and_day_types(client: TestClient, account: Account) -> None:
    onboard(client, account)
    response = _goal(client, account, day_type_targets=True)
    assert response.status_code == 201, response.text
    goal = response.json()
    t = goal["targets"]
    kcal = 4 * t["protein_g"] + 4 * t["carbs_g"] + 9 * t["fat_g"]
    assert abs(kcal - t["calories_kcal"]) <= max(5, 0.02 * t["calories_kcal"])
    assert goal["maintenance_kcal"]["source"] == "estimated"
    assert {h["habit"] for h in goal["habit_targets"]} == {"steps", "sleep_hours"}

    today = client.get(
        f"{V1}/nutrition/macros", headers=account.headers, params={"local_date": TODAY.isoformat()}
    ).json()
    assert today["source"] == "calculated" and today["formula_name"]
    assert (
        client.get(f"{V1}/nutrition/goals/current", headers=account.headers).json()["id"]
        == (goal["id"])
    )


def test_an_aggressive_deficit_is_clamped_and_said_so(client: TestClient, account: Account) -> None:
    onboard(client, account, primary_goal="fat_loss")
    response = _goal(
        client, account, goal_type="fat_loss", deficit_input_kind="kcal_per_day",
        deficit_input_value=2000,
    )  # fmt: skip
    assert response.status_code == 201, response.text
    goal = response.json()
    assert goal["clamped_by_rail"] is True
    assert goal["rail_notices"], "a clamp is always explained"
    assert goal["targets"]["calories_kcal"] >= 1500, "the male calorie floor"
    assert goal["effective_rate_pct_per_week"] <= 1.0, "the weekly-loss cap"


def test_a_positive_eating_screen_blocks_a_deficit(client: TestClient, account: Account) -> None:
    onboard(client, account, primary_goal="fat_loss")
    client.post(
        f"{V1}/profile/screening",
        headers=account.headers,
        json={"kind": "scoff", "questionnaire_version": "scoff-style-1",
              "answers": [True, False, True, False, False]},
    )  # fmt: skip
    response = _goal(client, account, goal_type="fat_loss", deficit_input_kind="rate_pct",
                     deficit_input_value=0.5)  # fmt: skip
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "goal_blocked"


def test_underweight_cannot_set_fat_loss(client: TestClient, account: Account) -> None:
    onboard(client, account, weight_kg=50, primary_goal="maintenance")  # BMI 16.3
    response = _goal(client, account, goal_type="fat_loss", deficit_input_kind="rate_pct",
                     deficit_input_value=0.5)  # fmt: skip
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "goal_blocked"


def test_special_situations_withhold_automatic_targets(
    client: TestClient, account: Account
) -> None:
    onboard(client, account)
    client.post(
        f"{V1}/profile/screening",
        headers=account.headers,
        json={"kind": "special_situation", "questionnaire_version": "special-situations-1",
              "answers": [False, False, True, False, False]},
    )  # fmt: skip
    calc = client.post(
        f"{V1}/nutrition/calculate", headers=account.headers, json={"goal_type": "maintenance"}
    ).json()
    assert calc["status"] == "withheld" and calc["targets"] is None
    assert "2 g per kg" in calc["withheld_reason"]
    assert _goal(client, account).status_code == 422


# --- weight trend and maintenance -----------------------------------------------------------


def test_trend_needs_two_weigh_ins(client: TestClient, account: Account) -> None:
    onboard(client, account, weight_kg=80)
    h = account.headers
    client.post(f"{V1}/nutrition/weight-log", headers=h,
                json={"local_date": (TODAY - timedelta(days=3)).isoformat(), "timezone": TZ,
                      "weight_kg": 82})  # fmt: skip
    rows = client.get(f"{V1}/nutrition/weight-log", headers=h).json()["items"]
    by_day = {r["local_date"]: r["trend_weight_kg"] for r in rows}
    assert by_day[(TODAY - timedelta(days=3)).isoformat()] is None, "one reading is not a trend"
    assert 80 < by_day[TODAY.isoformat()] < 82, "smoothed, never the raw reading"

    client.delete(f"{V1}/nutrition/weight-log/{(TODAY - timedelta(days=3)).isoformat()}", headers=h)
    (only,) = client.get(f"{V1}/nutrition/weight-log", headers=h).json()["items"]
    assert only["trend_weight_kg"] is None


def test_maintenance_waits_for_data_then_proposes_and_applies_only_on_approval(
    client: TestClient, account: Account, other: Account, db: Session
) -> None:
    onboard(client, account, weight_kg=82)
    goal = _goal(client, account).json()
    h = account.headers

    first = client.get(f"{V1}/nutrition/maintenance", headers=h).json()
    assert first["status"] == "insufficient_data"
    assert "based on what you logged" in first["wording"].lower()

    # The goal started long ago, so a full window counts.
    db.execute(
        text("UPDATE calorie_target_history SET effective_from = :d WHERE nutrition_goal_id = :g"),
        {"d": TODAY - timedelta(days=60), "g": goal["id"]},
    )
    db.execute(text("DELETE FROM maintenance_estimates"))
    db.commit()

    # 28 days at 2100 kcal while losing 0.5 kg a week: true maintenance is about 2650 kcal.
    rice = _food(client, account, "Rice, white, cooked")
    grams = 2100 / rice["energy_kcal_100g"] * 100
    for back in range(27, -1, -1):
        day = TODAY - timedelta(days=back)
        assert _log(client, account, rice["id"], grams, on=day).status_code == 201
        client.put(f"{V1}/nutrition/days/{day.isoformat()}", headers=h,
                   json={"timezone": TZ, "complete_logged_day": True})  # fmt: skip
        client.post(f"{V1}/nutrition/weight-log", headers=h,
                    json={"local_date": day.isoformat(), "timezone": TZ,
                          "weight_kg": round(82 - 0.5 / 7 * (27 - back), 2)})  # fmt: skip

    proposal = client.get(f"{V1}/nutrition/maintenance", headers=h).json()
    assert proposal["status"] == "proposed", proposal
    assert 2450 <= proposal["observed_tdee_kcal"]["value"] <= 2850
    assert proposal["proposed_calories_kcal"] is not None
    before = client.get(f"{V1}/nutrition/goals/current", headers=h).json()["targets"]
    assert before == goal["targets"], "a proposal never changes targets by itself"

    url = f"{V1}/nutrition/maintenance/{proposal['id']}/decision"
    assert client.post(url, headers=other.headers, json={"decision": "approve"}).status_code == 404

    approved = client.post(url, headers=h, json={"decision": "approve"})
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    after = client.get(f"{V1}/nutrition/goals/current", headers=h).json()
    assert after["targets"]["calories_kcal"] == pytest.approx(
        proposal["proposed_calories_kcal"], abs=1
    )
    assert client.post(url, headers=h, json={"decision": "ignore"}).status_code == 409


def test_the_weekly_job_only_proposes(client: TestClient, account: Account, db: Session) -> None:
    onboard(client, account)
    goal = _goal(client, account).json()
    assert asyncio.run(_maintenance_for_all()) >= 1
    current = client.get(f"{V1}/nutrition/goals/current", headers=account.headers).json()
    assert current["targets"] == goal["targets"]
    statuses = db.execute(text("SELECT DISTINCT status FROM maintenance_estimates")).scalars()
    assert "auto_applied" not in set(statuses)


# --- food logging ---------------------------------------------------------------------------


def test_food_logs_are_idempotent_and_frozen(
    client: TestClient, account: Account, other: Account
) -> None:
    onboard(client, account)
    rice = _food(client, account, "Rice, white, cooked")
    first = _log(client, account, rice["id"], 150)
    assert first.status_code == 201
    body = first.request.content
    again = client.post(f"{V1}/nutrition/food-log", headers={
        **account.headers, "content-type": "application/json"}, content=body)  # fmt: skip
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]

    day = client.get(f"{V1}/nutrition/food-log", headers=account.headers,
                     params={"local_date": TODAY.isoformat()}).json()  # fmt: skip
    assert len(day["entries"]) == 1
    entry = first.json()
    assert entry["nutrients"]["calories_kcal"] == pytest.approx(
        rice["energy_kcal_100g"] * 1.5, abs=0.2
    )

    url = f"{V1}/nutrition/food-log/{entry['id']}"
    edit = {"client_op_id": str(uuid4()), "quantity_g": 300}
    assert client.patch(url, headers=other.headers, json=edit).status_code == 404
    doubled = client.patch(url, headers=account.headers, json=edit).json()
    assert doubled["nutrients"]["calories_kcal"] == pytest.approx(
        2 * entry["nutrients"]["calories_kcal"], abs=0.2
    )
    assert client.delete(url, headers=other.headers).status_code == 404
    taken = _log(client, other, rice["id"], 100, id=entry["id"])
    assert taken.status_code == 409, "another user's entry id is never reused"
    assert client.delete(url, headers=account.headers).status_code == 204
    day = client.get(f"{V1}/nutrition/food-log", headers=account.headers,
                     params={"local_date": TODAY.isoformat()}).json()  # fmt: skip
    assert day["entries"] == []


def test_raw_and_cooked_are_different_foods(client: TestClient, account: Account) -> None:
    onboard(client, account)
    raw = _food(client, account, "Rice, white, raw")
    cooked = _food(client, account, "Rice, white, cooked")
    assert raw["state"] == "raw" and cooked["state"] == "cooked"
    a = _log(client, account, raw["id"], 100).json()
    b = _log(client, account, cooked["id"], 100).json()
    assert a["nutrients"]["calories_kcal"] > 2 * b["nutrients"]["calories_kcal"]
    assert "raw" in a["name"].lower() and "cooked" in b["name"].lower()
    detail = client.get(f"{V1}/foods/{cooked['id']}", headers=account.headers).json()
    assert detail["raw_counterpart_id"] == raw["id"] and detail["yield_factor"] > 2


def test_barcode_uses_open_food_facts_once_and_caches(
    client: TestClient, account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    async def found(code: str) -> off.Product:
        calls.append(code)
        return off.Product("Masala oats", "Brand", 380, 12, 7, 64, 9, 40, ("gluten",))

    monkeypatch.setattr(off, "lookup", found)
    code = "8901234567890"
    first = client.get(f"{V1}/foods/barcode/{code}", headers=account.headers)
    assert first.status_code == 200, first.text
    food = first.json()
    assert food["kind"] == "barcode_product" and food["data_source"] == "Open Food Facts"
    assert "Open Database License" in food["attribution"]
    assert client.get(f"{V1}/foods/barcode/{code}", headers=account.headers).status_code == 200
    assert calls == [code], "the second scan is served from the cache"

    logged = _log(client, account, food["id"], 40, entry_method="barcode")
    assert logged.status_code == 201
    assert logged.json()["nutrients"]["calories_kcal"] == pytest.approx(152)


def test_barcode_not_found_and_service_down(
    client: TestClient, account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def missing(code: str) -> None:
        return None

    async def down(code: str) -> None:
        raise off.OffUnavailableError("timeout")

    monkeypatch.setattr(off, "lookup", missing)
    r = client.get(f"{V1}/foods/barcode/00000000", headers=account.headers)
    assert (r.status_code, r.json()["error"]["code"]) == (404, "barcode_not_found")
    monkeypatch.setattr(off, "lookup", down)
    r = client.get(f"{V1}/foods/barcode/00000001", headers=account.headers)
    assert (r.status_code, r.json()["error"]["code"]) == (503, "lookup_unavailable")


def test_recipe_totals_match_a_hand_calculation(
    client: TestClient, account: Account, other: Account
) -> None:
    onboard(client, account)
    rice = client.get(
        f"{V1}/foods/{_food(client, account, 'Rice, white, cooked')['id']}", headers=account.headers
    ).json()
    dal = client.get(
        f"{V1}/foods/{_food(client, account, 'Lentils (masoor dal), cooked')['id']}",
        headers=account.headers,
    ).json()
    body = {
        "name": "Dal chawal", "servings": 2, "cooked_weight_g": 500,
        "ingredients": [{"food_item_id": rice["id"], "quantity_g": 300},
                        {"food_item_id": dal["id"], "quantity_g": 200}],
    }  # fmt: skip
    recipe = client.post(f"{V1}/recipes", headers=account.headers, json=body).json()
    expected = (3 * rice["per_100g"]["protein_g"] + 2 * dal["per_100g"]["protein_g"]) / 2
    assert recipe["per_serving"]["protein_g"] == pytest.approx(expected, abs=0.1)
    kcal = (3 * rice["per_100g"]["energy_kcal"] + 2 * dal["per_100g"]["energy_kcal"]) / 5
    assert recipe["per_100g_cooked"]["calories_kcal"] == pytest.approx(kcal, abs=0.1)

    url = f"{V1}/recipes/{recipe['id']}"
    assert client.get(url, headers=other.headers).status_code == 404
    assert client.delete(url, headers=other.headers).status_code == 404
    logged = _log(client, account, None, 1, food_item_id=None, recipe_id=recipe["id"],
                  serving_count=1, entry_method="recipe")  # fmt: skip
    assert logged.status_code == 201, logged.text
    assert logged.json()["nutrients"]["protein_g"] == pytest.approx(expected, abs=0.1)
    stolen = _log(client, other, None, 1, food_item_id=None, recipe_id=recipe["id"],
                  serving_count=1)  # fmt: skip
    assert stolen.status_code == 404


def test_custom_foods_are_private(client: TestClient, account: Account, other: Account) -> None:
    body = {"name": "Grandma's laddoo", "per_100g": {"energy_kcal": 450, "protein_g": 8,
                                                     "fat_g": 22, "carbs_g": 55}}  # fmt: skip
    food = client.post(f"{V1}/foods", headers=account.headers, json=body).json()
    url = f"{V1}/foods/{food['id']}"
    assert client.get(url, headers=other.headers).status_code == 404
    assert client.patch(url, headers=other.headers, json={"name": "Mine"}).status_code == 404
    assert client.delete(url, headers=other.headers).status_code == 404
    assert _log(client, other, food["id"], 50).status_code == 404
    found = client.get(f"{V1}/foods/search", headers=other.headers, params={"q": "laddoo"}).json()
    assert all(f["id"] != food["id"] for f in found["items"])


# --- diet plans -----------------------------------------------------------------------------


def test_diet_plan_respects_hard_filters_and_hits_targets(
    client: TestClient, account: Account, other: Account
) -> None:
    onboard(client, account, diet_type="vegetarian")
    _goal(client, account)
    body = {"week_start": TODAY.isoformat(), "meals_per_day": 4, "allergens": ["nuts"]}
    response = client.post(f"{V1}/nutrition/diet-plans/generate", headers=account.headers,
                           json=body)  # fmt: skip
    assert response.status_code == 201, response.text
    plan = response.json()
    assert plan["status"] == "proposed" and len(plan["days"]) == 7
    assert all(d["within_tolerance"] for d in plan["days"]), plan["notes"]

    items = [i for m in plan["meals"] for i in m["items"]]
    for item in {i["food_item_id"] for i in items}:
        food = client.get(f"{V1}/foods/{item}", headers=account.headers).json()
        assert "nuts" not in food["allergen_tags"], food["name"]
        assert set(food["diet_tags"]) <= {"vegan", "vegetarian"}, food["name"]

    pid = plan["id"]
    assert client.get(f"{V1}/nutrition/diet-plans/{pid}", headers=other.headers).status_code == 404
    shop = client.get(f"{V1}/nutrition/diet-plans/{pid}/shopping-list", headers=account.headers)
    assert shop.status_code == 200 and shop.json()
    assert all(s["total_g"] % 10 == 0 for s in shop.json())

    item = items[0]
    swaps = client.get(f"{V1}/nutrition/diet-plans/{pid}/items/{item['id']}/swaps",
                       headers=account.headers).json()  # fmt: skip
    assert swaps and all(s["food_item_id"] != item["food_item_id"] for s in swaps)
    url = f"{V1}/nutrition/diet-plans/{pid}/items/{item['id']}"
    swapped = client.patch(url, headers=account.headers,
                           json={"food_item_id": swaps[0]["food_item_id"]})  # fmt: skip
    assert swapped.status_code == 200
    almonds = _food(client, account, "Almonds")
    refused = client.patch(url, headers=account.headers, json={"food_item_id": almonds["id"]})
    assert refused.status_code == 422, "an allergen is never swapped in"
    assert client.patch(url, headers=other.headers, json={"quantity_g": 50}).status_code == 404

    active = client.post(f"{V1}/nutrition/diet-plans/{pid}/activate", headers=account.headers)
    assert active.json()["status"] == "active"
    current = client.get(f"{V1}/nutrition/diet-plans/current", headers=account.headers).json()
    assert current["id"] == pid
    assert client.get(f"{V1}/nutrition/diet-plans/current", headers=other.headers).json() is None


def test_a_plan_that_cannot_reach_targets_says_so(client: TestClient, account: Account) -> None:
    """Vegan without soy or nuts: the curated foods cannot reach the protein target. The plan
    keeps the filters and reports the gap instead of relaxing them."""
    onboard(client, account, diet_type="vegan")
    _goal(client, account)
    plan = client.post(f"{V1}/nutrition/diet-plans/generate", headers=account.headers,
                       json={"week_start": TODAY.isoformat(), "allergens": ["nuts", "soy"]}).json()  # fmt: skip
    assert plan["within_tolerance"] is False
    assert plan["missing_roles"] and any("miss the targets" in n for n in plan["notes"])
    assert any("B12" in n for n in plan["notes"])
    ids = {i["food_item_id"] for m in plan["meals"] for i in m["items"]}
    for food_id in ids:
        food = client.get(f"{V1}/foods/{food_id}", headers=account.headers).json()
        assert not {"nuts", "soy"} & set(food["allergen_tags"]) and food["diet_tags"] == ["vegan"]


def test_diet_plan_needs_a_goal(client: TestClient, account: Account) -> None:
    onboard(client, account)
    r = client.post(f"{V1}/nutrition/diet-plans/generate", headers=account.headers,
                    json={"week_start": TODAY.isoformat()})  # fmt: skip
    assert (r.status_code, r.json()["error"]["code"]) == (409, "no_active_goal")


def test_imported_steps_never_replace_typed_ones_or_add_calories(
    client: TestClient, account: Account
) -> None:
    onboard(client, account)
    assert _goal(client, account).status_code == 201

    def kcal() -> float:
        params = {"local_date": TODAY.isoformat()}
        body = client.get(f"{V1}/nutrition/macros", headers=account.headers, params=params).json()
        return float(body["targets"]["calories_kcal"])

    def steps() -> float:
        habits = client.get(f"{V1}/nutrition/habits", headers=account.headers).json()
        return float(next(h["today"] for h in habits if h["habit"] == "steps"))

    def log(value: int, source: str) -> None:
        body = {"local_date": TODAY.isoformat(), "habit": "steps", "value": value, "source": source}
        response = client.put(f"{V1}/nutrition/habits/log", headers=account.headers, json=body)
        assert response.status_code == 204, response.text

    before = kcal()
    log(6000, "user_entered")
    log(25000, "measured")  # a health import arriving later
    assert steps() == 6000
    log(7000, "user_entered")  # the person can still correct it
    assert steps() == 7000
    assert kcal() == before  # steps refine nothing on their own and never add calories
