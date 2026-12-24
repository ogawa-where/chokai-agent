"""LLM の文章の照合（21編 §7.4）。"""
from __future__ import annotations

from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.usecases.answer_check import check_answer, fallback_text
from app.usecases.planning.run.engine import plan
from tests.planning_fakes import NOW, fair, state

DAY = date(2026, 10, 18)  # 日曜


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


@pytest.fixture(scope="module")
def payload(data):
    p = plan(state(DAY), NOW, fair(DAY), data=data)
    assert p.status == "ok" and p.slots
    return p


def first_title(payload) -> str:
    return next(s.title for s in payload.slots if s.activity_id)


def outside_title(data, payload) -> str:
    text = payload.model_dump_json()
    return next(a.title for a in data.activities.values() if a.title not in text)


def test_good_answer_passes(data, payload):
    text = (f"10月18日（日）は「{first_title(payload)}」を中心に組みました。"
            "9時から始めます。カードの注意をご確認ください。")
    res = check_answer(text, payload, data=data, user_text="来週の日曜")
    assert res.ok, res.violations


def test_name_not_in_the_plan_is_a_violation(data, payload):
    name = outside_title(data, payload)
    res = check_answer(f"{name}もおすすめです。", payload, data=data)
    assert "name" in res.kinds


def test_name_mentioned_by_the_user_is_allowed(data, payload):
    res = check_answer("鳥海湖への登山は今回は入れていません。", payload, data=data,
                       user_text="象潟口（鉾立）から御浜・鳥海湖 往復はできる？")
    assert "name" not in res.kinds


def test_numbers_must_come_from_the_plan_or_tools(data, payload):
    res = check_answer("入場料は1500円です。", payload, data=data)
    assert ("number", "1500円") in res.violations
    res = check_answer("入場料は1,500円です。", payload, data=data, tool_texts=['{"line": "料金 1,500円"}'])
    assert "number" not in res.kinds


def test_weekday_must_match_the_calendar(data, payload):
    assert "weekday" in check_answer("10月18日（土）に組みました。", payload, data=data).kinds
    assert "weekday" in check_answer("土曜日のプランです。", payload, data=data).kinds
    assert check_answer("日曜日のプランです。", payload, data=data).ok


def test_unknown_url_is_a_violation(data, payload):
    res = check_answer("詳しくは https://example.com/chokai をご覧ください。", payload, data=data)
    assert "url" in res.kinds
    known = next(iter(data.links.values()))["url"]
    assert "url" not in check_answer(f"詳しくは {known} をご覧ください。", payload, data=data).kinds


def test_forbidden_phrases(data, payload):
    res = check_answer("子どもでも安全です。", payload, data=data)
    assert ("forbidden", "安全です") in res.violations


def test_fallback_texts(payload):
    text = fallback_text(payload)
    assert text.startswith("10月18日（日）、") and "つの体験を組みました" in text
    need = payload.model_copy(update={"status": "need_date", "date": None, "slots": []})
    assert "いつ行きますか？ 下のカレンダーで選ぶか、「25日」のように教えてください。" in fallback_text(need)


# --- ライブ試験で見逃した書き方 ---------------------------------------------------


@pytest.mark.parametrize("text,kind", [
    ("条件を変えて、もう一度 `plan_day` を呼び直します。", "tool_name"),
    ("条件を変えて、もう一度 `plan_day` を呼び直します。", "markup"),
    ("条件を変えて、もう一度 `plan_day` を呼び直します。", "promise"),
    ("search_knowledge で調べた結果です。", "tool_name"),
    ("少々お待ちください。", "promise"),
    ("改めて検索してお伝えします。", "promise"),
    ("車椅子でも行けるコースです。", "access_claim"),
    ("車いす対応の木道です。", "access_claim"),
    ("車椅子で回せる範囲に絞っています。", "access_claim"),  # ライブ試験の実例
    ("犬も一緒に入れます。", "access_claim"),
    ("ペット連れでも大丈夫な場所です。", "access_claim"),
])
def test_tool_names_promises_and_access_claims_are_violations(data, payload, text, kind):
    assert kind in check_answer(text, payload, data=data).kinds


def test_past_tense_rebuild_is_not_a_promise(data, payload):
    res = check_answer(f"車なしで組み直しました。「{first_title(payload)}」がおすすめです。", payload, data=data)
    assert "promise" not in res.kinds and "access_claim" not in res.kinds


def test_access_claim_sentence_level(data, payload):
    """型に当たらない可否の言い切り（ライブ試験ですり抜けた文）も止める。否定の文は止めない。"""
    bad = "明日は、車椅子の母と一緒でも無理なく過ごせるプランです。"
    assert "access_claim" in check_answer(bad, payload, data=data).kinds
    ok = "犬を連れての散策は、ペット同伴禁止のため組めませんでした。"
    assert "access_claim" not in check_answer(ok, payload, data=data).kinds
