"""英語のプラン：判定の文・確認先を lang="en" で英語にする（text_en・label_en）。英訳の無い規則は日本語のまま出て、空文字や "None" にならない。
lang="ja"（既定）の payload は golden で固定する"""

from __future__ import annotations

import dataclasses
import hashlib
import re
import sys
from datetime import date as Date
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from app.catalog.activity_store import get_planning_data
from app.usecases.answers import caveats
from app.usecases.answers.caveats import render_caveats, required_caveats
from app.usecases.planning.core.plan_context import Hit, PlanContext
from app.usecases.planning.read import date_proposals
from app.usecases.planning.run.engine import build_plan, plan
from app.usecases.planning.write import render, render_assumptions, render_notices
from tests.support.planning_fakes import NOW, fair, rain, state

D = get_planning_data()
OCT18 = Date(2026, 10, 18)
JA = re.compile(r"[ぁ-ゖァ-ヺ一-龯]")
DAY5_STATE = dict(start_time=13 * 60)  # 13時出発 → ACT-0205 が GATE-DAY-5 で入らない

# 日本語 payload（タイムライン・移動・昼食を含む）の sha256 先頭16字の期待値。停止の番号には昼食を含む
GOLDEN_PLAN = {
    (OCT18, "start_time", "fair"): "8944d7c52065c8c5",
    (OCT18, "start_time", "rain"): "02924e54bfcf1865",
    (Date(2027, 5, 15), "effort", "fair"): "b6270cc882dea916",
    (Date(2027, 5, 15), "effort", "rain"): "4550a283ea53ec4b",
    (Date(2027, 7, 24), "effort+car", "fair"): "507ab053a08992c2",
    (Date(2027, 7, 24), "effort+car", "rain"): "3c6b3e9d041444e3",
    (OCT18, "none", "fair"): "543bdab82fcb331d",
    (OCT18, "none", "rain"): "6830941edf07c23e",
}
# 価値の行・タグ・テーマを初期化した互換の射影
GOLDEN_PLAN_TASK2 = {
    (Date(2026, 10, 18), "start_time", "fair"): "1e0234e024ccc5ce",
    (Date(2026, 10, 18), "start_time", "rain"): "891e5338994f4589",
    (Date(2027, 5, 15), "effort", "fair"): "42718bf777af375e",
    (Date(2027, 5, 15), "effort", "rain"): "9bbc3a52b8fc848e",
    (Date(2027, 7, 24), "effort+car", "fair"): "a69710c5f32dee64",
    (Date(2027, 7, 24), "effort+car", "rain"): "d845c259b0bbc496",
    (Date(2026, 10, 18), "none", "fair"): "be98472552ed1023",
    (Date(2026, 10, 18), "none", "rain"): "e44cddd63ec92a91",
}
GOLDEN_PLAN_LEGACY = {
    (OCT18, "start_time", "fair"): "4dd7cb22e3ffcd91",
    (OCT18, "start_time", "rain"): "c01da6eafe651a92",
    (Date(2027, 5, 15), "effort", "fair"): "39286ff56e64e349",
    (Date(2027, 5, 15), "effort", "rain"): "c9cb14be20c3a605",
    (Date(2027, 7, 24), "effort+car", "fair"): "39de8d2817d2feb3",
    (Date(2027, 7, 24), "effort+car", "rain"): "d836c2d40860a520",
    (OCT18, "none", "fair"): "b7d0977331118cd8",
    (OCT18, "none", "rain"): "63a527beda7d60ba",
}
_COND = {
    "start_time": DAY5_STATE,
    "effort": dict(effort="normal"),
    "effort+car": dict(effort="hard", has_car=True),
    "none": {},
}
GOLDEN_CAVEATS_JA = "3bb8adb87e064e54"


def _hash(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def _all_notices(p):
    return [*(n for s in p.slots for n in (*s.notices, *s.access_notes)), *p.day_checks]


def _texts(p):
    out = []
    for n in _all_notices(p):
        out += [n.what, n.do, n.why] + ([n.link.label] if n.link else [])
    out += [e.reason.text for e in p.excluded]
    return out


@pytest.mark.parametrize("key", sorted(GOLDEN_PLAN, key=str))
def test_japanese_plan_is_byte_identical(key):
    day, cond, wname = key
    w = {"fair": fair, "rain": rain}[wname]
    p = plan(state(day, **_COND[cond]), NOW, w(day))
    fresh = p.model_copy(deep=True)
    p.weather.weather_code = None  # 天気アイコンの符号は golden の外
    assert p.edit_result is None and p.plan_state.edits == []
    assert p.plan_state.day.edit_area is None and p.plan_state.day.edit_protected is None
    assert not p.plan_state.day.lunch_packed and p.plan_state.day.lunch_search_extra == 0
    # decisions（どう組んだかの文）は別のテストで見る。ここは既存の項目が不変であることを固定する
    # 会話だけの項目を除いて、ゆとりのある日の payload を固定する
    assert (
        _hash(
            p.model_dump_json(
                exclude={
                    "proposal_no": True,
                    "proposal_note": True,
                    "undo_proposal_no": True,
                    "edit_result": True,
                    "addon_offer": True,
                    "question_candidates": True,
                    "decisions": True,
                    "sunset": True,
                    "departure": True,
                    "return_leg": True,
                    "travel_note": True,
                    "plan_state": {
                        "edits": True,
                        "intake": True,
                        "pending_date_choices": True,
                        "peak_first": True,
                        "avoid_previous": True,
                        "previous_activities": True,
                        "learned": True,
                        "origin": True,
                        "destination": True,
                        "day": {
                            "edit_area",
                            "edit_protected",
                            "lunch_packed",
                            "lunch_skip",
                            "lunch_search_extra",
                            "addon",
                            "include",
                            "evening_until",
                            "want_tags",
                        },
                    },
                    "first_ok": True,
                    "slots": {"__all__": {"after_sunset"}},
                    "question": {"lead": True, "candidate_id": True, "options": {"__all__": {"answer", "skip"}}},
                }
            )
        )
        == GOLDEN_PLAN[key]
    )
    # 任意の価値の出力を初期化した射影を固定する
    old = p.model_copy(deep=True)
    old.theme = None
    for slot in old.slots:
        slot.experience = slot.value_tags = None
    assert (
        _hash(
            old.model_dump_json(
                exclude={
                    "proposal_no": True,
                    "proposal_note": True,
                    "undo_proposal_no": True,
                    "edit_result": True,
                    "addon_offer": True,
                    "question_candidates": True,
                    "decisions": True,
                    "sunset": True,
                    "departure": True,
                    "return_leg": True,
                    "travel_note": True,
                    "plan_state": {
                        "edits": True,
                        "intake": True,
                        "pending_date_choices": True,
                        "peak_first": True,
                        "avoid_previous": True,
                        "previous_activities": True,
                        "learned": True,
                        "origin": True,
                        "destination": True,
                        "day": {
                            "edit_area",
                            "edit_protected",
                            "lunch_packed",
                            "lunch_skip",
                            "lunch_search_extra",
                            "addon",
                            "include",
                            "evening_until",
                            "want_tags",
                        },
                    },
                    "first_ok": True,
                    "slots": {"__all__": {"after_sunset"}},
                    "question": {"lead": True, "candidate_id": True, "options": {"__all__": {"answer", "skip"}}},
                }
            )
        )
        == GOLDEN_PLAN_TASK2[key]
    )
    # 任意の価値の項目も除いた射影を固定する
    assert (
        _hash(
            p.model_dump_json(
                exclude={
                    "proposal_no": True,
                    "proposal_note": True,
                    "undo_proposal_no": True,
                    "edit_result": True,
                    "addon_offer": True,
                    "question_candidates": True,
                    "decisions": True,
                    "sunset": True,
                    "departure": True,
                    "return_leg": True,
                    "travel_note": True,
                    "theme": True,
                    "plan_state": {
                        "edits": True,
                        "intake": True,
                        "pending_date_choices": True,
                        "peak_first": True,
                        "avoid_previous": True,
                        "previous_activities": True,
                        "learned": True,
                        "origin": True,
                        "destination": True,
                        "values": True,
                        "chosen_values": True,
                        "day": {
                            "edit_area",
                            "edit_protected",
                            "lunch_packed",
                            "lunch_skip",
                            "lunch_search_extra",
                            "addon",
                            "include",
                            "evening_until",
                            "want_tags",
                        },
                    },
                    "first_ok": True,
                    "slots": {"__all__": {"experience", "value_tags", "after_sunset"}},
                    "question": {
                        "max_choices": True,
                        "lead": True,
                        "candidate_id": True,
                        "options": {"__all__": {"answer", "skip", "value_id"}},
                    },
                }
            )
        )
        == GOLDEN_PLAN_LEGACY[key]
    )
    assert plan(state(day, **_COND[cond]), NOW, w(day), lang="ja") == fresh
    # 子どもの体験の本文とバイト単位で照合する（8件には重複した昼食文がない）
    import json

    narratives = json.loads((Path(__file__).parents[2] / "fixtures/first_narratives.json").read_text())
    assert plan_answer_text(p) == narratives[f"{day}/{cond}/{wname}"]


def test_japanese_caveats_are_unchanged():
    import tests.support.caveats_en_support as E
    import tests.support.caveats_support as J

    qs = [J.E02, J.E04, J.E06, J.S044, J.E03, J.E05, J.S046, E.S044, E.E02, E.E04, E.E06]
    out = "\n---\n".join(render_caveats(required_caveats(q, "", E.OCT, D)) for q in qs)
    assert _hash(out) == GOLDEN_CAVEATS_JA
    assert out == "\n---\n".join(render_caveats(required_caveats(q, "", E.OCT, D), lang="ja") for q in qs)


def test_rule_text_english_and_fallback():
    r = D.rules["GATE-DAY-5"]
    assert render_notices.rule_text(r, "ja") == (r.what, r.do, r.why)
    what, do, why = render_notices.rule_text(r, "en")
    assert what == r.text_en["what"] and "14:00" in what and "16:00" in what
    assert do == r.text_en["do"] == "Do not plan to enter in the afternoon."  # 指示は do だけにある
    assert why == r.text_en["why"]
    bare = dataclasses.replace(r, text_en=None)
    assert render_notices.rule_text(bare, "en") == (r.what, r.do, r.why)


def test_rule_text_always_keeps_do_and_does_not_repeat_it():
    # do は常に出す（空にしない）。指示が what に重ねて入っている規則は無い
    for r in D.rules.values():
        if not r.text_en:
            continue
        what, do, _ = render_notices.rule_text(r, "en")
        assert do == english_rule_text(r.text_en["do"]) and do.strip(), r.id
        assert do.rstrip(".") not in what, r.id


def test_same_japanese_merges_in_english_too():
    # SAFE-13 と GATE-FAC-4 は日本語が同じ → 英語でも同じ文にして merge_notices で1つにまとめる
    ctx = PlanContext.build(D, state(OCT18), NOW, fair(OCT18))
    ns = [render_notices.notice_of(Hit(D.rules[i]), ctx, None, "en") for i in ("SAFE-13", "GATE-FAC-4")]
    merged = render_notices.merge_notices(ns)
    assert len(merged) == 1 and {merged[0].rule_id, *merged[0].merged_rule_ids} == {"SAFE-13", "GATE-FAC-4"}


def test_day5_notice_is_english():
    ctx = PlanContext.build(D, state(OCT18, **DAY5_STATE), NOW, fair(OCT18))
    n = render_notices.notice_of(Hit(D.rules["GATE-DAY-5"]), ctx, None, "en")
    assert n.what.startswith("Entry to the Shishigahana Wetland") and "14:00" in n.what
    assert n.do == "Do not plan to enter in the afternoon." and n.why.startswith("The round trip")
    ja = render_notices.notice_of(Hit(D.rules["GATE-DAY-5"]), ctx, None)
    assert ja.what == D.rules["GATE-DAY-5"].what


def test_day5_excluded_reason_is_english_in_plan():
    p = plan(state(OCT18, **DAY5_STATE), NOW, fair(OCT18), lang="en")
    ex = {e.activity_id: e.reason for e in p.excluded}
    assert ex["ACT-0205"].rule_id == "GATE-DAY-5"
    t = ex["ACT-0205"].text
    assert t.startswith("Entry to the Shishigahana Wetland") and "The round trip" in t and not JA.search(t)


def test_english_plan_notices_and_links():
    p = plan(state(Date(2027, 5, 15), effort="normal"), NOW, fair(Date(2027, 5, 15)), lang="en")
    ns = _all_notices(p)
    bear = [n for n in ns if n.rule_id == "GATE-BEAR-2"]
    assert bear and bear[0].what.startswith("April to November")
    for n in ns:
        r = D.rules.get(n.rule_id)
        if r is not None and r.text_en:
            assert n.what in (render_notices.rule_text(r, "en")[0],) or JA.search(n.what), (
                n.rule_id
            )  # 動的な文は日本語のまま
        if n.link:
            l = D.links[next(k for k, v in D.links.items() if v["url"] == n.link.url)]
            assert n.link.label == l.get("label_en", l["label"])
    for t in _texts(p):
        assert t != "None"


def test_link_label_en():
    ctx = PlanContext.build(D, state(OCT18), NOW, fair(OCT18))
    n = render_notices.notice_of(Hit(D.rules["GATE-BEAR-2"]), ctx, None, "en")
    assert n.link and n.link.label == D.links["kumadas"]["label_en"]
    assert render_notices.notice_of(Hit(D.rules["GATE-BEAR-2"]), ctx, None).link.label == D.links["kumadas"]["label"]


def test_rule_without_english_stays_japanese(monkeypatch):
    r = D.rules["GATE-DAY-5"]
    monkeypatch.setitem(D.rules, "GATE-DAY-5", dataclasses.replace(r, text_en=None))
    ctx = PlanContext.build(D, state(OCT18, **DAY5_STATE), NOW, fair(OCT18))
    n = render_notices.notice_of(Hit(D.rules["GATE-DAY-5"]), ctx, None, "en")
    assert (n.what, n.do, n.why) == (r.what, r.do, r.why)
    assert all(x and x != "None" for x in (n.what, n.do, n.why))
    p = plan(state(OCT18, **DAY5_STATE), NOW, fair(OCT18), lang="en")
    t = {e.activity_id: e.reason.text for e in p.excluded}["ACT-0205"]
    assert t == f"{r.what}。{r.why}"


def test_dynamic_text_stays_japanese_but_not_empty():
    ctx = PlanContext.build(D, state(OCT18), NOW, fair(OCT18))
    r = D.rules["GATE-LEAD-2"]
    n = render_notices.notice_of(Hit(r, what="予約の受付は10/20からです"), ctx, None, "en")
    assert n.what == "予約の受付は10/20からです"
    assert n.do and n.do != "None"


@pytest.mark.asyncio
async def test_build_plan_passes_lang(monkeypatch):
    from app.usecases.planning.run import engine

    async def no_weather(settings=None):
        return fair(OCT18)

    monkeypatch.setattr(engine, "fetch_weather_context", no_weather)
    p = await build_plan(state(OCT18, **DAY5_STATE), now=NOW, lang="en")
    assert {e.activity_id: e.reason.text for e in p.excluded}["ACT-0205"].startswith("Entry to")


def test_en_leads_table_is_gone():
    assert not hasattr(caveats, "EN_LEADS")


def test_english_caveat_uses_text_en_and_label_en():
    import tests.support.caveats_en_support as E

    cs = required_caveats(E.E06, "", E.OCT, D)
    out = render_caveats(cs, lang="en").splitlines()
    for c, line in zip(cs, out):
        en = D.rules[c.rule_id].text_en
        what, do, _ = render_notices.rule_text(D.rules[c.rule_id], "en")
        assert line.startswith(f"Caution: {what} {do}")
        assert "(Japanese:" not in line
        assert not __import__("re").search(r"[ぁ-ゖァ-ヺ一-龯]", line)
    assert out[1].endswith(f"(Check: {D.links['kumadas']['label_en']} https://kumadas.net/)")


def test_english_caveat_without_text_en_is_japanese(monkeypatch):
    import tests.support.caveats_en_support as E

    r = D.rules["GATE-DAY-5"]
    monkeypatch.setitem(D.rules, "GATE-DAY-5", dataclasses.replace(r, text_en=None))
    cs = required_caveats(E.E06, "", E.OCT, D)
    line = render_caveats(cs, lang="en").splitlines()[0]
    assert line == f"Caution: {cs[0].ja_text()}"


@pytest.mark.parametrize("day", [OCT18, Date(2027, 5, 15), Date(2027, 7, 24)])
def test_english_plan_keeps_required_notices(day):
    from app.usecases.planning.core.verify import verify_payload

    for effort in ("easy", "normal", "hard"):
        st = state(day, effort=effort)
        p = plan(st, NOW, fair(day), lang="en")
        ctx = PlanContext.build(D, p.plan_state, NOW, fair(day))
        assert verify_payload(p, ctx) == []
        assert all(t != "None" for t in _texts(p))
        assert [s.activity_id for s in p.slots] == [s.activity_id for s in plan(st, NOW, fair(day)).slots]


# 体験名・場所名・気象庁の天気の文はデータのまま（日本語）。それ以外の枠組みの文は英語


from datetime import datetime

from app.schemas.plan import Area, PlanAction, PlanPayload, PlanState
from app.usecases.i18n import english_rule_text
from app.usecases.i18n import t as tr
from app.usecases.planning.core.dates import JST
from app.usecases.planning.write.answer_text import plan_answer_text

_QUOTED = re.compile(r'"[^"]*"|「[^」]*」')


def _no_ja(s: str) -> bool:
    return not JA.search(_QUOTED.sub("", s))


def _titles(p) -> set[str]:
    return {s.title for s in p.slots if s.activity_id} | {e.title for e in p.excluded}


def _strip_titles(s: str, p) -> str:
    for title in sorted(_titles(p), key=len, reverse=True):
        s = s.replace(title, "")
    return s


def test_english_assumptions_chips_notes_and_reasons():
    day = Date(2027, 5, 15)
    p = plan(state(day, effort="normal", has_car=True), NOW, fair(day), lang="en")
    by = {a.key: a for a in p.assumptions}
    assert by["visit_date"].label == "Date" and by["visit_date"].value_label == "Sat, May 15"
    assert by["party_size"].label == "People" and by["youngest"].label == "Group"
    assert by["has_car"].label == "Car" and by["has_car"].value_label == "With car"
    assert by["effort"].label == "Fitness" and by["effort"].value_label.startswith("Normal (")
    assert by["interest"].label == "Interests" and by["start_time"].label == "Start"
    assert by["end_time"].label == "End" and by["end_time"].value_label.startswith("until ")
    assert by["weather"].label == "Weather"
    for a in p.assumptions:
        if a.key != "weather":  # 天気の文は気象庁の日本語（データ）
            assert _no_ja(a.label) and _no_ja(a.value_label), a.key
            assert all(_no_ja(o.label) for o in a.options), a.key
    assert p.chips and all(_no_ja(c.label) for c in p.chips)
    assert all(_no_ja(n) for n in p.notes)
    assert p.travel_note and _no_ja(p.travel_note)
    assert "Travel times are estimates" in p.travel_note
    for s in p.slots:
        assert s.reason is None or _no_ja(s.reason.text), s.reason
        assert _no_ja(s.title) or s.activity_id, s.title  # 昼食・自由時間の枠の見出し
        if s.activity_id:
            assert _no_ja(s.duration_label or "") and _no_ja(s.interest_label or "")
    assert p.area and _no_ja(p.area.name)


def test_english_reason_texts():
    assert tr("reason.season", "en", season="autumn leaves") == "In season now (autumn leaves)"
    p = plan(state(OCT18), NOW, fair(OCT18), lang="en")
    codes = {s.reason.code: s.reason.text for s in p.slots if s.reason}
    assert codes and all(_no_ja(x) for x in codes.values())


def test_english_date_chips_are_weekday_and_md():
    chips = render_assumptions.date_chips(OCT18, lang="en")
    assert [c.label for c in chips] == ["Today 10/18", "Tomorrow 10/19", "Sat 10/24", "Sun 10/25"]
    assert [c.label for c in render_assumptions.date_chips(OCT18)] == [
        "今日（10/18）",
        "明日（10/19）",
        "今度の土曜（10/24）",
        "今度の日曜（10/25）",
    ]


def test_english_period_chips():
    from app.usecases.planning.core.dates import find_period

    period = find_period("1月中旬", OCT18)
    labels = [c.label for c in date_proposals.period_date_chips(period, OCT18, lang="en")]
    assert labels and all(re.fullmatch(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) 1/\d+( \(holiday\))?", x) for x in labels)
    assert all("（" in c.label for c in date_proposals.period_date_chips(period, OCT18))


def test_english_time_chips():
    assert [c.label for c in render_assumptions.time_chips(False, "en")] == [
        "From 9 am",
        "From 1 pm",
        "From 2 pm",
        "From 3 pm",
    ]
    assert [c.label for c in render_assumptions.time_chips(True, "en")][0] == "Now"
    assert [c.label for c in render_assumptions.time_chips(True)] == ["今から", "午後から", "14時", "15時"]


def test_english_change_note_after_chip():
    day = Date(2027, 5, 15)
    st = state(day, effort="normal", has_car=True)
    p = plan(st, NOW, fair(day), PlanAction(kind="chip", chip_id="easier"), lang="en")
    assert p.change_note.startswith('Activity level set to "Easy"')
    assert _no_ja(_strip_titles(p.change_note, p))
    ja = plan(st, NOW, fair(day), PlanAction(kind="chip", chip_id="easier"))
    assert ja.change_note.startswith("体力の目安を「らく」にしました")


def test_english_change_note_for_date_and_time():
    st = state(OCT18)
    st.pinned = {"morning": "ACT-0205"}
    p = plan(
        st,
        NOW,
        fair(Date(2026, 10, 25)),
        PlanAction(kind="set_condition", key="visit_date", value="2026-10-25"),
        lang="en",
    )
    assert p.change_note.startswith("Date set to Sun, Oct 25. Pins removed")
    p = plan(
        state(OCT18), NOW, fair(OCT18), PlanAction(kind="set_condition", key="start_time", value="14:00"), lang="en"
    )
    assert p.change_note.startswith("Departure set to 14:00")


def test_english_action_errors():
    from app.usecases.planning.apply.preferences import ActionError

    with pytest.raises(ActionError, match="Start is too late"):
        plan(
            state(OCT18), NOW, fair(OCT18), PlanAction(kind="set_condition", key="start_time", value="16:50"), lang="en"
        )
    with pytest.raises(ActionError, match="出発が遅すぎます"):
        plan(state(OCT18), NOW, fair(OCT18), PlanAction(kind="set_condition", key="start_time", value="16:50"))
    with pytest.raises(ActionError, match="Invalid time"):
        plan(state(OCT18), NOW, fair(OCT18), PlanAction(kind="set_condition", key="end_time", value="xx"), lang="en")


def test_english_dismissed_items_and_restore():
    day = Date(2027, 5, 15)
    st = state(day, effort="normal")
    p = plan(st, NOW, fair(day), lang="en")
    aid = next(s.activity_id for s in p.slots if s.activity_id)
    p = plan(p.plan_state, NOW, fair(day), PlanAction(kind="remove", activity_id=aid, reason="too_hard"), lang="en")
    from app.usecases.planning.apply.restore import attach_dismissed

    attach_dismissed(p, D, "en")
    assert p.dismissed_items[0].reason_label == "Too hard"
    p2 = plan(p.plan_state, NOW, fair(day), PlanAction(kind="restore", activity_id=aid), lang="en")
    assert p2.change_note.startswith("Put ")


def _need_time():
    return plan(state(Date(2026, 10, 12)), NOW, fair(Date(2026, 10, 12)), lang="en")


def test_plan_answer_text_english_ok():
    day = Date(2027, 5, 15)
    p = plan(state(day, effort="normal", has_car=True), NOW, fair(day), lang="en")
    text = plan_answer_text(p, "", D, lang="en")
    assert p.theme and text.startswith(p.theme.text + ". ")
    assert text.removeprefix(p.theme.text + ". ").startswith("For Sat, May 15, I planned 3 experiences in ")
    assert not text.endswith("See the cards for cautions.")
    assert _no_ja(_strip_titles(text, p)), text
    ja = plan(state(day, effort="normal", has_car=True), NOW, fair(day))
    assert plan_answer_text(ja, "", D).removeprefix(ja.theme.text + "。").startswith("5月15日（土）、")


def test_plan_answer_text_english_need_date_time_day_over():
    p = plan(state(None), NOW, fair(OCT18), lang="en")
    assert p.status == "need_date" and p.notes == ["Please tell me the date you want to go"]
    text = plan_answer_text(p, "", D, lang="en")
    assert text.startswith("When would you like to go?") and _no_ja(text)

    p = _need_time()
    assert p.status == "need_time"
    text = plan_answer_text(p, "", D, lang="en")
    assert text == "What time will you set off?"

    late = datetime(2026, 10, 11, 16, 30, tzinfo=JST)
    p = plan(state(Date(2026, 10, 11)), late, fair(Date(2026, 10, 11), now=late), lang="en")
    assert p.status == "day_over"
    assert plan_answer_text(p, "", D, lang="en").startswith("It is already too late to plan today")
    assert p.date_chips and all(_no_ja(c.label) for c in p.date_chips)

    p = plan(state(Date(2026, 10, 13), start_time=16 * 60 + 30), NOW, fair(Date(2026, 10, 13)), lang="en")
    assert p.status == "day_over"
    assert plan_answer_text(p, "", D, lang="en").startswith("A plan cannot be made from that start time")
    from app.usecases.planning.read.date_proposals import day_over_is_today

    assert not day_over_is_today(p)


def test_new_conversation_text_english():
    from app.usecases.planning.write.answer_text import new_conversation_text

    p = PlanPayload(status="ok", plan_state=PlanState(), date=OCT18, suggest_new_conversation=True)
    assert new_conversation_text(p, "en").startswith("I kept the plan for Sun, Oct 18 on screen as is.")
    assert new_conversation_text(p) == (
        "画面の10月18日（日）のプランはそのままにしています。"
        "別の日の相談は新しい相談として始めると、前の予定と混ざりません。"
    )


def test_late_start_warning_english():
    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import PlanDayArgs

    out = apply_args(PlanDayArgs(start_text="18時"), state(OCT18), "18時から", OCT18, D, lang="en")
    assert out.warnings and out.warnings[0].startswith("A start at 18:00")


@pytest.mark.asyncio
async def test_route_errors_english_by_code():
    from app.core.settings import Settings
    from app.usecases.geo import route_legs

    s = Settings(osrm_base_url="http://osrm:5000", osrm_timeout_s=1.0, osrm_enabled=False)
    p = PlanPayload(status="ok", plan_state=PlanState())
    out = await route_legs.build_route(p, None, s, lang="en")
    assert out.error_code == "disabled" and out.error == "Route search is not available"
    out = await route_legs.build_route(p, None, s)
    assert out.error == "ルート検索は使えません"
    for code in ("origin_far", "stop_far", "partial", "failed", "disabled", "unroutable"):
        assert _no_ja(route_legs.route_error(code, "en")) and JA.search(route_legs.route_error(code))


def test_saved_title_english():
    assert tr("slot.lunch", "en") == "Lunch"
    from app.usecases.records.saved_plans import slots_summary, title_of

    p = PlanPayload(status="ok", plan_state=PlanState(), date=OCT18, area=Area(id="yuza", name="遊佐（吹浦・丸池様）"))
    assert title_of(p) == "10/18（日） 遊佐（吹浦・丸池様）"
    assert title_of(p, "en") == "Sun, Oct 18 · Yuza (Fukura & Maruike-sama)"
    day = Date(2027, 5, 15)
    pe = plan(state(day, effort="normal"), NOW, fair(day), lang="en")
    assert all(x.split(" ")[0] in ("Morning", "Lunch", "Afternoon") for x in slots_summary(pe.model_dump(), "en"))


def test_plan_note_text_english():
    from app.usecases.records.plan_action import plan_note_text

    assert plan_note_text("Start set to 14:00", "en") == "(Plan updated: Start set to 14:00)"
    assert plan_note_text("出発を14:00にしました") == "（プランを更新しました：出発を14:00にしました）"


def test_placeless_clarification_from_dictionary():
    from app.usecases.answers.facility_questions import PlacelessHint

    assert tr("clarify.from_plan", "en") == "If you mean another place, please tell me its name."
    assert tr("clarify.from_plan") == "ほかの場所のことでしたら、場所の名前を教えてください。"


def test_chat_fallbacks_from_dictionary():
    from app.usecases import chat_turn
    from app.usecases.chat_turn import sse_events as events

    assert tr("answer.no_grounded") == events.NO_GROUNDED_ANSWER
    assert tr("answer.no_grounded", "en") == events.NO_GROUNDED_ANSWER_EN
    assert tr("answer.empty", "en") == events.EMPTY_ANSWER_EN


# 判定が組み立てた理由も英語にする（10/24 × 3条件 × 晴れ・雨）

OCT24 = Date(2026, 10, 24)


@pytest.mark.parametrize("kw", [{}, {"effort": "easy", "party_size": 2}, {"has_car": False}], ids=str)
@pytest.mark.parametrize("wname", ["fair", "rain"])
def test_excluded_reasons_and_answer_have_no_japanese(kw, wname):
    w = {"fair": fair, "rain": rain}[wname]
    p = plan(state(OCT24, **kw), NOW, w(OCT24), lang="en")
    for e in p.excluded:
        assert not JA.search(e.reason.text), (e.activity_id, e.reason.text)
    assert _no_ja(_strip_titles(plan_answer_text(p, "", D, lang="en"), p))


def test_dynamic_why_keys_round_trip_in_japanese():
    from datetime import datetime as DT

    from app.usecases.planning.core.plan_context import Hit as H

    r = D.rules["GATE-LEAD-1"]
    dl = DT(2026, 10, 10, 23, 59)
    h = H(r, block=True, why=f"{r.why}（締切 10月10日）", why_key="why.deadline", why_args=(("d", ("dt", dl)),))
    assert render_notices.why_text(h) == h.why
    en = render_notices.why_text(h, "en")
    assert en.startswith(r.text_en["why"]) and en.endswith("(Deadline: 10/10.)")
    h = H(
        D.rules["PLAN-HOURS-TIME"]
        if "PLAN-HOURS-TIME" in D.rules
        else __import__("app.usecases.planning.core.templates", fromlist=["T"]).T["PLAN-HOURS-TIME"],
        block=True,
        why="営業時間は9:00〜16:00、10:00〜15:00です",
        why_key="why.hours",
        why_args=(("hrs", ("hours", (("9:00", "16:00"), ("10:00", "15:00")))),),
    )
    assert render_notices.why_text(h) == h.why
    assert render_notices.why_text(h, "en") == "Opening hours: 9:00–16:00, 10:00–15:00."


def test_effort_exclusion_reason_is_english():
    p = plan(state(OCT24, effort="easy"), NOW, fair(OCT24), lang="en")
    texts = [e.reason.text for e in p.excluded if e.reason.rule_id == "PLAN-EFFORT"]
    assert all('Your current level is "Easy".' in x for x in texts)


def test_not_found_prefix_matches_the_dictionary():

    assert tr("note.none_found", "en").startswith(NOT_FOUND_EN)
    assert tr("note.none_in_areas", "en", names="X").startswith(NOT_FOUND_EN)


def test_closed_and_season_texts_have_english_versions():
    # 休業日・曜日・境目の文は辞書から作る：日本語は gates の文と同じ、英語に日本語が残らない
    from datetime import timedelta

    from app.usecases.i18n import arg_text, msg_text
    from app.usecases.planning.core import gates

    seen = 0
    for i in range(0, 366, 3):
        d = Date(2026, 1, 1) + timedelta(days=i)
        for a in D.activities.values():
            m = gates.closed_msg(a, d)
            if m:
                seen += 1
                assert arg_text(m) == gates.closed_text(a, d) and not JA.search(arg_text(m, "en"))
            for msg in (gates.season_out_msg(a, d), gates.season_check_msg(a, d)[1]):
                if msg:
                    assert not JA.search(msg_text(*msg, lang="en")), msg
    assert seen


# 天気の語の英訳と、残っていた判定の文の key

from app.usecases.i18n import weather_text
from app.usecases.planning.core import gates as G
from app.usecases.planning.write.answer_text import NOT_FOUND_EN


@pytest.mark.parametrize(
    "ja,en",
    [
        ("晴れ", "Sunny"),
        ("くもり", "Cloudy"),
        ("曇り", "Cloudy"),
        ("雨", "Rain"),
        ("雪", "Snow"),
        ("晴れ時々くもり", "Sunny, occasionally cloudy"),
        ("くもり一時雨", "Cloudy with brief rain"),
        ("晴れ後くもり", "Sunny, later cloudy"),
        ("くもりのち雨", "Cloudy, later rain"),
        ("晴れ後時々くもり", "Sunny, later occasionally cloudy"),
        ("雨時々止む", "Rain, occasionally stopping"),
        ("大雨", "Heavy rain"),
        ("晴れ午後くもり", "Sunny, cloudy in the afternoon"),  # 「午後」を「後」で切らない
        ("晴れ夜くもり", "Sunny, cloudy at night"),
        ("くもり夕方から雨", "Cloudy, rain from the evening"),
        ("雨で雷を伴う", "Rain with thunder"),
        ("晴れ所により霧", "Sunny, fog in places"),
        (
            "くもり昼過ぎまで雨",
            "Cloudy, with some changes",
        ),  # 表に無い語（まで）が残る文は、先頭の語だけ英語にして変化があると言う（半端に訳さない）
        ("不明", "不明"),
    ],
)
def test_weather_words_map_to_english(ja, en):
    assert weather_text(ja, "en") == en
    assert weather_text(ja, "ja") == ja == weather_text(ja)


def test_weather_assumption_value_is_english():
    by = {a.key: a for a in plan(state(OCT18), NOW, fair(OCT18), lang="en").assumptions}
    assert by["weather"].value_label == "Sunny (rain 10%)"
    by = {a.key: a for a in plan(state(OCT18), NOW, rain(OCT18), lang="en").assumptions}
    assert by["weather"].value_label.startswith("Rain (rain 80%)")
    by = {a.key: a for a in plan(state(OCT18), NOW, fair(OCT18)).assumptions}
    assert by["weather"].value_label == "晴れ（降水確率10%）"


KEYED_T4 = {
    "PLAN-ACCESS",
    "PLAN-TAXI",
    "PLAN-ACCESS-DAYS",
    "GATE-BEAR-3",
    "PLAN-HOURS-UNPARSED",
    "GATE-LEAD-2",
    "GATE-DAY-1",
    "GATE-WX-7",
}
# 秋田県のクマ出没警報（今のデータは終了済み）を発令中にした材料
BEAR_WARNING = {
    "id": "NTC-T4",
    "site_ids": ["*"],
    "type": "bear_warning",
    "status": "active",
    "title": "ツキノワグマ出没警報（秋田県全域）",
    "issuer": "秋田県",
    "period": {"start": "2026-10-01", "end": "2026-10-31"},
}


def _t4_contexts():
    data = dataclasses.replace(D, notices=[*D.notices, BEAR_WARNING])
    for day, temp in (
        (OCT18, 20.0),
        (Date(2027, 5, 15), 20.0),
        (Date(2027, 7, 24), 36.0),
        (Date(2027, 8, 7), 33.0),
        (Date(2026, 12, 5), 5.0),
    ):
        for kw in ({"has_car": False}, {"has_car": False, "start_time": 13 * 60}, {"has_car": True}):
            yield PlanContext.build(data, state(day, **kw), NOW, fair(day, temp=temp))
    # 予約の受付がまだ始まっていない体験（今のデータで受付開始日のある3件は宿泊・期間外で外れる）：
    # 10月18日に入る体験の1つに、受付開始 10月15日10時 を足した材料
    ctx = PlanContext.build(data, state(OCT18, has_car=True), NOW, fair(OCT18))
    act = next(
        a
        for a in data.activities.values()
        if G.evaluate(a, ctx, rain_mode=False).block is None and not (a.raw.get("booking") or {}).get("required")
    )
    raw = {**act.raw, "booking": {**(act.raw.get("booking") or {}), "opens_at": "2026-10-15T10:00"}}
    acts = {**data.activities, act.id: dataclasses.replace(act, raw=raw)}
    yield PlanContext.build(dataclasses.replace(data, activities=acts), state(OCT18, has_car=True), NOW, fair(OCT18))


def _t4_hits(ctx):
    for a in ctx.data.activities.values():
        ev = G.evaluate(a, ctx, rain_mode=False)
        hs = [*ev.notices, *ev.access, *(h for v in ev.placements.values() for h in v)]
        if ev.block is not None:
            hs.append(ev.block)
        for h in hs:
            yield a, h


def test_newly_keyed_reasons_round_trip_in_japanese_and_are_english():
    """8つの判定の文（PLAN-ACCESS ほか）は key を持ち、日本語は gates の文と同じ、英語は英語の文（データは引用）。"""
    seen = set()
    for ctx in _t4_contexts():
        for a, h in _t4_hits(ctx):
            rid = h.rule.id
            if rid not in KEYED_T4:
                continue
            seen.add(rid)
            assert h.what is None or h.what_key, (rid, h.what)
            assert h.do is None or h.do_key, (rid, h.do)
            assert h.why is None or h.why == "" or h.why_key, (rid, h.why)
            assert (
                render_notices.what_text(h) == h.what
                and render_notices.do_text(h) == h.do
                and render_notices.why_text(h) == h.why
            )
            n = render_notices.notice_of(h, ctx, a, "en")
            for s in (n.what, n.do, n.why):
                for part in render_notices.rule_text(h.rule, "en"):  # 規則の英訳の地名の注記「(秋田県)」
                    s = (s or "").replace(part, "")
                assert _no_ja(s), (rid, s)
    assert seen == KEYED_T4


def test_keyed_access_texts_in_english():
    svc = next(s for s in D.services if s["id"] == "SVC-0002")
    act = next(iter(D.activities.values()))
    h = G._svc_hit(svc, act, "")
    published = "The published information is only available in Japanese. Please check the official page."
    assert render_notices.what_text(h, "en") == published
    assert render_notices.do_text(h, "en") == "Book by 17:00, 1 day(s) before. Phone 0184-43-2033. " + published
    assert render_notices.why_text(h, "en") == published
    for service_id, site_id in [("SVC-0010", "SITE-0054"), ("SVC-0009", "SITE-0055"), ("SVC-0009", "SITE-0040")]:
        service = next(s for s in D.services if s["id"] == service_id)
        hit = G._svc_hit(service, act, site_id)
        assert render_notices.what_text(hit, "en") == published
        assert JA.search(render_notices.what_text(hit, "ja"))


def test_taxi_hit_without_fares_uses_the_rule_why():
    """PLAN-TAXI：タクシーの運賃の参考が無い体験は why を持たず、render が規則の why を lang で出す。"""
    act = next(
        a
        for a in D.activities.values()
        if not any("タクシー" in c.get("label", "") for c in a.raw.get("additional_costs") or [])
    )
    ctx = PlanContext.build(D, state(OCT18, has_car=False), NOW, fair(OCT18))
    taxis = [s for s in D.services if s["mode"] == "taxi"]
    h = G._taxi_hit(act, ctx, taxis)
    assert h.rule.id == "PLAN-TAXI"
    assert h.why is None and h.why_key is None and h.why_args == ()
    assert render_notices.notice_of(h, ctx, act, "en").why == "Shared transport to this place could not be confirmed."
    assert render_notices.notice_of(h, ctx, act).why == "乗合交通で行けることを確認できない場所のためです"
    assert h.do_key == "do.taxi" and render_notices.do_text(h, "en").startswith("Check the pickup time and fare")


def test_heat_danger_text_dictionary_matches_the_data():
    from app.usecases.i18n import t as _t

    dt = D.rules["GATE-WX-7"].params["danger_text"]
    for k in ("what", "do", "why"):
        assert _t(f"heat.danger_{k}") == dt[k]


# 英語のプランに、引用符の外の日本語が残らない
# 不変条件の格子（test_planning_invariants）の見本：12日 × 晴れ・雨 × 3条件。利用者に見せる文を全部集め、
# 引用符の中（データの原文）とデータの名前（体験名・場所名）を除いて、日本語の字が残らないことを見る

SWEEP_DAYS = [Date(2026, 10, 12) + timedelta(days=30 * i + 5) for i in range(12)]
SWEEP_STATES = {
    "default": {},
    "wheelchair_solo": {"party_size": 1, "wheelchair": True, "effort": "easy"},
    "kids_nocar": {"party_size": 3, "youngest": "elementary_low", "has_car": False, "effort": "hard"},
}
_JA_CHAR = re.compile(r"[ぁ-ゖァ-ヺ一-龯々]")


def _data_names(p) -> list[str]:
    names = set(_titles(p))
    names |= {a.title for e in p.excluded for a in e.alternatives}
    names |= {s.point.label for s in p.slots if s.point}
    names |= {d.title for d in p.dismissed_items}
    if p.weather.text:
        names.add(p.weather.text)  # 気象庁の天気の文（データ。英語にできない語は日本語のまま）
    return sorted((n for n in names if n), key=len, reverse=True)


def _user_strings(p) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for n in _all_notices(p):
        out += [(f"notice:{n.rule_id}", x) for x in (n.what, n.do, n.why)]
    out += [(f"excluded:{e.activity_id}", e.reason.text) for e in p.excluded]
    out += [(f"alt:{a.activity_id}", a.note or "") for e in p.excluded for a in e.alternatives]
    out += [("note", x) for x in p.notes]
    for a in p.assumptions:
        out += [(f"assumption:{a.key}", a.label), (f"assumption:{a.key}", a.value_label)]
        out += [(f"option:{a.key}", o.label) for o in a.options]
    out += [("chip", c.label) for c in (*p.chips, *p.date_chips, *p.time_chips)]
    for s in p.slots:
        out += [
            (f"slot:{s.no}", x or "")
            for x in (
                s.duration_label,
                s.interest_label,
                s.free_note,
                s.reason.text if s.reason else None,
                s.tozan.note if s.tozan else None,
            )
        ]
        if not s.activity_id:
            out.append((f"slot:{s.no}", s.title))
    out += [("dismissed", d.reason_label) for d in p.dismissed_items]
    out.append(("change_note", p.change_note or ""))
    out.append(("answer", plan_answer_text(p, "", D, lang="en")))
    return out


def _japanese_leftovers(p) -> list[tuple[str, str]]:
    names = _data_names(p)
    hits = []
    for where, s in _user_strings(p):
        rest = _QUOTED.sub("", s or "")
        rest = re.sub(r"“[^”]*”", "", rest)
        # 英訳の規則の文が固有名詞のあとに添える原文の読み "Ninotaki Gorge (二ノ滝渓谷)"（text_en の約束）
        rest = re.sub(r"\([^)]*[ぁ-ゖァ-ヺ一-龯々][^)]*\)", "", rest)
        for n in names:
            rest = rest.replace(n, "")
        if _JA_CHAR.search(rest):
            hits.append((where, s))
    return hits


def test_english_plans_have_no_japanese_outside_quotes():
    hits = []
    for day in SWEEP_DAYS:
        for wname, w in (("fair", fair), ("rain", rain)):
            for sname, kw in SWEEP_STATES.items():
                p = plan(state(day, **kw), NOW, w(day), lang="en")
                hits += [(day.isoformat(), wname, sname, *h) for h in _japanese_leftovers(p)]
    assert not hits, f"{len(hits)} 件。例: {hits[:5]}"
