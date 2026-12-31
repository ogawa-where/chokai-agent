"""explicit values explain; feasibility remains authoritative."""

import re
from dataclasses import replace
from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import Interest, Theme
from app.usecases.planning.core.assemble import Assembled, AssembleResult, Item
from app.usecases.planning.core.plan_context import PlanContext
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write import render, render_reason
from app.usecases.planning.write.answer_text import plan_answer_text
from tests.support.planning_fakes import NOW, fair, rain, state

D = get_planning_data()
DAY = date(2027, 5, 15)
JA = re.compile(r"[ぁ-ゖァ-ヺ一-龯]")


def context(values=(), data=D):
    st = state(DAY, effort="normal", has_car=True)
    st.chosen_values = list(values)
    return PlanContext.build(data, st, NOW, fair(DAY))


def result(*ids):
    items = [
        Item(
            start=i * 2,
            span=1,
            act=D.activities[aid],
            begin=540 + i * 240,
            end=540 + i * 240 + (D.activities[aid].dmax or 60),
        )
        for i, aid in enumerate(ids)
    ]
    return AssembleResult(Assembled("kisakata", "fair", items, 0, 0), {}, False, [], {}, False)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_slots_copy_data_and_leave_placeholders_empty(lang):
    res = result("ACT-0106")
    res.plan.items.append(Item(start=1, span=1, kind="lunch", begin=720, end=780))
    slots = render.build_slots(res, context(), lang)
    s = slots[0]
    assert s.experience == D.experience_lines[s.activity_id][lang]
    assert s.value_tags == D.value_tags[s.activity_id]
    assert s.value_tags is not D.value_tags[s.activity_id]
    assert slots[1].experience is slots[1].value_tags is None
    missing = replace(D, experience_lines={}, value_tags={})
    s = render.build_slots(res, context(data=missing), lang)[0]
    assert s.experience is s.value_tags is None


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_narrative_uses_time_order_and_data_phrases(lang):
    res = result("ACT-0203", "ACT-0106")
    res.plan.items.reverse()
    got = render.theme(res, context(["view"]), lang)
    row = D.narratives["NAR-0001"]
    first, last = (row["phrases"][aid][lang] for aid in ("ACT-0203", "ACT-0106"))
    expected = (
        f"{row['title'][lang]}：{first}から、{last}へ"
        if lang == "ja"
        else f"{row['title'][lang]}: from {first} to {last}"
    )
    assert got == Theme(kind="narrative", id="NAR-0001", text=expected)
    if lang == "en":
        assert not JA.search(got.text)


# 体験価値タグ v2: ACT-0106 は rest 0 になったので、view と rest の両方を持つ ACT-0213（法体の滝・園地）で見る
@pytest.mark.parametrize(
    "aid,values,ja,en",
    [
        ("ACT-0106", ["view"], "景色を大事にした1日", "A day built around the scenery"),
        (
            "ACT-0213",
            ["view", "rest"],
            "景色と、のんびりを大事にした1日",
            "A day built around the scenery and taking it easy",
        ),
        ("ACT-0106", ["view", "local"], "景色を大事にした1日", "A day built around the scenery"),
    ],
)
def test_values_theme_only_claims_carried_values(aid, values, ja, en):
    for lang, expected in [("ja", ja), ("en", en)]:
        got = render.theme(result(aid), context(values), lang)
        assert got.kind == "values"
        assert got.text == expected
        assert got.id == ("view,rest" if values == ["view", "rest"] else "view")


def test_no_theme_without_supported_explicit_values():
    for values in ([], ["local"]):
        assert render.theme(result("ACT-0106"), context(values)) is None
    assert render.theme(result(), context(["view"])) is None


@pytest.mark.parametrize("value", ["view", "learn", "move", "rest", "local", "unique"])
@pytest.mark.parametrize("lang", ["ja", "en"])
def test_value_reason_central_only_and_pinned_priority(value, lang):
    aid = next(aid for aid, tags in D.value_tags.items() if tags[value] == 2 and aid in D.activities)
    it = Item(0, 1, D.activities[aid])
    ctx = context([value])
    got = render_reason.reason_for(it, ctx, "fair", lang=lang)
    assert got.code == "value" and got.codes[0] == "value"
    from app.usecases.i18n import t

    assert got.clauses[0] == t("reason.value", lang, wish=t(f"value.wish.{value}", lang))
    assert got.fits[0].key == f"value:{value}"
    assert got.fits[0].label == D.value_labels[value][f"short_{lang}"]
    assert len(got.clauses) <= 3
    if lang == "en":
        assert not JA.search(got.text)
    it.pinned = True
    assert render_reason.reason_for(it, ctx, "fair", lang=lang).code == "pinned"


def test_interest_is_first_secondary_and_implicit_values_are_silent():
    it = result("ACT-0106").plan.items[0]
    ctx = context(["view"])
    ctx.interests[it.act.primary_tag] = Interest(mean=2, n=2, status="confirmed")
    got = render_reason.reason_for(it, ctx, "rain")
    assert got.codes[:2] == ["value", "interest"]
    assert len(got.clauses) == 3
    ctx.chosen_values = []
    baseline = render_reason.reason_for(it, ctx, "rain")
    ctx.values["view"] = Interest(mean=2, n=2, status="inferred")
    assert render_reason.reason_for(it, ctx, "rain") == baseline
    ctx.chosen_values = ["learn"]  # Mototaki carries learn=1, not central.
    assert render_reason.reason_for(it, ctx, "rain") == baseline


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("weather", [fair, rain])
def test_first_reply_prepends_theme_and_replans_keep_existing_text(lang, weather):
    st = state(DAY, effort="normal", has_car=True)
    st.chosen_values = ["view", "rest"]
    p = plan(st, NOW, weather(DAY), lang=lang)
    assert p.theme
    bare = p.model_copy(update={"theme": None})
    punctuation = "。" if lang == "ja" else "."
    assert plan_answer_text(p, data=D, lang=lang) == p.theme.text + punctuation + (
        " " if lang == "en" else ""
    ) + plan_answer_text(bare, data=D, lang=lang)
    assert plan_answer_text(p, data=D, lang=lang, first_ok=False) == plan_answer_text(
        bare, data=D, lang=lang, first_ok=False
    )


@pytest.mark.parametrize("weather", [fair, rain])
def test_pillar_one_unchanged_for_same_slots(weather):
    st = state(DAY, effort="normal", has_car=True)
    st.day.pace = "normal"  # Hold pace fixed while testing value explanations.
    base = plan(st, NOW, weather(DAY))
    # 選んだ価値は順位（value_cover）に効く。base のプランがすでに中心の体験を持つ価値を選べば、組は同じ
    data = get_planning_data()
    covered = [
        v
        for v in ("view", "rest", "learn", "local", "unique", "move")
        if any(data.value_tags.get(s.activity_id, {}).get(v) == 2 for s in base.slots if s.activity_id)
    ]
    st.chosen_values = covered[:2]  # No observations: same scoring and slots.
    got = plan(st, NOW, weather(DAY))
    assert [s.activity_id for s in got.slots] == [s.activity_id for s in base.slots]
    for key in ("day_checks", "excluded", "weather", "assumptions"):
        assert getattr(got, key) == getattr(base, key)
    for a, b in zip(got.slots, base.slots):
        assert a.model_dump(exclude={"reason"}) == b.model_dump(exclude={"reason"})
    assert any(s.links for s in got.slots)
    if weather is fair:
        assert got.day_checks


@pytest.mark.parametrize(
    "day,cond",
    [
        (date(2027, 1, 15), {}),
        (date(2027, 5, 15), {}),
        (date(2027, 5, 15), {"start_time": 15 * 60}),
    ],
)
def test_best_value_match_never_overrides_gates(day, cond):
    from app.usecases.planning.core.assemble import assemble

    st = state(day, effort="hard", has_car=True, **cond)
    st.chosen_values = ["move", "unique"]
    st.values = {v: Interest(mean=2, n=2, status="confirmed") for v in st.chosen_values}
    ctx = PlanContext.build(D, st, NOW, fair(day))
    from app.usecases.planning.core.verify import verify_plan

    res = assemble(ctx, dict(st.pinned), list(st.excluded_areas), verify_plan)
    blocked = {aid for aid, ev in res.evals.items() if ev.block}
    assert blocked
    p = plan(st, NOW, fair(day))
    assert not blocked.intersection(s.activity_id for s in p.slots)


def test_all_english_activity_output_is_clean():
    ctx = context(["view", "unique"])
    for aid in D.activities:
        slots = render.build_slots(result(aid), ctx, "en")
        assert not JA.search(slots[0].experience or "")
        assert not JA.search(slots[0].reason.text)


def test_theme_ties_prefer_coverage_then_matching_members_then_id():
    res = result("ACT-0106", "ACT-0203")
    phrases = D.narratives["NAR-0001"]["phrases"]
    acts = {aid: replace(a, narrative_ids=("NAR-a", "NAR-b", "NAR-c")) for aid, a in D.activities.items()}
    for it in res.plan.items:
        it.act = acts[it.act.id]
    rows = {
        "NAR-c": {"title": {"ja": "c"}, "phrases": phrases},
        "NAR-b": {"title": {"ja": "b"}, "phrases": phrases},
        "NAR-a": {"title": {"ja": "a"}, "phrases": phrases},
    }
    data = replace(D, activities=acts, narratives=rows)
    assert render.theme(res, context(["view"], data)).id == "NAR-a"
    # Give b a third member: coverage takes precedence over id.
    third = replace(acts["ACT-0907"], narrative_ids=("NAR-b",))
    res.plan.items.append(Item(2, 1, third, order=2))
    assert render.theme(res, context(["view"], data)).id == "NAR-b"
    # Equal coverage; a covers the activity with no chosen-value match.
    res.plan.items[-1].act = replace(third, narrative_ids=("NAR-a",))
    fourth = replace(acts["ACT-0901"], narrative_ids=("NAR-b",))
    res.plan.items.append(Item(2, 1, fourth, order=3))
    tags = {aid: {"view": int(aid != third.id)} for aid in acts}
    data = replace(data, value_tags=tags)
    assert render.theme(res, context(["view"], data)).id == "NAR-b"


@pytest.mark.parametrize(
    "aid,day,rule",
    [
        ("ACT-0605", date(2026, 11, 10), "GATE-ROAD-1"),
        ("ACT-0203", date(2027, 1, 15), "PLAN-SEASON"),
        ("ACT-0101", date(2027, 8, 20), "GATE-DAY-3"),
    ],
)
def test_specific_gate_blocks_even_unique_best_value_match(aid, day, rule):
    from app.usecases.planning.core.gates import evaluate

    tags = {key: {"move": 2 if key == aid else 0} for key in D.activities}
    data = replace(D, value_tags=tags)
    st = state(day, effort="hard", has_car=True)
    st.chosen_values = ["move"]
    st.values = {"move": Interest(mean=2, n=2, status="confirmed")}
    ctx = PlanContext.build(data, st, NOW, fair(day))
    ev = evaluate(data.activities[aid], ctx, rain_mode=False)
    assert ev.block and ev.block.rule.id == rule
    payload = plan(st, NOW, fair(day), data=data)
    assert aid not in [s.activity_id for s in payload.slots]


def test_sunset_gate_rejects_best_match_at_late_placement():
    from app.usecases.planning.core.assemble import assemble
    from app.usecases.planning.core.gates import time_check
    from app.usecases.planning.core.verify import verify_plan

    ctx = context(["move"])
    act = D.activities["ACT-0211"]
    assert act.difficulty >= 2
    late = time_check(act, ctx, ctx.sun.dusk - 30, ctx.sun.dusk + 240)
    assert late.block and late.rule.id == "GATE-DAY-2"
    # A constrained daylight window makes every placement fail, regardless of score.
    ctx.sun = replace(ctx.sun, sunset=ctx.start + 45, dusk=ctx.start + 60)
    ctx.values = {"move": Interest(mean=2, n=2, status="confirmed")}
    data = replace(D, value_tags={aid: {"move": 2 if aid == act.id else 0} for aid in D.activities})
    ctx.data = data
    res = assemble(ctx, {}, [], verify_plan)
    if res.plan:
        assert act.id not in [it.act.id for it in res.plan.items if it.act]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_pinned_chosen_card_also_names_the_value(lang):
    # 札で選んで固定した体験も、選んだ価値に触れる。価値を選んでいなければ従来どおり
    it = Item(start=0, span=1, act=D.activities["ACT-1002"], pinned=True)
    r = render_reason.reason_for(it, context(["rest"]), "fair", lang=lang)
    assert r.code == "pinned" and len(r.clauses) == 2
    assert r.clauses[1] == (
        "「のんびりしたい」というご希望に合わせて選びました"
        if lang == "ja"
        else "Chosen for your wish to slow down and catch your breath"
    )
    assert len(render_reason.reason_for(it, context(), "fair", lang=lang).clauses) == 1


@pytest.mark.parametrize(
    "lang,chosen,pinned",
    [("ja", "あなたが選んだ体験です", "固定した予定です"), ("en", "You chose this", "Pinned by you")],
)
def test_card_choice_is_not_described_as_a_pin(lang, chosen, pinned):
    import dataclasses

    aid = next(aid for aid, tags in D.value_tags.items() if tags["view"] == 2 and aid in D.activities)
    it = Item(0, 1, D.activities[aid])
    it.pinned = True
    ctx = context(["view"])
    assert render_reason.reason_for(it, ctx, "fair", lang=lang).text.startswith(chosen)
    explicit = dataclasses.replace(ctx, explicit_pins=frozenset({aid}))
    got = render_reason.reason_for(it, explicit, "fair", lang=lang)
    assert got.text.startswith(pinned) and got.code == "pinned"
