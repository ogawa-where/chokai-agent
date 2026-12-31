"""ドキュメントだけの食の追加、季節の答え、地元の昼食の選択"""

import json
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import WeatherSummary
from app.usecases.answers.catalog_answers import catalog_answer
from app.usecases.planning.core import assemble
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.lunch import area_rank, food_line, spot_open
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.write import render, render_decisions
from tests.support.planning_fakes import NOW, fair, state

ROOT = Path(__file__).resolve().parents[4]
DATA = ROOT / "chokai_knowledge/data"


def test_added_restaurants_have_document_quotes_and_real_coordinates():
    document = json.loads((DATA / "lunch_spots.json").read_text())
    data = get_planning_data()
    sites = {s["id"] for s in json.loads((DATA / "sites.json").read_text())["sites"]}
    osm = json.loads((DATA / "places_osm.json").read_text())["places"]
    assert len(document["spots"]) == 10
    for row in document["spots"]:
        assert row["site_id"] in sites
        source = row["source"]
        assert source["heading"] in (ROOT / source["file"]).read_text()
        for evidence in row["evidence"]:
            assert evidence["quote"] in (ROOT / evidence["file"]).read_text()
        if row["id"] >= "LUNCH-0006" and row["hours"] is None:
            assert row["hours_status"] == "unconfirmed"
        if row["site_id"] in {"SITE-0060", "SITE-0061", "SITE-0062"}:
            site = data.sites[row["site_id"]]
            assert any((site.lat, site.lon) == (o["lat"], o["lon"]) for o in osm)
    assert "鳥海高原ヨーグルト" in data.lunch_spots["LUNCH-0006"].food["ja"]
    assert data.lunch_spots["LUNCH-0010"].hours[0]["close"] == "14:00"


@pytest.mark.parametrize("text", ["ご当地グルメは？", "名物は？", "郷土料理は？", "What local specialties can I try?"])
def test_november_food_is_separate_from_lunch_and_deterministic(text):
    lang = "en" if text.isascii() else "ja"
    turn = PlanTurn(user_text=text, lang=lang, now=datetime(2026, 11, 9, 12, tzinfo=JST))
    data = get_planning_data()
    answer = catalog_answer(turn, data)
    assert answer == catalog_answer(turn, data)
    assert sum(line.startswith("・") for line in answer.splitlines()) == 4
    assert ("Shonai persimmons" if lang == "en" else "庄内柿") in answer
    assert ("Hirata red leeks" if lang == "en" else "平田赤ねぎ") in answer
    assert ("unconfirmed" if lang == "en" else "未確認") in answer
    assert "8人分" not in answer
    assert "稲倉山荘" not in answer
    if lang == "en":
        assert "庄内" not in answer


def test_summer_food_and_calendar_sources():
    data = get_planning_data()
    turn = PlanTurn(user_text="ご当地グルメは？", now=datetime(2026, 7, 9, 12, tzinfo=JST))
    answer = catalog_answer(turn, data)
    assert "岩ガキ" in answer and "土田水産" in answer
    assert "庄内柿" not in answer
    for row in data.seasonal_foods:
        assert row["months"] and set(row["months"]) <= set(range(1, 13))
        source = row["source"]
        document = (ROOT / source["file"]).read_text()
        assert source["quote"] in document and source["heading"] in document


def test_lunch_card_food_includes_locality_landmark_and_dish():
    data = get_planning_data()
    line = food_line(data.lunch_spots["LUNCH-0006"], data)
    assert all(word in line for word in ["酒田市", "鳥海山荘", "ヨーグルト"])
    line = food_line(data.lunch_spots["LUNCH-0006"], data, "en")
    assert all(word in line for word in ["Sakata", "Chokai Sanso", "yogurt"])
    turn = PlanTurn(user_text="Where can I have lunch?", lang="en", now=datetime(2026, 11, 9, 12, tzinfo=JST))
    assert "Lunch options" in catalog_answer(turn, data)
    day = date(2027, 5, 15)
    ctx = PlanContext.build(data, state(day, has_car=True), NOW, fair(day))
    assert spot_open(data.lunch_spots["LUNCH-0007"], ctx, 720, 780) == (True, ["lunch.check_hours"])


def lunch_context(monkeypatch, local=True):
    data = get_planning_data()
    spots = {k: data.lunch_spots[k] for k in ["LUNCH-0006", "LUNCH-0010"] if local or k != "LUNCH-0006"}
    data = replace(data, lunch_spots=spots)
    day = date(2027, 5, 15)
    st = state(day, has_car=True)
    ctx = PlanContext.build(data, st, NOW, fair(day))
    activity = next(a for a in data.activities.values() if data.site_of(a).area == "sakata_yunodai")
    items = [
        assemble.Item(0, 1, act=activity, begin=600, end=660),
        assemble.Item(1, 1, kind="lunch", begin=720, end=780),
    ]
    monkeypatch.setattr("app.usecases.planning.core.lunch.spot_open", lambda *args: (True, []))
    monkeypatch.setattr(assemble, "travel_leg", lambda ctx, a, b: (15 if "SITE-0060" in (a, b) else 5, True))
    return data, st, ctx, items


def test_same_area_beats_cheaper_adjacent_lunch(monkeypatch):
    data, st, ctx, items = lunch_context(monkeypatch)
    result = assemble.lunch_choice(items, ctx, "between", search_areas=["sakata_yunodai"])
    assert result[1].id == "LUNCH-0006"
    assert area_rank("tobishima", {"yuza"}) == 2
    assert area_rank("yuza", {"tobishima"}) == 2


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_adjacent_lunch_has_reason_and_travel_minutes(monkeypatch, lang):
    data, st, ctx, items = lunch_context(monkeypatch, local=False)
    result = assemble.lunch_choice(items, ctx, "between", search_areas=["sakata_yunodai"])
    assert result[1].id == "LUNCH-0010"
    items[-1].spot = result[1]
    res = assemble.AssembleResult(
        assemble.Assembled("sakata_yunodai", "fair", items, 0, 0), {}, False, [], {}, False, ["sakata_yunodai"]
    )
    decisions = render_decisions.decisions(res, ctx, st, WeatherSummary(available=False), [], [], lang)
    text = next(d.text for d in decisions if d.key == "lunch_area")
    assert "5" in text and result[1].name[lang] in text
    assert ("No documented lunch option" if lang == "en" else "行程に合う候補がないので") in text


def test_rendered_lunch_payload_keeps_food_visible(monkeypatch):
    data, st, ctx, items = lunch_context(monkeypatch)
    meal = items[-1]
    meal.spot = data.lunch_spots["LUNCH-0006"]
    res = assemble.AssembleResult(
        assemble.Assembled("sakata_yunodai", "fair", [meal], 0, 0), {}, False, [], {}, False, ["sakata_yunodai"]
    )
    slot = render.build_slots(res, ctx)[0]
    assert slot.lunch.food == food_line(meal.spot, data)
    assert all(word in slot.lunch.food for word in ["酒田市", "鳥海山荘", "ヨーグルト"])
    decisions = render_decisions.decisions(res, ctx, st, WeatherSummary(available=False), [], [])
    assert all(d.key != "lunch_area" for d in decisions)


def test_no_nonadjacent_lunch_detour(monkeypatch):
    data, st, ctx, items = lunch_context(monkeypatch)
    assert assemble.lunch_choice(items, ctx, "between", search_areas=["tobishima"]) is None
    # 明示の店の頼みは、自動の地域順位より優先できる
    chosen = assemble.lunch_choice(items, ctx, "between", "LUNCH-0006", ["tobishima"])
    assert chosen[1].id == "LUNCH-0006"


def test_lunch_catalog_filters_newly_covered_municipality():
    data = get_planning_data()
    turn = PlanTurn(user_text="酒田でお昼はどこ？", now=datetime(2026, 11, 9, 12, tzinfo=JST))
    answer = catalog_answer(turn, data)
    assert "ぶなの森" in answer
    assert "遊楽里" not in answer
    assert "ねむの丘" not in answer
