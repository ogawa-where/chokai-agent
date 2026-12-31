"""見ごろを選んだ結果を場所とともに伝える。"""

from datetime import date, datetime

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import HistoryEntry, PlanAction
from app.usecases.planning.core import verify
from app.usecases.planning.core.assemble import Item, in_peak
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.peak import should_announce, signature
from app.usecases.planning.run import engine
from app.usecases.planning.write import render, render_reason, situational, voi
from app.usecases.planning.write.answer_text import plan_answer_text
from tests.support.planning_fakes import fair, rain, state

D = get_planning_data()
DAY = date(2026, 10, 30)
NOW = datetime(2026, 10, 29, 8, tzinfo=JST)


def ready(peak=True):
    st = state(DAY, start_time=540, party_size=1, youngest="none", has_car=True, effort="normal")
    st.chosen_values = ["move", "unique"]
    st.peak_first = peak
    return st


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("wet", [False, True])
def test_peak_cards_and_answer_name_real_places(lang, wet):
    st = ready()
    weather = rain(DAY) if wet else fair(DAY)
    payload = engine.plan(st, NOW, weather, data=D, lang=lang)
    assert payload.status == "ok"
    ctx, result = verify.assemble_day(st, NOW, weather, D)
    placed = [s for s in payload.slots if s.activity_id and in_peak(D.activities[s.activity_id], ctx)]
    assert placed
    sentence = next(d.text for d in payload.decisions if d.key == "peak")
    assert sentence in plan_answer_text(payload, data=D, lang=lang)
    for slot in placed:
        assert slot.title in sentence
        assert ("の見ごろ" if lang == "ja" else " best") in slot.reason.text
        assert any(f.key == "season" for f in slot.reason.fits)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_peak_disabled_preserves_reasons(lang):
    st = ready(False)
    p = engine.plan(st, NOW, rain(DAY), data=D, lang=lang)
    assert not any(d.key == "peak" for d in p.decisions)
    assert ("見ごろは「" if lang == "ja" else "You can enjoy the autumn leaves at") not in plan_answer_text(
        p, data=D, lang=lang
    )


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("pinned", [False, True])
def test_peak_reason_precedes_other_secondary_clauses(lang, pinned):
    st = ready()
    ctx, _ = verify.assemble_day(st, NOW, rain(DAY), D)
    act = D.activities["ACT-0106"]
    reason = render_reason.reason_for(Item(start=0, span=1, act=act, pinned=pinned), ctx, "rain", lang=lang)
    assert ("紅葉の見ごろです" if lang == "ja" else "The autumn leaves are at their best") == reason.clauses[1]
    assert len(reason.clauses) <= 3


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_no_peak_explains_time_constraints(monkeypatch, lang):
    st = ready()
    original = engine.verify_plan

    def reject_peak(plan, ctx):
        if any(in_peak(it.act, ctx) for it in plan.items if it.act):
            return ["見ごろの行程は時間が足りない"]
        return original(plan, ctx)

    monkeypatch.setattr(engine, "verify_plan", reject_peak)
    monkeypatch.setattr(verify, "verify_plan", reject_peak)  # assemble_dayが使う側
    p = engine.plan(st, NOW, fair(DAY), data=D, lang=lang)
    assert not signature(p, D)
    sentence = next(d.text for d in p.decisions if d.key == "peak")
    assert (
        "移動距離や時間の制約のため入れられませんでした"
        if lang == "ja"
        else "because of travel distances and available time"
    ) in sentence
    assert sentence in plan_answer_text(p, data=D, lang=lang)


def test_announce_once_then_when_peak_places_change():
    st = ready()
    p = engine.plan(st, NOW, rain(DAY), data=D)
    assert should_announce(p, None, D)
    assert not should_announce(p, p.model_copy(deep=True), D)
    sentence = next(d.text for d in p.decisions if d.key == "peak")
    assert sentence not in plan_answer_text(p, data=D, previous=p)
    old = p.model_copy(deep=True)
    old.slots = [s for s in old.slots if not any(s.activity_id == aid for aid, _ in signature(p, D))]
    assert not should_announce(p, old, D)  # 出発・交通・人数の変更だけで見ごろの場所が変わっても、見ごろの話は足さない
    old.plan_state.focus = "ACT-0605"  # 見る場所の希望（関心・価値・日・地域）を変えた発話なら伝える
    assert should_announce(p, old, D)
    old = p.model_copy(deep=True)
    p.plan_state.history.append(HistoryEntry(seq=1, kind="set_condition", target="peak_first"))
    assert should_announce(p, old, D)
    # 聞き取りの最後も、問いへの回答直後と同じく伝える。
    old.status = "need_question"
    assert should_announce(p, old, D)


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("wet", [False, True])
def test_peak_question_examples_survive_writer(monkeypatch, lang, wet):
    from app.usecases.dialogue.question_writer import verify as verify_question

    st = ready(None)
    st.intake = True
    st.asked = ["voi", "agentq", "values", "experience", "origin", "party"]
    monkeypatch.setattr(voi, "material", lambda *args: "changed")
    monkeypatch.setattr(situational, "PREF_MIN_CHANGED", 0)
    weather = rain(DAY) if wet else fair(DAY)
    from app.usecases.planning.core import verify as plan_verify

    ctx, _ = plan_verify.assemble_day(st, NOW, weather, D)
    candidates = situational.build_candidates(st, ctx, lang)
    c = next(c for c in candidates if c.key == "peak")
    names = c.facts[2:]
    assert 1 <= len(names) <= 2
    assert all(name in c.text for name in names)
    assert verify_question(c, c.text.replace(names[0], ""), lang, D, []) == "missing_fact"
    acts = [next(a for a in D.activities.values() if a.name(lang) == name) for name in names]
    assert len({a.first_site for a in acts}) == len(acts)
    from app.usecases.planning.core.assemble import Evaluator, is_usable, mode_for

    ev = Evaluator(ctx)
    for a in acts:
        evaluated = ev.all(mode_for(ctx, D.site_of(a).area))[a.id]
        assert in_peak(a, ctx) and is_usable(evaluated, ctx) and evaluated.placements


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_conversation_545_mototaki_peak(lang):
    st = ready()
    st.focus = "ACT-0106"
    p = engine.plan(st, NOW, rain(DAY), data=D, lang=lang)
    slot = next(s for s in p.slots if s.activity_id == "ACT-0106")
    assert ("紅葉の見ごろ" if lang == "ja" else "autumn leaves are at their best") in slot.reason.text
    assert ("紅葉の見ごろは「元滝伏流水 散策」" if lang == "ja" else "the autumn leaves at ") in plan_answer_text(
        p, data=D, lang=lang
    )


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_peak_rain_block_reason(lang):
    from dataclasses import replace

    from app.usecases.planning.core.assemble import Evaluator, mode_for

    st = ready()
    ctx, _ = verify.assemble_day(st, NOW, rain(DAY), D)
    evaluator = Evaluator(ctx)
    blocked = [
        a
        for a in D.activities.values()
        if in_peak(a, ctx)
        and (ev := evaluator.all(mode_for(ctx, D.site_of(a).area))[a.id]).block
        and "RAIN" in ev.block.rule.id
    ]
    assert blocked
    # 雨で外れる見ごろの体験だけがある地域を再現する。
    data = replace(D, activities={a.id: a for a in D.activities.values() if not in_peak(a, ctx) or a in blocked})
    p = engine.plan(st, NOW, rain(DAY), data=data, lang=lang)
    assert not signature(p, data)
    sentence = next(d.text for d in p.decisions if d.key == "peak")
    assert ("雨の予報のため入れられませんでした" if lang == "ja" else "because of the rain forecast") in sentence
    assert sentence in plan_answer_text(p, data=data, lang=lang)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_chat_reply_announces_changed_peak_without_repeating(lang):
    from app.usecases.chat_turn.plan_narration import chat_plan_text
    from app.usecases.planning.core.turn_args import PlanTurn

    st = ready()
    st.focus = "ACT-0106"
    p = engine.plan(st, NOW, rain(DAY), data=D, lang=lang)
    sentence = next(d.text for d in p.decisions if d.key == "peak")
    first = PlanTurn(now=NOW, weather=rain(DAY), lang=lang)
    assert sentence in chat_plan_text(p, first, None)
    previous = p.model_copy(deep=True)
    repeat = PlanTurn(now=NOW, weather=rain(DAY), lang=lang, plan_payload=previous)
    assert sentence not in chat_plan_text(p, repeat, None)
    previous.slots = [s for s in previous.slots if s.activity_id not in {aid for aid, _ in signature(p, D)}]
    assert sentence not in chat_plan_text(p, repeat, None)  # 出発・交通・人数の変更だけなら、見ごろの話は足さない
    previous.plan_state.focus = "ACT-0605"  # 見る場所の希望を変えた発話なら伝える
    assert sentence in chat_plan_text(p, repeat, None)


def test_peak_sentence_names_each_activity_under_one_season():
    """サケの遡上の見学（salmon_run・autumn_leaves）を「紅葉の見ごろは…」にも並べない。"""
    from datetime import date
    from types import SimpleNamespace

    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.core.peak import result_text
    from app.usecases.planning.core.scoring import season_fit

    data = get_planning_data()
    day = date(2026, 10, 30)
    act = data.activities["ACT-0905"]
    tag = season_fit(act, day)[1]
    ctx = SimpleNamespace(data=data, day=day, peak_first=True)
    import app.usecases.planning.core.peak as peak

    original = peak.in_peak
    peak.in_peak = lambda a, c: True
    try:
        text = result_text(None, ctx, [SimpleNamespace(activity_id="ACT-0905")])
    finally:
        peak.in_peak = original
    assert text.count("の見ごろは") == 1 and f"{act.name('ja')}" in text and tag


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_named_reason_not_repeated_by_focus_note(lang):
    """竜ヶ原湿原が期間外のとき：「「竜ヶ原…」は入れていません。…」のあとに
    「…はこの日は組めないため、ほかの体験で組みました」を重ねない。"""
    from datetime import date, datetime

    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import HistoryEntry
    from app.usecases.i18n import t
    from app.usecases.planning.core.dates import JST
    from app.usecases.planning.run.engine import plan
    from app.usecases.planning.write.answer_text import plan_answer_text
    from tests.support.planning_fakes import fair, state

    data = get_planning_data()
    day = date(2026, 11, 1)
    st = state(day, start_time=540)
    st.focus = "ACT-0407"
    st.history = [
        HistoryEntry(seq=1, kind="named", target="ACT-0407", reason="text"),
        HistoryEntry(seq=2, kind="experience", target="unavailable", reason="ACT-0407"),
    ]
    p = plan(st, datetime(2026, 10, 30, 10, tzinfo=JST), fair(day), data=data, lang=lang)
    assert p.status == "ok"
    title = data.activities["ACT-0407"].name(lang)
    # 遊佐で組んだ日と同じく、除外の欄にも竜ヶ原湿原が入った形にする（欄は5件までなので組む地域で変わる）
    from app.schemas.plan import Excluded

    reason = p.excluded[0].reason.model_copy(
        update={
            "text": "この日は、体験の期間の外です" if lang == "ja" else "Outside its season",
            "rule_id": "PLAN-SEASON",
        }
    )
    p = p.model_copy(
        update={
            "excluded": [Excluded(activity_id="ACT-0407", title=title, reason=reason), *p.excluded[:4]],
            "named_exclusion_mentions": ["ACT-0407"],
        }
    )
    text = plan_answer_text(p, data=data, lang=lang)
    assert text.count(title) == 1, text
