"""場所の書かれていない設備・きまりの質問（usecases/placeless.py と chat_turn の配線）。

評価 S017「トイレはどこにありますか」・S001「犬を連れて入れますか」で公園全体の一般論を返した件。
"""
from __future__ import annotations

from datetime import date

import pytest

from app.catalog.activity_store import get_planning_data
from app.schemas.knowledge import SearchResult
from app.usecases.placeless import (
    PlacelessHint,
    asks_back,
    candidate_places,
    is_placeless_question,
    placeless_hint,
    plan_places,
    topic_of,
)
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from tests.chat_fakes import ScriptedChatModel, collect, only
from tests.planning_fakes import NOW, fair, state
from tests.test_tools import FakeStore, hit

DAY = date(2026, 10, 18)


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


@pytest.mark.parametrize("text", [
    "トイレはどこにありますか", "犬を連れて入れますか", "駐車場はありますか？", "ここのトイレはどこ？",
    "開館時間は何時から？", "鳥海国定公園に犬を連れて入れますか",
])
def test_placeless_questions_are_detected(data, text):
    assert is_placeless_question(text, [], data) is not None


@pytest.mark.parametrize("text", [
    "獅子ヶ鼻湿原のトイレはどこ？",        # 既知の場所
    "元滝の駐車場は何台？",                # 短い呼び方
    "鳥海山にトイレはある？",              # 山（07編の山中トイレの表が答え）
    "岩木山に犬を連れて行ける？",          # 範囲外でも場所は言っている
    "今度の土曜、犬と行けるところはある？",  # プランの相談
    "丸池様はなぜ青いの？",                # 設備・きまりの問いでない
    "トイレ",                              # 問いの形でない
])
def test_questions_with_a_place_or_other_intent_are_left_alone(data, text):
    assert is_placeless_question(text, [], data) is None


def test_previous_exchange_with_a_place_is_a_follow_up(data):
    history = ["獅子ヶ鼻湿原に行きます", "獅子ヶ鼻湿原は1周約2時間20分です。"]
    assert is_placeless_question("トイレはありますか？", history, data) is None
    # 古いやりとりの場所は使わない（直前の2件だけ）
    old = ["獅子ヶ鼻湿原に行きます", "…", "ありがとう", "どういたしまして。"]
    assert is_placeless_question("トイレはありますか？", old, data) is not None


def test_topic_of():
    assert topic_of("犬を連れて入れますか")[0] == "ペット"
    assert topic_of("お手洗いはどこ")[0] == "トイレ"
    assert topic_of("丸池様はなぜ青い") is None


def test_candidates_come_from_the_knowledge(data):
    toilets = candidate_places("トイレ", data)
    pets = candidate_places("ペット|犬", data)
    assert 1 <= len(toilets) <= 4 and 1 <= len(pets) <= 4
    assert "獅子ヶ鼻湿原" in pets  # 15編・08編の「ペット禁止」
    assert "獅子ヶ鼻湿原" in toilets
    assert all("（" not in n and "(" not in n for n in toilets + pets)  # 短い名前


def test_plan_places_follow_the_slots(data):
    p = plan(state(DAY), NOW, fair(DAY), data=data)
    places = plan_places(p, data)
    assert places and len(places) <= 4
    first = next(s for s in p.slots if s.activity_id)
    site = data.sites[data.activities[first.activity_id].site_ids[0]]
    assert places[0] in site.name
    assert plan_places(None, data) == []


def test_hint_texts():
    h = PlacelessHint(topic="トイレ", places=["獅子ヶ鼻湿原", "鉾立"])
    assert "獅子ヶ鼻湿原・鉾立" in h.block() and "聞き返す" in h.block()
    assert "直前のツール結果" in h.block() and "1回ずつ" in h.block(presearched=False)
    assert "獅子ヶ鼻湿原・鉾立" in h.clarification()
    hp = PlacelessHint(topic="トイレ", places=["元滝伏流水"], from_plan=True)
    assert "表示中のプラン" in hp.block() and "元滝伏流水" in hp.block()


def test_asks_back():
    assert asks_back("…です。どちらの場所のことですか？")
    assert asks_back("…です。行き先を教えてください。")
    assert not asks_back("獅子ヶ鼻湿原のトイレは入口の駐車場脇にあります。")


def test_placeless_hint_prefers_the_plan(data):
    p = plan(state(DAY), NOW, fair(DAY), data=data)
    h = placeless_hint("駐車場はありますか？", [], payload=p)
    assert h is not None and h.from_plan and h.places == plan_places(p, data)
    h2 = placeless_hint("駐車場はありますか？", [])
    assert h2 is not None and not h2.from_plan


# --- chat_turn の配線 -----------------------------------------------------------

TOILET_SEARCH = {"tool_calls": [{"name": "search_knowledge", "id": "s1",
                                 "args": {"queries": ["獅子ヶ鼻湿原 トイレ"]}}]}
TOILET_HIT = ("- **トイレ**：獅子ヶ鼻湿原のトイレは、入口の駐車場脇にあります。"
              "遊歩道の途中にトイレは無いものとして案内します。")


@pytest.fixture
def store_toilet() -> FakeStore:
    return FakeStore(SearchResult(hits=[hit(doc="04_主要景勝地.md", heading=("獅子ヶ鼻湿原", "現地の設備"),
                                            text=TOILET_HIT, context="")]))


@pytest.mark.asyncio
async def test_placeless_question_adds_the_hint_and_a_clarifying_question(store_toilet):
    answer = ("- 獅子ヶ鼻湿原: 入口の駐車場脇にあり、遊歩道の途中にはありません"
              "（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。")
    llm = ScriptedChatModel(script=[{"content": answer}])
    events = await collect(messages=[{"role": "user", "content": "トイレはどこにありますか"}],
                           llm=llm, store=store_toilet)
    system = llm.seen_messages[0][0].content
    assert "## 場所の書かれていない質問" in system and "獅子ヶ鼻湿原" in system
    assert "直前のツール結果" in system and "1回ずつ" not in system
    text = "".join(t["text"] for t in only(events, "token"))
    assert text.startswith(answer)
    assert asks_back(text) and "例:" in text  # コードが聞き返しを足した
    assert not only(events, "answer_replace")


@pytest.mark.asyncio
async def test_placeless_candidates_are_searched_by_code_in_one_tool_result(store_toilet):
    """場所ごとの検索はコードが1回の search_knowledge として先に済ませ、LLM は書くだけ（1回の生成）。"""
    answer = ("- 獅子ヶ鼻湿原: 入口の駐車場脇にあります（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。"
              "どちらの場所のことですか？")
    llm = ScriptedChatModel(script=[{"content": answer}])
    events = await collect(messages=[{"role": "user", "content": "トイレはどこにありますか"}],
                           llm=llm, store=store_toilet)
    hint = placeless_hint("トイレはどこにありますか", [])
    starts, ends = only(events, "tool_start"), only(events, "tool_end")
    assert len(starts) == 1 and starts[0]["tool"] == "search_knowledge"
    assert starts[0]["presearch"] is True  # 画面が「場所が書かれていないので…」と出すための印
    assert starts[0]["queries"] == hint.queries() and len(hint.queries()) >= 2
    assert len(ends) == 1 and ends[0]["docs"] == ["04_主要景勝地.md"]
    # クエリは融合せず1本ずつ別に検索した
    searched = [q for q, _ in store_toilet.search_calls]
    assert all(len(q) == 1 for q in searched) and {q[0] for q in searched} == set(hint.queries())
    # LLM は1回だけ、ツール無しで、先の検索結果を読んで書いた
    assert len(llm.seen_messages) == 1 and not llm.seen_tools[0]
    seen = llm.seen_messages[0]
    assert seen[-2].tool_calls[0]["args"]["queries"] == hint.queries()
    assert "駐車場脇" in seen[-1].content
    done = only(events, "done")[0]
    assert done["tool_calls"] == 1
    assert done["citations"][0]["doc"] == "04_主要景勝地.md"
    assert "".join(t["text"] for t in only(events, "token")) == answer


@pytest.mark.asyncio
async def test_placeless_falls_back_to_llm_searches_when_the_presearch_finds_nothing():
    empty = FakeStore(SearchResult(hits=[], no_hit=True))
    llm = ScriptedChatModel(script=[TOILET_SEARCH, {"content": "手元の資料では確認できませんでした。"}])
    await collect(messages=[{"role": "user", "content": "トイレはどこにありますか"}], llm=llm, store=empty)
    system = llm.seen_messages[0][0].content
    assert "1回ずつ" in system  # 従来の指示（LLM が場所ごとに検索する）
    assert llm.seen_tool_choice[0] == "required" and llm.seen_tools[0]


def test_hint_queries_are_per_place():
    h = PlacelessHint(topic="ペット", places=["獅子ヶ鼻湿原", "鉾立"])
    assert h.queries() == ["獅子ヶ鼻湿原のペット・犬の同伴", "鉾立のペット・犬の同伴"]
    assert PlacelessHint(topic="トイレ", places=["祓川"]).queries() == ["祓川のトイレ"]


@pytest.mark.asyncio
async def test_no_extra_question_when_the_answer_already_asks(store_toilet):
    answer = ("獅子ヶ鼻湿原のトイレは入口の駐車場脇にあります（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。"
              "どちらの場所のことですか？")
    llm = ScriptedChatModel(script=[{"content": answer}])
    events = await collect(messages=[{"role": "user", "content": "トイレはどこにありますか"}],
                           llm=llm, store=store_toilet)
    assert "".join(t["text"] for t in only(events, "token")) == answer


@pytest.mark.asyncio
async def test_question_with_a_place_gets_no_hint(store_toilet):
    answer = "獅子ヶ鼻湿原のトイレは入口の駐車場脇にあります（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。"
    llm = ScriptedChatModel(script=[TOILET_SEARCH, {"content": answer}])
    events = await collect(messages=[{"role": "user", "content": "獅子ヶ鼻湿原のトイレはどこ？"}],
                           llm=llm, store=store_toilet)
    assert "## 場所の書かれていない質問" not in llm.seen_messages[0][0].content
    assert "".join(t["text"] for t in only(events, "token")) == answer


@pytest.mark.asyncio
async def test_plan_state_turns_the_hint_to_the_plan_places(store_toilet, data):
    st = state(DAY)
    llm = ScriptedChatModel(script=[{"content": "手元の資料では確認できませんでした。"}])
    events = await collect(messages=[{"role": "user", "content": "トイレはありますか？"}], llm=llm,
                           store=store_toilet, plan_state=st, plan_payload=plan(st, NOW, fair(DAY), data=data),
                           plan_turn=PlanTurn(now=NOW, weather=fair(DAY)))
    system = llm.seen_messages[0][0].content
    assert "## 表示中のプラン（edit_plan）" in system and "表示中のプランの場所" in system
    places = plan_places(plan(st, NOW, fair(DAY), data=data), data)
    assert all(p in system for p in places)
    # プランの場所ごとにコードが先に検索した（1回の tool_start）
    starts = only(events, "tool_start")
    assert len(starts) == 1 and starts[0]["queries"] == [f"{p}のトイレ" for p in places]


# --- 交通・予約の問い／ほぼ1か所の話の語（S010・S020・S023）-----------------------------

@pytest.mark.parametrize("text", [
    "乗合タクシーは何時までに予約すればいいですか",   # S010: 予約の締切
    "バスは何時まで走っていますか",
    "最終便は何時ですか",
    "電車は何時からありますか",
    "何時までに申し込めばいいですか",
])
def test_transport_and_booking_questions_are_not_placeless(data, text):
    assert is_placeless_question(text, [], data) is None


@pytest.mark.parametrize("text,label", [
    ("営業時間は何時から何時までですか", "開館時間"),
    ("何時まで開いていますか", "開館時間"),
    ("何時に閉まりますか", "開館時間"),
    ("園内に飲み水の出る水道はありますか", "水場"),     # S052
])
def test_facility_hours_and_water_questions_are_placeless(data, text, label):
    got = is_placeless_question(text, [], data)
    assert got is not None and got[0] == label


def test_hours_topic_does_not_read_booking_deadlines():
    assert topic_of("何時までに予約すればいいですか") is None
    assert topic_of("何時まで開いていますか")[0] == "開館時間"


@pytest.mark.parametrize("text", [
    "管理棟は何時から何時まで開いていますか",              # S020: 「管理棟」の行の大半は中島台の管理棟
    "水場はありますか。出つぼの水を水筒に汲んでもいいですか",  # S023: 出つぼは獅子ヶ鼻湿原の湧水
])
def test_words_tied_to_one_place_in_the_knowledge_name_that_place(data, text):
    from app.usecases.placeless import associated_place
    assert associated_place(text, data) == "獅子ヶ鼻湿原"
    assert is_placeless_question(text, [], data) is None


@pytest.mark.parametrize("text", [
    "トイレはどこにありますか", "犬を連れて入れますか", "園内に飲み水の出る水道はありますか",
    "トイレの水は飲めますか", "売店はありますか",
])
def test_generic_words_are_not_tied_to_one_place(data, text):
    from app.usecases.placeless import associated_place
    assert associated_place(text, data) is None


def test_term_site_needs_a_strong_share():
    """語が1か所の話に偏っているか（ASSOC_SHARE 以上・ASSOC_MIN_LINES 行以上）。名前の決め打ちはしない。"""
    from app.usecases import placeless as P
    data = get_planning_data()
    index, _ = P._index_for(data)
    assert P._term_site("管理棟", index) is not None
    assert P._term_site("トイレ", index) is None      # 多くの場所に出る
    assert P._term_site("水筒", index) is None        # ナレッジにほとんど出ない


def test_water_candidates_include_a_place_whose_section_talks_about_it(data):
    """行に場所の名前が無くても、編の題の場所に数える（15編の「水場（飲料水）の有無」。S052）。"""
    assert "獅子ヶ鼻湿原" in candidate_places("水場|給水|飲み水|飲料水", data)


# --- 先の検索のあとの本文が空（S023・S052）---------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("first", [
    {"content": " "},                                                        # 何も書かない
    {"content": "<think>もう少し調べたい</think>"},                          # 思考だけ
    {"content": '<tool_call>\n{"name": "search_knowledge", "arguments": {"queries": ["水場"]}}\n</tool_call>'},
    {"tool_calls": [{"name": "search_knowledge", "id": "x1", "args": {"queries": ["獅子ヶ鼻湿原 トイレ"]}}]},
])
async def test_empty_writing_after_the_presearch_falls_back_to_the_agent_with_tools(store_toilet, first):
    answer = ("- 獅子ヶ鼻湿原: 入口の駐車場脇にあります（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。"
              "どちらの場所のことですか？")
    llm = ScriptedChatModel(script=[first, {"content": answer}])
    events = await collect(messages=[{"role": "user", "content": "トイレはどこにありますか"}],
                           llm=llm, store=store_toilet)
    assert len(llm.seen_messages) == 2
    assert not llm.seen_tools[0] and llm.seen_tools[1]  # 2回目はツールあり（通常の流れ）
    assert "足りないときだけ" in llm.seen_messages[1][0].content
    text = "".join(t["text"] for t in only(events, "token"))
    assert text.strip() == answer
    from app.usecases.chat_turn.constants import EMPTY_ANSWER
    assert EMPTY_ANSWER not in text


@pytest.mark.asyncio
async def test_retry_may_search_once_more_and_then_answers(store_toilet):
    answer = "- 獅子ヶ鼻湿原: 入口の駐車場脇にあります（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。どちらの場所のことですか？"
    llm = ScriptedChatModel(script=[{"content": " "}, TOILET_SEARCH, {"content": answer}])
    events = await collect(messages=[{"role": "user", "content": "トイレはどこにありますか"}],
                           llm=llm, store=store_toilet)
    assert len(only(events, "tool_start")) == 2
    assert "".join(t["text"] for t in only(events, "token")).strip() == answer


@pytest.mark.asyncio
async def test_never_ends_with_the_empty_template_when_tool_results_exist(store_toilet):
    """生成し直しも空なら、ツール結果だけでもう1回書かせる（定型文で終えない）。"""
    answer = "- 獅子ヶ鼻湿原: 入口の駐車場脇にあります（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。どちらの場所のことですか？"
    llm = ScriptedChatModel(script=[{"content": " "}, {"content": "<think>…</think>"}, {"content": answer}])
    events = await collect(messages=[{"role": "user", "content": "トイレはどこにありますか"}],
                           llm=llm, store=store_toilet)
    from app.usecases.chat_turn.constants import EMPTY_ANSWER
    from app.usecases.prompts.answer import BUDGET_INSTRUCTION
    text = "".join(t["text"] for t in only(events, "token"))
    assert text.strip() == answer and EMPTY_ANSWER not in text
    last = llm.seen_messages[-1]
    assert last[-1].content == BUDGET_INSTRUCTION and not llm.seen_tools[-1]
    assert any(getattr(m, "type", "") == "tool" for m in last)


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_clarification_only_asks_for_the_missing_place(lang):
    from app.usecases.i18n import t
    text = t("clarify.ask", lang, names="鉾立")
    assert text == ("どちらの場所のことですか？（例: 鉾立）" if lang == "ja"
                    else "Which place do you mean? (e.g., 鉾立)")
