"""季節・月の質問（「10月の見どころは？」）の答えの材料。LLM もモデルも使わない。"""
from __future__ import annotations

import json
from datetime import date, datetime

from app.catalog.activity_store import get_planning_data
from app.schemas.knowledge import SearchResult
from app.usecases.answer_cards import season_hint
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.tools import ToolContext, search_knowledge, use_tool_context
from tests.test_tools import FakeStore, hit

DEC17 = date(2026, 12, 17)
NOW = datetime(2026, 12, 17, 12, tzinfo=JST)
SUMMER_HIKE = "象潟口（鉾立）から鳥海山・新山 日帰り登山"  # 例年 7/1〜10/10
SALMON = "サケの遡上・採捕見学（月光川水系）"  # 10/1〜12/31


def _names(hint):
    return [row["name"] for row in hint["experiences"]]




def test_season_hint_lists_what_runs_in_the_asked_month_with_its_usual_period():
    data = get_planning_data()
    july = season_hint("7月の見どころは？", DEC17, data, "ja")
    assert SUMMER_HIKE in _names(july) and SALMON not in _names(july)
    row = next(r for r in july["experiences"] if r["name"] == SUMMER_HIKE)
    assert row["period"] == "7月1日〜10月10日"
    november = season_hint("11月の見どころは？", DEC17, data, "ja")
    assert SUMMER_HIKE not in _names(november) and SALMON in _names(november)


def test_season_hint_in_english_uses_english_names():
    data = get_planning_data()
    hint = season_hint("What can I do in July?", DEC17, data, "en")
    assert data.activities["ACT-0101"].name("en") in _names(hint)


def test_season_hint_is_only_for_questions_without_a_named_place_or_a_month():
    data = get_planning_data()
    assert season_hint("獅子ヶ鼻湿原の7月はどう？", DEC17, data, "ja") is None
    assert season_hint("今の時期の見どころは？", DEC17, data, "ja") is None
    assert season_hint("トイレはどこ？", DEC17, data, "ja") is None
    assert season_hint("7月の乗合タクシーの料金は？", DEC17, data, "ja") is None  # 何ができるかの問いではない


def test_search_knowledge_attaches_the_season_hint_once_per_turn():
    store = FakeStore(SearchResult(hits=[hit()]))
    ctx = ToolContext(store=store, plan_turn=PlanTurn(user_text="7月の見どころは？", now=NOW))
    with use_tool_context(ctx):
        first = json.loads(search_knowledge.invoke({"queries": ["7月の見どころ"]}))
        second = json.loads(search_knowledge.invoke({"queries": ["7月 高山植物"]}))
    assert SUMMER_HIKE in [r["name"] for r in first["season"]["experiences"]]
    assert "season" not in second




def test_season_hint_leaves_out_experiences_whose_period_is_only_last_years_dates():
    data = get_planning_data()
    march = season_hint("3月にできることはありますか", DEC17, data, "ja")
    # 2026年の日付だけの催し（中島台スノーハイク 2026-03-08）は、2027年3月の見どころではない
    assert "中島台スノーハイク（にかほ市観光協会）" not in _names(march)
    assert "鳥海高原矢島スキー場" in [r["name"] for r in march["experiences"]] or march["more"] > 0


def test_season_hint_for_a_season_word_lists_what_runs_then_without_last_seasons_events():
    data = get_planning_data()
    winter = season_hint("冬にできることは？", DEC17, data, "ja")
    names = _names(winter)
    assert "鳥海高原矢島スキー場" in names
    assert not {"深雪を楽しむ ほでわらミニハイク", "元滝伏流水スノートレック"} & set(names)  # 2026年1〜2月の催し
    assert SUMMER_HIKE in _names(season_hint("夏にしかできない体験は？", DEC17, data, "ja"))


def test_season_hint_states_the_asked_period_with_years_and_warns_about_past_dates():
    data = get_planning_data()
    winter = season_hint("冬にできることは？", DEC17, data, "ja")
    assert winter["when"] == "2026年12月17日〜2027年2月28日"
    assert "今日より前" in winter["note"] and "挙げない" in winter["note"]
    assert season_hint("10月の見どころは？", DEC17, data, "ja")["when"] == "2027年10月1日〜2027年10月31日"


def test_season_hint_shows_only_the_window_that_covers_the_asked_time():
    data = get_planning_data()
    ski = "鳥海高原矢島スキー場"
    for question in ("12月に行くなら何がおすすめ？", "3月にできることはありますか"):
        rows = [r for r in season_hint(question, DEC17, data, "ja")["experiences"] if r["name"] == ski]
        assert rows and "・" not in rows[0]["period"]  # 2シーズン分の窓を並べない
