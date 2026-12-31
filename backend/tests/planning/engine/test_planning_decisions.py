"""Decision trace is additive and describes the assembled result."""

from datetime import date, timedelta

import pytest

from app.schemas.plan import Interest, PlanState
from app.usecases.planning.run.engine import plan
from tests.support.clock import DAY
from tests.support.planning_fakes import NOW, fair, rain, state


def rows(payload):
    return {d.key: d.text for d in payload.decisions}


@pytest.mark.parametrize(
    "weather,mode,expected",
    [
        (rain, "auto", "雨の予報なので、屋内と短い散策を優先して組みます"),
        (fair, "auto", "本降りの雨の予報ではないので、そのまま組みます"),
        (fair, "rain", "指定に沿って、屋内と短い散策を優先して組みます"),
    ],
)
def test_weather(weather, mode, expected):
    st = state(DAY)
    st.weather_mode = mode
    p = plan(st, NOW, weather(DAY))
    assert expected in rows(p)["weather"]
    assert list(rows(p)) == ["weather", "safety", "conditions", "area", "excluded", "placed"]
    assert len(p.decisions) <= 6


def test_unavailable_weather():
    assert "取得できなかった" in rows(plan(state(DAY), NOW, None))["weather"]
    far = NOW.date() + timedelta(days=9)
    assert "予報がまだ無いので" in rows(plan(state(far), NOW, fair(DAY)))["weather"]


def test_constraints_and_placed_and_excluded():
    st = state(DAY, has_car=False)
    st.interests["mountain"] = Interest(mean=1, n=1)
    st.difficulty_cap = "L1"
    p = plan(st, NOW, rain(DAY))
    r = rows(p)
    assert "登山は入れません" in r["conditions"]
    assert "急な道は避けます" in r["conditions"]
    assert "公共交通" in r["conditions"]
    assert str(sum(s.kind == "activity" for s in p.slots)) in r["placed"]
    if p.excluded:
        reasons = list(dict.fromkeys(e.reason.text for e in p.excluded))
        assert all(x in r["excluded"] for x in reasons[:2])
        assert all(x not in r["excluded"] for x in reasons[2:] if x not in reasons[:2])


def test_fixed_and_excluded_areas():
    p = plan(state(DAY), NOW, fair(DAY))
    st = p.plan_state.model_copy(deep=True)
    s = next(s for s in p.slots if s.activity_id)
    st.pinned[s.slot] = s.activity_id
    assert "固定した体験のある" in rows(plan(st, NOW, fair(DAY)))["area"]
    st.pinned = {}
    st.excluded_areas = [p.area.id]
    assert p.area.name + "を除いて" in rows(plan(st, NOW, fair(DAY)))["area"]


def test_english_and_followups():
    p = plan(state(DAY), NOW, rain(DAY), lang="en")
    assert "rain" in rows(p)["weather"]
    assert "Conditions:" in rows(p)["conditions"]
    assert plan(PlanState(), NOW, None).decisions == []
    assert plan(state(NOW.date() + timedelta(days=1)), NOW, None).decisions == []
    assert plan(state(DAY, start_time=23 * 60), NOW, None).decisions == []


def test_no_plan_and_no_exclusions(monkeypatch):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core import verify
    from app.usecases.planning.core.assemble import AssembleResult
    from app.usecases.planning.run import engine

    empty = AssembleResult(None, {}, False, [], {}, False)
    monkeypatch.setattr(verify, "assemble", lambda *args: empty)
    p = plan(state(DAY), NOW, fair(DAY), data=get_planning_data())
    assert "見つかりませんでした" in rows(p)["placed"]
    assert "excluded" not in rows(p)
    assert len(p.decisions) == 5


def test_safety_unknown_and_future_and_warning():
    from tests.support.planning_fakes import unknown, warning_all

    r = rows(plan(state(DAY), NOW, unknown()))
    assert "警報は取得できませんでした" in r["safety"]
    assert "火山情報は取得できませんでした" in r["safety"]
    r = rows(plan(state(DAY), NOW, warning_all(DAY)))
    assert "警報は当日に確認" in r["safety"]
    r = rows(plan(state(NOW.date(), start_time=600), NOW, warning_all(NOW.date())))
    assert any(m in r["safety"] for m in ("にかほ市", "由利本荘市", "遊佐町", "酒田市"))
    assert "警報なし" not in r["safety"]


def test_bear_period_and_unknown_volcano_level():
    from copy import deepcopy

    from app.catalog.activity_store import get_planning_data
    from app.schemas.weather import VolcanoStatus

    data = deepcopy(get_planning_data())
    notice = {
        "type": "bear_warning",
        "status": "active",
        "title": "test",
        "period": {"start": "2026-10-18", "end": "2026-10-18"},
    }
    data.notices.append(notice)
    w = fair(DAY)
    w.volcano = VolcanoStatus(level=None, has_warning=True)
    p = plan(state(DAY), NOW, w, data=data)
    assert "クマの出没警報の期間中" in rows(p)["safety"]
    assert "不明のためレベル2として判定" in rows(p)["safety"]
    notice["period"]["end"] = "2026-10-17"
    p = plan(state(DAY), NOW, fair(DAY), data=data)
    assert "クマの出没警報の期間中" not in rows(p)["safety"]


@pytest.mark.parametrize(
    "lang,expected",
    [
        ("ja", "入れなかった体験の主な理由：first.／second."),
        ("en", "Main reasons some experiences were left out: first; second"),
    ],
)
def test_excluded_reasons_keep_order_and_deduplicate(lang, expected):
    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import Excluded, ExcludedReason
    from app.usecases.planning.core.assemble import assemble
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.core.verify import verify_plan
    from app.usecases.planning.write import render, render_assumptions, render_decisions, render_notes

    st = state(DAY)
    ctx = PlanContext.build(get_planning_data(), st, NOW, fair(DAY))
    res = assemble(ctx, {}, [], verify_plan)
    res.evals = dict([(aid, ev) for aid, ev in res.evals.items() if ev.block is not None][:4])
    excluded = [
        Excluded(activity_id=str(i), title=str(i), reason=ExcludedReason(rule_id=str(i), level="stop", text=reason))
        for i, reason in enumerate(["first.", "first.", "second.", "third."])
    ]
    result = render_decisions.decisions(
        res, ctx, st, render_assumptions.weather_summary(res, ctx), excluded, render.build_slots(res, ctx, lang), lang
    )
    text = next(d.text for d in result if d.key == "excluded")
    assert text == expected


@pytest.mark.parametrize(
    "lang,expected",
    [
        ("ja", "4 件を 9:00〜16:58 に並べました"),
        ("en", "Arranged 4 experiences from 9:00 to 16:58"),
    ],
)
def test_chronological_times_and_non_meal_lunch_band(lang, expected):
    p = plan(state(DAY), NOW, fair(DAY), lang=lang)
    assert any(s.lunch for s in p.slots)
    acts = [s for s in p.slots if s.activity_id]
    count = len(acts)
    assert rows(p)["placed"].startswith(f"{count} 件" if lang == "ja" else f"Arranged {count} experiences")
    assert acts[0].start in rows(p)["placed"] and acts[-1].end in rows(p)["placed"]


def decision_context(st):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core.assemble import assemble
    from app.usecases.planning.core.plan_context import PlanContext
    from app.usecases.planning.core.verify import verify_plan

    ctx = PlanContext.build(get_planning_data(), st, NOW, fair(DAY))
    return ctx, assemble(ctx, {}, [], verify_plan)


@pytest.mark.parametrize(
    "lang,lunch_text",
    [
        ("ja", "。昼食を 12:00 に入れました"),
        ("en", "; lunch at 12:00"),
    ],
)
def test_lunch_placeholder_clause(lang, lunch_text):
    from app.usecases.planning.write import render, render_assumptions, render_decisions, render_notes

    st = state(DAY)
    ctx, res = decision_context(st)
    slots = render.build_slots(res, ctx, lang)
    # Keep a midday activity's times, but explicitly model a lunch placeholder.
    lunch = next(s for s in slots if s.slot == "lunch")
    lunch.kind = "lunch_placeholder"
    lunch.activity_id = None
    lunch.lunch.packed = False
    result = render_decisions.decisions(res, ctx, st, render_assumptions.weather_summary(res, ctx), [], slots, lang)
    text = next(d.text for d in result if d.key == "placed")
    assert text.endswith(lunch_text.replace("12:00", lunch.start))
    count = sum(s.activity_id is not None for s in slots)
    assert text.startswith(f"{count} 件" if lang == "ja" else f"Arranged {count} experiences")


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("limit", [None, 3])
def test_exclusion_total_before_display_limit(lang, limit):
    from app.usecases.planning.write import render, render_assumptions, render_decisions, render_notes

    st = state(DAY, has_car=False)
    ctx, res = decision_context(st)
    slots = render.build_slots(res, ctx, lang)
    placed = {s.activity_id for s in slots if s.activity_id}
    eligible = [
        aid
        for aid, ev in res.evals.items()
        if ev.block is not None
        and aid not in ctx.dismissed
        and ev.act.primary_tag not in ctx.avoid
        and aid not in placed
    ]
    assert len(eligible) > 5
    if limit:
        res.evals = {aid: res.evals[aid] for aid in eligible[:limit]}
    expected_count = limit or len(eligible)
    excluded = render_notes.build_excluded(res, ctx, placed, lang)
    assert len(excluded) == min(expected_count, 5)
    result = render_decisions.decisions(
        res, ctx, st, render_assumptions.weather_summary(res, ctx), excluded, slots, lang
    )
    reason_texts = list(dict.fromkeys(e.reason.text for e in excluded))[:2]
    reasons = ("／" if lang == "ja" else "; ").join(
        reason if lang == "ja" else reason.removesuffix(".") for reason in reason_texts
    )
    expected = (
        f"入れなかった体験の主な理由：{reasons}"
        if lang == "ja"
        else f"Main reasons some experiences were left out: {reasons}"
    )
    assert next(d.text for d in result if d.key == "excluded") == expected


@pytest.mark.parametrize(
    "lang,expected",
    [
        ("ja", "車なしなので、公共交通やタクシー、自転車で行ける体験に絞ります（行き方は当日の確認に入れます）"),
        (
            "en",
            "Without a car, only experiences reachable by public transport, taxi or bicycle are considered (how to get there is added to the on-the-day checks)",
        ),
    ],
)
def test_no_car_policy(lang, expected):
    p = plan(state(DAY, has_car=False), NOW, fair(DAY), lang=lang)
    assert expected in rows(p)["conditions"]
    from app.usecases.planning.core.gates import access_without_car

    ctx, _ = decision_context(state(DAY, has_car=False))
    assert all(access_without_car(ctx.data.activities[s.activity_id], ctx) for s in p.slots if s.activity_id)
    assert expected not in rows(plan(state(DAY), NOW, fair(DAY), lang=lang))["conditions"]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_area_text_uses_actual_search_restriction_and_fallback(lang):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core.plan_context import area_name

    data = get_planning_data()
    ordinary = plan(state(DAY), NOW, fair(DAY), lang=lang)
    st = state(DAY)
    st.excluded_areas = [ordinary.area.id]
    restricted = plan(st, NOW, fair(DAY), lang=lang)
    name = area_name(data, ordinary.area.id, lang)
    assert (name + "を除いて" if lang == "ja" else "Excluded " + name) in rows(restricted)["area"]
    st.excluded_areas = list(data.areas)
    fallback = plan(st, NOW, fair(DAY), lang=lang)
    assert rows(fallback)["area"] == rows(ordinary)["area"]


def test_english_rows_have_no_trailing_space_and_use_ascii_separators():
    """英語の文は末尾に空白を残さず、理由の区切りは「; 」。"""
    p = plan(state(date(2026, 10, 18)), NOW, fair(date(2026, 10, 18)), lang="en")
    rows = {d.key: d.text for d in p.decisions}
    for text in rows.values():
        assert text == text.rstrip()
    if "excluded" in rows:
        assert "／" not in rows["excluded"]
