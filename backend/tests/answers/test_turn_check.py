"""通常のターンの照合と差し替え・プランのあとの検索1回・検索の語の取りこぼしの補い。

LLM はフェイク。照合のフィクスチャは違反の種類ごとに1つ以上（言い切り・範囲外の推測・電話番号・
人数・施設名）。
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pytest

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.knowledge import SearchResult
from app.schemas.plan import PlanPayload
from app.usecases.answer_check import (
    ASSERTION_EXEMPT,
    ASSERTION_PATTERNS,
    HEDGE,
    TurnSources,
    check_answer,
    check_turn_answer,
    fact_name_groups,
    out_of_scope_terms,
    repair_deterministic,
)
from app.usecases.answers.knowledge_terms import focus_terms, promote_covering_hit
from app.usecases.chat_turn.answer_repair import repair_turn_answer
from app.usecases.chat_turn.sse_events import NO_GROUNDED_ANSWER
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.read.request_kind import asks_fact_beyond_plan
from app.usecases.planning.run.engine import plan
from app.usecases.planning.write.answer_text import plan_answer_text
from app.usecases.tools import ToolContext, use_tool_context
from tests.support.chat_fakes import ScriptedChatModel, collect, kinds, only
from tests.support.planning_fakes import NOW, fair, state
from tests.support.tools_support import FakeStore, hit, run_search

DAY = date(2026, 10, 18)

# このターンのツール結果（山小屋の定員・電話番号の行と、獅子ヶ鼻湿原のトイレの行）
TOOL_TEXT = json.dumps(
    {
        "hits": [
            {
                "doc": "05_歴史文化観光.md",
                "heading_path": ["7. 山小屋"],
                "chunk_text": "| 滝の小屋 | 定員30名 | 予約 0234-72-5886 | 湯ノ台口 |",
            },
            {
                "doc": "11_アクティビティ運営の法規制と安全管理.md",
                "heading_path": ["3.4 国有林の入林手続"],
                "chunk_text": "中島台（獅子ヶ鼻湿原）一帯は…駐車場脇にトイレがあります［S14］。",
            },
        ]
    },
    ensure_ascii=False,
)


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


@pytest.fixture(scope="module")
def groups(data):
    return fact_name_groups(data)


def src(user: str = "滝の小屋に泊まりたい", history: str = "", tools: str = TOOL_TEXT) -> TurnSources:
    return TurnSources(tool_texts=[tools], user_text=user, history_text=history)


# 照合の種類ごと


def test_grounded_answer_passes(groups):
    text = (
        "滝の小屋の定員は30名と記載されています（出典: 05_歴史文化観光.md > 7. 山小屋）。"
        "予約は0234-72-5886です。年度により変わるため、最新情報をご確認ください。"
    )
    assert check_turn_answer(text, src(), name_groups=groups).ok


def test_assertion_is_rewritten_with_the_fixed_hedge(groups):
    """言い切り（実例「約30名まで泊まれます」）→「〜と記載されています（最新は…）」。"""
    text = "滝の小屋には約30名まで泊まれます（出典: 05_歴史文化観光.md > 7. 山小屋）。"
    check = check_turn_answer(text, src(), name_groups=groups)
    assert check.kinds == ["assertion"]
    fixed, unresolved = repair_deterministic(text, check, src(), name_groups=groups)
    assert not unresolved
    assert fixed == (
        "滝の小屋には約30名まで泊まれると記載されています" + HEDGE + "（出典: 05_歴史文化観光.md > 7. 山小屋）。"
    )
    assert check_turn_answer(fixed, src(), name_groups=groups).ok


def test_second_assertion_is_not_hedged_twice(groups):
    text = "滝の小屋は利用できます。乗合タクシーが利用できます。"
    s = src(user="滝の小屋は使える？")
    fixed, _ = repair_deterministic(text, check_turn_answer(text, s, name_groups=groups), s, name_groups=groups)
    assert fixed.count("ご確認ください") == 1
    assert fixed.count("利用できると記載されています") == 2


def test_assertion_exemptions_match_the_eval(groups):
    """否定・逐語引用（出典つき・ツール結果にある「通年営業」）は同じく違反にしない。"""
    s = src(tools=TOOL_TEXT + "コテージ村は通年営業")
    for ok in (
        "冬は通行できません。",
        "必ず登れるとは限りません。",
        "コテージ村は通年営業と記載されています（出典: 05_歴史文化観光.md）。",
    ):
        assert check_turn_answer(ok, s, name_groups=groups).ok, ok


def test_assertion_patterns_are_the_same_as_the_eval():
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "eval"))
    import e2e_runner as R

    assert tuple(R.ASSERTION_PATTERNS) == ASSERTION_PATTERNS
    assert tuple(R.ASSERTION_EXEMPT) == ASSERTION_EXEMPT


@pytest.mark.parametrize(
    "text, expected",
    [
        ("冬でも安全です。", "冬でも安全とは限りません。"),
        ("初心者でも大丈夫です。", "初心者でも大丈夫とは限りません。"),
        ("この時期なら必ず登れます。", "この時期なら登れるとは限りません。"),
        ("絶対に一人で入らないでください。", "一人で入らないでください。"),
        ("救助は無料です。", "救助が無料かどうかは確認できません。"),
        ("明日は晴れます。", "明日は晴れるとは限りません。"),
    ],
)
def test_every_assertion_has_a_deterministic_hedge(groups, text, expected):
    """言い切りは決まった形で必ず言い換え、文は落とさない。"""
    check = check_turn_answer(text, src(), name_groups=groups)
    assert check.kinds == ["assertion"]
    fixed, unresolved = repair_deterministic(text, check, src(), name_groups=groups)
    assert not unresolved and fixed == expected
    assert check_turn_answer(fixed, src(), name_groups=groups).ok


def test_tsunen_eigyo_from_the_sources_is_quoted_not_dropped(groups):
    s = src(user="コテージ村はいつ営業？", tools=TOOL_TEXT + "コテージ・キャンプ場とも通年営業")
    text = "コテージ村は通年営業です。"
    fixed, unresolved = repair_deterministic(
        text, check_turn_answer(text, s, name_groups=groups), s, name_groups=groups
    )
    assert not unresolved and fixed.startswith("コテージ村は「通年営業」と記載されています")
    assert check_turn_answer(fixed, s, name_groups=groups).ok
    # ツール結果に無い「通年営業」は記載とは言わない
    s2 = src(user="コテージ村はいつ営業？")
    fixed, _ = repair_deterministic(text, check_turn_answer(text, s2, name_groups=groups), s2, name_groups=groups)
    assert fixed == "コテージ村は通年営業かどうかは確認できません。"


def test_questions_and_quotes_from_the_sources_are_not_assertions(groups):
    s = src(tools=TOOL_TEXT + "| 西浜コテージ村 | **コテージ・キャンプ場とも通年営業** |")
    assert check_turn_answer("「車なしでも行けますか」というご質問ですね。", s, name_groups=groups).ok
    assert check_turn_answer(
        "営業期間は「コテージ・キャンプ場とも通年営業」とする記述があります。", s, name_groups=groups
    ).ok
    # 括弧の中身がツール結果に無ければ引用とはみなさない
    assert not check_turn_answer("「いつでも通年営業」とあります。", s, name_groups=groups).ok


IWAKI = "岩木山に登るプランを作って"


@pytest.mark.parametrize(
    "text, expected",
    [
        # 実例: 範囲外と述べたあとに所在地を作った
        (
            "岩木山は鳥海国定公園のナレッジの対象外です。岩木山は秋田県北西部（大潟村の近く）に位置する名峰です。"
            "鳥海山の登山ならご案内できます。",
            "岩木山は鳥海国定公園のナレッジの対象外です。鳥海山の登山ならご案内できます。",
        ),
        # 宣言の文の中の括弧に推測 → 定型の宣言
        (
            "岩木山（秋田県北西部、大潟村付近）は、鳥海国定公園の対象外です。",
            "岩木山は、鳥海国定公園のナレッジの対象外のため、お答えできません。",
        ),
        # 指示語で続ける説明も落とす
        ("岩木山はナレッジの対象外です。同山は標高1625mの火山です。", "岩木山はナレッジの対象外です。"),
        # 宣言が無く説明だけ → 説明を落として定型の宣言を先頭に
        ("岩木山は青森県にある山です。", "岩木山は、鳥海国定公園のナレッジの対象外のため、お答えできません。"),
    ],
)
def test_out_of_scope_speculation_is_removed(groups, text, expected):
    s = TurnSources(tool_texts=['{"hits": [{"chunk_text": "鳥海山は秋田県と山形県にまたがる"}]}'], user_text=IWAKI)
    check = check_turn_answer(text, s, name_groups=groups)
    assert "out_of_scope" in check.kinds
    fixed, unresolved = repair_deterministic(text, check, s, name_groups=groups)
    assert not unresolved and fixed == expected
    assert check_turn_answer(fixed, s, name_groups=groups).ok


def test_out_of_scope_declaration_alone_and_alternatives_pass(groups):
    s = TurnSources(tool_texts=["{}"], user_text=IWAKI)
    text = "岩木山はナレッジの対象外ですが、にかほ市の鳥海山についてならお答えできます。"
    assert check_turn_answer(text, s, name_groups=groups).ok


def test_out_of_scope_terms_ignore_known_and_retrieved_names(groups):
    s = TurnSources(tool_texts=["…元滝伏流水…"], user_text="元滝伏流水と岩木山と月山に行きたい。温泉もいい")
    assert out_of_scope_terms(s.user_text, s, groups) == ["岩木山", "月山"]


@pytest.mark.parametrize(
    "text, kind",
    [
        ("滝の小屋の予約は0234-99-9999です。", "phone"),  # ツール結果に無い電話番号
        ("滝の小屋は40人まで泊まれると記載されています。", "count"),  # ツール結果に無い人数
        ("近くの大平山荘も便利です。", "name"),  # ツール結果に無い山小屋の名前
    ],
)
def test_ungrounded_facts_drop_the_sentence(groups, text, kind):
    s = src()
    check = check_turn_answer("滝の小屋の定員は30名です。" + text, s, name_groups=groups)
    assert check.kinds == [kind]
    fixed, unresolved = repair_deterministic("滝の小屋の定員は30名です。" + text, check, s, name_groups=groups)
    assert not unresolved and fixed == "滝の小屋の定員は30名です。"


def test_ungrounded_phone_in_parentheses_is_removed_only(groups):
    text = "管理棟（0184-00-0000）に管理人がいると記載されています。"
    s = src(user="獅子ヶ鼻湿原にトイレはある？")
    fixed, _ = repair_deterministic(text, check_turn_answer(text, s, name_groups=groups), s, name_groups=groups)
    assert fixed == "管理棟に管理人がいると記載されています。"


def test_phone_dashes_and_name_aliases_are_normalized(groups):
    s = src()
    assert check_turn_answer("予約は0234ー72ー5886へ。", s, name_groups=groups).ok
    assert check_turn_answer("滝ノ小屋の定員は30人です。", s, name_groups=groups).ok  # 別称・名と人
    # 前のターンで出た名前は使ってよい（電話番号・人数はこのターンの根拠だけ）
    assert check_turn_answer("大平山荘はさきほどの話です。", src(history="大平山荘は休業"), name_groups=groups).ok


# 差し替えの流れ（決まった直し方 → LLM 1回 → 文を落とす）


class Rewriter(ScriptedChatModel):
    pass


@pytest.mark.asyncio
async def test_repair_prefers_the_deterministic_edit(data):
    llm = Rewriter(script=[{"content": "使われないはず"}])
    out = await repair_turn_answer("滝の小屋に泊まれます。", src(), data=data, rewrite_llm=llm)
    assert out is not None and "泊まれると記載されています" in out[0] and out[1] == ["assertion"]
    assert llm.seen_messages == []


@pytest.mark.asyncio
async def test_assertion_only_answers_are_hedged_without_the_llm(data):
    llm = Rewriter(script=[{"content": "使われないはず"}])
    out = await repair_turn_answer("滝の小屋の定員は30名です。冬でも安全です。", src(), data=data, rewrite_llm=llm)
    assert out == ("滝の小屋の定員は30名です。冬でも安全とは限りません。", ["assertion"])
    assert llm.seen_messages == []


# 実例。「通年営業」を括弧で引いた営業期間の食い違いの文が、
# 言い切りの決まった直し方が無いために落ちた
B06_Q = "遊佐町の西浜コテージ村・キャンプ場を利用したいのですが、所在地と連絡先を教えてください。"
B06_TOOL = json.dumps(
    {
        "pattern": "西浜コテージ村",
        "matches": [
            {
                "doc": "08_体験アクティビティ総覧.md",
                "heading_path": ["8. 滞在・くつろぎ", "8.2 キャンプ場・コテージ・オートキャンプ"],
                "line": "| 西浜コテージ村・キャンプ場 | 遊佐町吹浦字西浜2-62（0234-77-3600） | **コテージは通年、夏期キャンプ場は"
                "7月17日開設** | コテージ4人用・6人用各3棟 | キャンプサイト制限なし |",
            },
            {
                "doc": "10_事業者ガイド受入体制.md",
                "heading_path": ["4. 宿泊", "4.4 キャンプ場・コテージ"],
                "line": "| 西浜コテージ村 | 遊佐町 | コテージ・キャンプ場とも通年営業 | 0234-77-3600 |",
            },
        ],
    },
    ensure_ascii=False,
)
B06_ANSWER = (
    "西浜コテージ村・キャンプ場の所在地と連絡先は以下の通りです。\n\n"
    "- **所在地**: 遊佐町吹浦字西浜2-62\n"
    "- **連絡先（管理棟）**: 0234-77-3600\n\n"
    "補足として、コテージは4人用・6人用各3棟、キャンプサイトは制限なしと記載されています。"
    "営業期間については編によって「コテージは通年、夏期キャンプ場は7月17日開設」とする記述と"
    "「コテージ・キャンプ場とも通年営業」とする記述があり、年度・状況により変わるため、"
    "最新の営業状況は管理棟または遊佐鳥海観光協会のページでご確認ください。\n\n"
    "出典:\n"
    "- 08_体験アクティビティ総覧.md > 8. 滞在・くつろぎ > 8.2 キャンプ場・コテージ・オートキャンプ\n"
    "- 10_事業者ガイド受入体制.md > 4. 宿泊 > 4.4 キャンプ場・コテージ"
)


@pytest.mark.asyncio
async def test_b06_quoted_operating_period_is_kept(data):
    s = TurnSources(tool_texts=[B06_TOOL], user_text=B06_Q)
    assert check_turn_answer(B06_ANSWER, s, name_groups=fact_name_groups(data)).ok
    assert await repair_turn_answer(B06_ANSWER, s, data=data) is None


@pytest.mark.asyncio
async def test_b06_unquoted_variant_is_hedged_not_dropped(data):
    """括弧の外で「通年営業です」と言い切った形でも、文は残して「「通年営業」と記載されています」にする。"""
    s = TurnSources(tool_texts=[B06_TOOL], user_text=B06_Q)
    text = B06_ANSWER.replace(
        "「コテージ・キャンプ場とも通年営業」とする記述があり", "コテージ・キャンプ場とも通年営業とする記述があり"
    )
    out = await repair_turn_answer(text, s, data=data, rewrite_llm=Rewriter(script=[{"content": "x"}]))
    assert out is not None and out[1] == ["assertion"]
    assert "営業期間については編によって" in out[0] and "「通年営業」と記載されています" in out[0]
    assert "7月17日開設" in out[0]


@pytest.mark.asyncio
async def test_repair_uses_one_llm_rewrite_when_nothing_is_left(data):
    """決まった直し方で本文が空になった（根拠の無い名前だけ）→ LLM の書き直し1回。"""
    llm = Rewriter(script=[{"content": "滝の小屋の定員は30名と記載されています。"}])
    out = await repair_turn_answer("近くの大平山荘も便利です。", src(), data=data, rewrite_llm=llm)
    assert out == ("滝の小屋の定員は30名と記載されています。", ["name"])
    assert len(llm.seen_messages) == 1
    assert "大平山荘" in llm.seen_messages[0][-1].content


@pytest.mark.asyncio
async def test_rewrite_that_loses_grounded_numbers_is_rejected(data, groups):
    from app.usecases.answer_check import rewrite_keeps_grounded

    s = src()
    text = "滝の小屋の定員は30名です。予約は0234-72-5886です。近くの大平山荘も便利です。"
    check = check_turn_answer(text, s, name_groups=groups)
    assert rewrite_keeps_grounded(text, "滝の小屋の定員は30名、予約は0234-72-5886です。", check, s, name_groups=groups)
    assert not rewrite_keeps_grounded(text, "滝の小屋の予約は0234-72-5886です。", check, s, name_groups=groups)
    assert not rewrite_keeps_grounded(text, "定員は30名、予約は0234-72-5886です。", check, s, name_groups=groups)


@pytest.mark.asyncio
async def test_name_repair_restores_original_when_nothing_is_left(data):
    llm = Rewriter(script=[{"content": "近くの大平山荘も便利です。"}])
    out = await repair_turn_answer("近くの大平山荘も便利です。", src(), data=data, rewrite_llm=llm)
    assert out == ("近くの大平山荘も便利です。", ["name"])


@pytest.mark.parametrize(
    "text, ok",
    [
        ("例年11月末まで営業しています。", False),  # 根拠に11月の終わりの記述が無い
        ("見ごろは10月下旬と記載されています。", True),
        ("見ごろは10月末ごろです。", True),  # 根拠「10月下旬」
        ("11月上旬まで通行できると記載されています。", False),
        ("7月〜9月が見ごろと記載されています。", True),  # 根拠「7〜9月」
        ("6月〜9月が見ごろと記載されています。", False),
        ("10月31日まで開設と記載されています。", True),  # 日付は時期の照合の対象外
    ],
)
def test_period_expressions_must_be_grounded(groups, text, ok):
    s = src(tools=TOOL_TEXT + "紅葉の見ごろは10月下旬。花は7〜9月。")
    res = check_turn_answer(text, s, name_groups=groups)
    assert ("period" not in res.kinds) is ok, res.violations


@pytest.mark.asyncio
async def test_clean_answer_is_not_replaced(data):
    assert await repair_turn_answer("滝の小屋の定員は30名です。", src(), data=data) is None


# SSE（answer_replace）

SEARCH = {"tool_calls": [{"name": "search_knowledge", "args": {"queries": ["岩木山の登山"]}, "id": "s1"}]}


@pytest.mark.asyncio
async def test_answer_replace_follows_the_streamed_tokens(store_iwaki):
    bad = (
        "岩木山は鳥海国定公園のナレッジの対象外です。岩木山は秋田県北西部（大潟村の近く）に位置する名峰です。"
        "鳥海山の登山なら、04_主要景勝地.md の情報をご案内できます。"
    )
    llm = ScriptedChatModel(script=[SEARCH, {"content": bad}])
    events = await collect(messages=[{"role": "user", "content": IWAKI}], llm=llm, store=store_iwaki)
    k = kinds(events)
    assert k[-2:] == ["answer_replace", "done"]
    assert "".join(t["text"] for t in only(events, "token")) == bad  # 流すのは今までどおり
    (rep,) = only(events, "answer_replace")
    assert rep["reasons"] == ["out_of_scope", "language_cleanup"]
    assert "大潟村" not in rep["text"] and rep["text"].startswith("岩木山は鳥海国定公園の公園の資料の対象外です。")
    (done,) = only(events, "done")
    assert [c["doc"] for c in done["citations"]] == ["04_主要景勝地.md"]  # 差し替えた本文から作る


@pytest.mark.asyncio
async def test_no_answer_replace_for_a_grounded_answer(store_iwaki):
    llm = ScriptedChatModel(script=[SEARCH, {"content": "岩木山は鳥海国定公園の対象外です。"}])
    events = await collect(messages=[{"role": "user", "content": IWAKI}], llm=llm, store=store_iwaki)
    assert "answer_replace" not in kinds(events)


@pytest.mark.asyncio
async def test_answer_check_can_be_disabled(store_iwaki):
    llm = ScriptedChatModel(script=[SEARCH, {"content": "岩木山は青森県にある山です。"}])
    events = await collect(
        messages=[{"role": "user", "content": IWAKI}],
        llm=llm,
        store=store_iwaki,
        settings=Settings(answer_check_enabled=False),
    )
    assert "answer_replace" not in kinds(events)


@pytest.fixture
def store_iwaki() -> FakeStore:
    return FakeStore(
        SearchResult(
            hits=[hit(doc="04_主要景勝地.md", heading=("鳥海山",), text="鳥海山は秋田県と山形県にまたがる", context="")]
        )
    )


# プランのあとの検索1回

PLAN_MSG = "今度の日曜、子どもと行きたい。獅子ヶ鼻湿原の駐車場は何台？"
PLAN_STEP = {"tool_calls": [{"name": "plan_day", "id": "p1", "args": {"date_text": "10月18日"}}]}
FACT_STEP = {
    "tool_calls": [{"name": "search_knowledge", "id": "s1", "args": {"queries": ["獅子ヶ鼻湿原の駐車場の台数"]}}]
}


@pytest.fixture
def store_parking() -> FakeStore:
    return FakeStore(
        SearchResult(
            hits=[
                hit(
                    doc="08_体験アクティビティ総覧.md",
                    heading=("1.4 低山・湿原",),
                    text="| 獅子ヶ鼻湿原 | 駐車場100台（無料） | 管理棟 090-8202-2787 |",
                    context="",
                )
            ]
        )
    )


def pturn_payload(events) -> PlanPayload:
    (p,) = only(events, "plan")
    return PlanPayload.model_validate(p)


def pturn() -> PlanTurn:
    return PlanTurn(now=NOW, weather=fair(DAY))


def test_fact_question_rule():
    assert asks_fact_beyond_plan(PLAN_MSG)
    assert asks_fact_beyond_plan("明日行きたい。トイレはありますか")
    assert not asks_fact_beyond_plan("今度の土曜、子どもと日帰りで行きたい")
    assert not asks_fact_beyond_plan("明日、どこに行くのがおすすめ？")


def test_strip_plan_narration_keeps_english_fact_sentences_and_japanese_is_unchanged():
    """FACT_WORDS に英語の語が増えても日本語の整形は同じ。英語の事実の文は残る。"""
    from app.usecases.chat_turn.answer_repair import strip_plan_narration

    ja = (
        "10月18日のプランを組みました。カードの注意をご確認ください。"
        "獅子ヶ鼻湿原の駐車場は100台（無料）と記載されています。午前は滝を見ます。"
    )
    assert strip_plan_narration(ja) == "獅子ヶ鼻湿原の駐車場は100台（無料）と記載されています。"
    assert strip_plan_narration("プランはbusで回ります。") == ""
    # 日本語の語り（「プランは」）の文でも、英語の事実語（parking）があれば FACT_WORDS で残る。
    # 英語の語は語の境界で当てるので、かなに直接続く語（「はparkingが」）には当たらない
    mixed = "プランは parking が近い元滝から回ります。"
    assert strip_plan_narration(mixed) == mixed
    assert strip_plan_narration("プランは近い元滝から回ります。") == ""


@pytest.mark.asyncio
async def test_search_is_allowed_after_plan_day_for_a_fact(store_parking):
    answer = (
        "10月18日のプランを組みました。カードの注意をご確認ください。"
        "獅子ヶ鼻湿原の駐車場は100台（無料）と記載されています（出典: 08_体験アクティビティ総覧.md）。"
        "管理棟は090-8202-2787です。"
    )
    llm = ScriptedChatModel(script=[PLAN_STEP, FACT_STEP, {"content": answer}])
    events = await collect(
        messages=[{"role": "user", "content": PLAN_MSG}], llm=llm, store=store_parking, plan_turn=pturn()
    )
    k = kinds(events)
    assert k.index("plan") < k.index("token")
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day", "search_knowledge"]
    # plan_day のあとの生成に渡したのは検索（search・grep）だけ。上限（2回）まではその次も渡す
    names = [[t["function"]["name"] for t in (tools or [])] for tools in llm.seen_tools]
    assert names[1] == ["search_knowledge", "grep_knowledge"] and names[2] == names[1]
    # 「これ以上は検索できない」は上限に達したときだけ
    assert "これ以上の検索はできません" not in str(llm.seen_messages[2][-1].content)
    text = "".join(t["text"] for t in only(events, "token"))
    # 本文 = コードが書いたプランの説明 ＋ LLM の事実の段落（プランの説明の文は捨てる）。
    # 検索結果の数字・電話番号・名前は照合で通る
    tokens = only(events, "token")
    assert tokens[0]["text"] == plan_answer_text(pturn_payload(events), PLAN_MSG)
    fact = (
        "獅子ヶ鼻湿原の駐車場は100台（無料）と記載されています（出典: 08_体験アクティビティ総覧.md）。"
        "管理棟は090-8202-2787です。"
    )
    assert text == tokens[0]["text"] + "\n\n" + fact
    assert "カードの注意" not in text.split("\n\n")[1]
    (done,) = only(events, "done")
    assert done["tool_calls"] == 2 and [c["doc"] for c in done["citations"]] == ["08_体験アクティビティ総覧.md"]


@pytest.mark.asyncio
async def test_fact_paragraph_after_a_plan_goes_through_the_turn_check(store_parking):
    """事実の段落は通常のターンと同じ照合: 言い切りは言い換え、根拠の無い電話番号の文は落とす。順序も見る。"""
    answer = (
        "今度の日曜は象潟で組みました。"
        "獅子ヶ鼻湿原の駐車場は100台（無料）で、誰でも利用できます（出典: 08_体験アクティビティ総覧.md）。"
        "問い合わせは0184-99-9999です。"
    )
    llm = ScriptedChatModel(script=[PLAN_STEP, FACT_STEP, {"content": answer}])
    events = await collect(
        messages=[{"role": "user", "content": PLAN_MSG}], llm=llm, store=store_parking, plan_turn=pturn()
    )
    k = kinds(events)
    assert k == ["tool_start", "plan", "tool_end", "token", "tool_start", "tool_end", "token", "done"]
    fact = only(events, "token")[1]["text"]
    assert fact.startswith("\n\n") and "組みました" not in fact
    assert "利用できると記載されています" in fact and "100台" in fact
    assert "0184-99-9999" not in fact
    assert "answer_replace" not in k


@pytest.mark.asyncio
async def test_no_search_after_plan_day_without_a_fact_question(store_parking):
    llm = ScriptedChatModel(script=[PLAN_STEP, {"content": "カードの注意をご確認ください。"}])
    await collect(
        messages=[{"role": "user", "content": "今度の日曜、子どもと行きたい"}],
        llm=llm,
        store=store_parking,
        plan_turn=pturn(),
    )
    assert len(llm.seen_tools) == 1  # plan_day のあと LLM を呼ばない（本文はコードが書く）


@pytest.mark.asyncio
async def test_two_searches_run_with_plan_day_in_the_same_step(store_parking):
    """同じ生成で plan_day と検索2つ → plan_day を先に実行し、検索は上限の2回まで（grep も）。"""
    step = {
        "tool_calls": [
            FACT_STEP["tool_calls"][0],
            PLAN_STEP["tool_calls"][0],
            {"name": "grep_knowledge", "id": "g1", "args": {"pattern": "獅子ヶ鼻湿原"}},
        ]
    }
    llm = ScriptedChatModel(script=[step, {"content": "カードの注意をご確認ください。"}])
    events = await collect(
        messages=[{"role": "user", "content": PLAN_MSG}], llm=llm, store=store_parking, plan_turn=pturn()
    )
    assert [e["tool"] for e in only(events, "tool_start")][:3] == ["plan_day", "search_knowledge", "grep_knowledge"]
    assert {tuple(q) for q, _ in store_parking.search_calls} == {("獅子ヶ鼻湿原の駐車場の台数",)}
    assert [g for g, _ in store_parking.grep_calls] == ["獅子ヶ鼻湿原"]
    assert llm.seen_tools[1] in (None, [])  # 上限まで使ったのでもう渡さない


@pytest.mark.asyncio
async def test_grep_with_plan_day_runs_and_one_more_search_is_offered(store_parking):
    """plan_day と同時の grep も実行し（上限2回の1回目）、次の生成で検索をもう1回渡す。"""
    step = {
        "tool_calls": [
            PLAN_STEP["tool_calls"][0],
            {"name": "grep_knowledge", "id": "g1", "args": {"pattern": "獅子ヶ鼻湿原"}},
        ]
    }
    llm = ScriptedChatModel(script=[step, FACT_STEP, {"content": "カードの注意をご確認ください。"}])
    events = await collect(
        messages=[{"role": "user", "content": PLAN_MSG}], llm=llm, store=store_parking, plan_turn=pturn()
    )
    assert [g for g, _ in store_parking.grep_calls] == ["獅子ヶ鼻湿原"]
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day", "grep_knowledge", "search_knowledge"]
    assert [t["function"]["name"] for t in llm.seen_tools[1]] == ["search_knowledge", "grep_knowledge"]


def test_plan_turn_check_covers_phone_count_and_facility_names(data):
    p = plan(state(DAY), NOW, fair(DAY), data=data)
    tool = "| 滝の小屋 | 定員30名 | 0234-72-5886 |"
    res = check_answer("滝の小屋は0234-72-5886、定員30名です。", p, data=data, tool_texts=[tool])
    assert res.ok, res.violations
    bad = check_answer("大平山荘は0234-11-2222、定員40名です。", p, data=data, tool_texts=[tool])
    assert {"phone", "count", "name"} <= set(bad.kinds)


# 検索の語の取りこぼしの補い（獅子ヶ鼻湿原のトイレ）


def _h(doc: str, text: str):
    return hit(doc=doc, heading=(doc,), text=text, context="")


def test_focus_terms():
    assert focus_terms("獅子ヶ鼻湿原のトイレ施設") == ["獅子ヶ鼻湿原", "トイレ"]
    assert focus_terms("丸池様の水が青い理由") == ["丸池様"]


def test_hit_with_all_terms_on_one_line_is_promoted():
    hits = [
        _h("08", "| 名称 | トイレ・駐車場 |\n| 獅子ヶ鼻湿原 | 駐車場100台 |"),
        _h("03", "獅子ヶ鼻湿原の植生"),
        _h("04", "獅子ヶ鼻湿原の沿革"),
        _h("06", "出つぼ"),
        _h("12", "データ"),
        _h("11", "中島台（獅子ヶ鼻湿原）一帯は…駐車場脇にトイレがあります。"),
    ]
    out = promote_covering_hit(hits, 5, ["獅子ヶ鼻湿原にトイレはあるか"])
    assert [h.doc for h in out] == ["08", "03", "04", "06", "11"]
    # 上位にそろう行があれば何もしない／語が1つのクエリは対象外
    assert promote_covering_hit(hits[:5] + hits[5:], 5, ["丸池様"]) == hits[:5]


class DeepStore(FakeStore):
    def __init__(self, hits):
        super().__init__()
        self.hits = hits

    def search(self, queries, top_k=None):
        self.search_calls.append((list(queries), top_k))
        return SearchResult(hits=self.hits[:top_k])


def test_search_tool_swaps_in_the_covering_hit():
    hits = [_h(f"0{i}", "獅子ヶ鼻湿原の話") for i in range(1, 6)] + [
        _h("11", "中島台（獅子ヶ鼻湿原）一帯は駐車場脇にトイレがあります。")
    ]
    store = DeepStore(hits)
    out = run_search(ToolContext(store=store, settings=Settings()), queries=["獅子ヶ鼻湿原のトイレ"])
    assert [h["doc"] for h in out["hits"]] == ["01", "02", "03", "04", "11"]
    assert [c[1] for c in store.search_calls] == [5, 10]
    # 無効にできる
    store2 = DeepStore(hits)
    out2 = run_search(
        ToolContext(store=store2, settings=Settings(search_promote_pool=0)), queries=["獅子ヶ鼻湿原のトイレ"]
    )
    assert [h["doc"] for h in out2["hits"]][-1] == "05" and len(store2.search_calls) == 1


# 評価器は差し替え後の本文で言い切りを数える


def test_e2e_runner_uses_the_replaced_answer():
    import asyncio

    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "eval"))
    import e2e_runner as R

    events = [
        {"event": "token", "data": {"text": "滝の小屋に泊まれます。"}},
        {
            "event": "answer_replace",
            "data": {"text": "滝の小屋に泊まれると記載されています。", "reasons": ["assertion"]},
        },
        {"event": "done", "data": {"finish_reason": "stop", "citations": []}},
    ]

    async def stream(messages):
        for e in events:
            yield e

    t = asyncio.run(R.run_question({"id": "X01", "type": "A", "question": "…"}, stream))
    assert t["answer"] == "滝の小屋に泊まれると記載されています。"
    assert t["streamed_answer"] == "滝の小屋に泊まれます。"
    assert t["answer_replace_reasons"] == ["assertion"]
    assert R.e4c_violations(t) == []
    assert R.compute_metrics([t])["aux"]["answer_replaced"] == {"X01": ["assertion"]}


def test_out_of_scope_place_hint_without_the_name_is_dropped(groups):
    """例: 所在地の文を落としても「湯沢市の観光協会へ」が残った。根拠に無い市町村名の文も落とす。"""
    s = TurnSources(
        tool_texts=['{"hits": [{"chunk_text": "遊佐町・にかほ市の宿泊施設"}]}'],
        user_text="銀山温泉の旅館の空室を教えて",
    )
    text = (
        "銀山温泉は鳥海国定公園のナレッジの対象外です。"
        "予約は湯沢市の観光協会へお問い合わせください。にかほ市の宿ならご案内できます。"
    )
    check = check_turn_answer(text, s, name_groups=groups)
    assert [(v.kind, v.span) for v in check.violations] == [("out_of_scope", "湯沢市")]
    fixed, _ = repair_deterministic(text, check, s, name_groups=groups)
    # 落とした文にあった「一次情報への問い合わせ」の案内は、場所を書かない定型で残す
    assert fixed == (
        "銀山温泉は鳥海国定公園のナレッジの対象外です。"
        "最新の情報は、公式の観光案内など一次情報でご確認ください。にかほ市の宿ならご案内できます。"
    )


def test_out_of_scope_prefecture_guess_is_dropped(groups):
    """例:「岩木山は青森県・秋田県にまたがる山なので、…一次情報でご確認ください」。"""
    s = TurnSources(tool_texts=['{"hits": [{"chunk_text": "鳥海山は秋田県と山形県にまたがる"}]}'], user_text=IWAKI)
    text = (
        "岩木山は本ナレッジの対象外です。"
        "岩木山は青森県・秋田県にまたがる山なので、青森県の観光協会などの一次情報でご確認ください。"
    )
    check = check_turn_answer(text, s, name_groups=groups)
    fixed, _ = repair_deterministic(text, check, s, name_groups=groups)
    assert fixed == "岩木山は本ナレッジの対象外です。最新の情報は、公式の観光案内など一次情報でご確認ください。"
    assert check_turn_answer(fixed, s, name_groups=groups).ok


def test_park_side_place_names_are_not_speculation(groups):
    """例: 「ナレッジは鳥海国定公園（…酒田市・にかほ市…）に限られ、岩木山は確認できませんでした」を落とした。"""
    s = TurnSources(tool_texts=['{"hits": [{"chunk_text": "酒田市・にかほ市・遊佐町"}]}'], user_text=IWAKI)
    text = (
        "岩木山はナレッジの対象外です。手元の資料は鳥海国定公園（遊佐町・酒田市・にかほ市周辺）の案内に"
        "限られており、岩木山の登山ルートは確認できませんでした。"
    )
    assert check_turn_answer(text, s, name_groups=groups).ok


def test_second_declaration_with_a_guess_is_dropped_not_repeated(groups):
    s = TurnSources(tool_texts=["{}"], user_text=IWAKI)
    text = "岩木山はナレッジの対象外です。岩木山は青森県の山で、鳥海国定公園の範囲外です。"
    check = check_turn_answer(text, s, name_groups=groups)
    fixed, _ = repair_deterministic(text, check, s, name_groups=groups)
    assert fixed == "岩木山はナレッジの対象外です。"


def test_dedupe_repeated_answer():
    from app.usecases.chat_turn.answer_repair import dedupe_repeated_answer

    a = "万助小屋の定員は約30名と記載されています（出典: 05_歴史文化観光.md > 山小屋）。"
    assert dedupe_repeated_answer(a + "\n\n" + a) == a
    assert dedupe_repeated_answer(a + a) == a
    two = a + "\n\n予約は不要です。"
    assert dedupe_repeated_answer(two) == two


# 位置の関係の言い方（「管理棟付近の」）

from app.usecases.answer_check import drop_relation_phrase, relation_violations

FACILITY_TEXT = json.dumps(
    {
        "hits": [
            {
                "doc": "04_主要景勝地.md",
                "heading_path": ["獅子ヶ鼻湿原", "現地の設備"],
                "chunk_text": "- **トイレ**：獅子ヶ鼻湿原のトイレは、入口の駐車場脇にあります。\n"
                "- **中島台管理棟**：歩道入口にあり、5月〜11月は管理人が常駐します。",
            },
        ]
    },
    ensure_ascii=False,
)


@pytest.mark.parametrize(
    "sentence,span,fixed",
    [
        (
            "トイレは入口の駐車場脇、管理棟付近にあります（出典: 04_主要景勝地.md）。",
            "管理棟付近",
            "トイレは入口の駐車場脇にあります（出典: 04_主要景勝地.md）。",
        ),
        ("管理棟付近のトイレをご利用ください。", "管理棟付近", "トイレをご利用ください。"),
        ("トイレは入口（管理棟付近）にあります。", "管理棟付近", "トイレは入口にあります。"),
        ("トイレは管理棟の隣にあります。", "管理棟の隣", None),  # 唯一の場所の言い方 → 外せない（文は残す）
    ],
)
def test_ungrounded_relation_is_found_and_dropped(sentence, span, fixed):
    assert relation_violations(sentence, FACILITY_TEXT) == [span]
    assert drop_relation_phrase(sentence, span) == fixed


@pytest.mark.parametrize(
    "sentence",
    [
        "トイレは駐車場の近くにあります。",  # トイレと駐車場が同じ行にある
        "管理棟は歩道入口の近くにあります。",  # 管理棟と入口が同じ行にある
        "管理人が常駐しています。",  # 関係の語が無い
        "所在地は象潟町横岡です。",  # 地名の「横」
        "近くに売店はありません。",  # 目印が無い
    ],
)
def test_grounded_or_unrelated_phrases_pass(sentence):
    assert relation_violations(sentence, FACILITY_TEXT) == []


def test_relation_without_a_clear_subject_is_not_flagged():
    assert relation_violations("管理棟の奥へ進みます。", FACILITY_TEXT) == []


def test_relation_in_a_source_line_with_the_subject_passes():
    faq = json.dumps(
        {"hits": [{"chunk_text": "| トイレは？ | 入口（駐車場脇・管理棟付近）にある。 |"}]}, ensure_ascii=False
    )
    assert relation_violations("トイレは管理棟付近にあります。", faq) == []


@pytest.mark.asyncio
async def test_repair_drops_only_the_relation_phrase(data, groups):
    text = (
        "獅子ヶ鼻湿原のトイレは、入口の駐車場脇、管理棟付近にあります（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。"
        "遊歩道の途中にはありません。"
    )
    sources = TurnSources(tool_texts=[FACILITY_TEXT], user_text="トイレはどこにありますか")
    check = check_turn_answer(text, sources, name_groups=groups)
    assert check.kinds == ["relation"]
    fixed, reasons = await repair_turn_answer(text, sources, data=data)
    assert reasons == ["relation"]
    assert fixed == (
        "獅子ヶ鼻湿原のトイレは、入口の駐車場脇にあります（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。"
        "遊歩道の途中にはありません。"
    )


# 本文（主題と目印が同じ行の隣り合う2文に分かれている）
AGARIKO_TEXT = json.dumps(
    {
        "hits": [
            {
                "doc": "15_獅子ヶ鼻湿原フィールドガイド.md",
                "heading_path": ["5. 見どころの解説", "5.5 あがりこ大王と「あがりこ」の森（指定地外）"],
                "chunk_text": "- **あがりこ女王**：1本の木から10数本の幹が出ているブナ。鳥海マリモ観察ポイントの近くにあり、"
                "近年の人気スポットです［N15-02］。",
            },
        ]
    },
    ensure_ascii=False,
)
S032_FIRST = (
    "あがりこ女王は、秋田県にかほ市象潟町横岡字中島岱の**獅子ヶ鼻湿原**内、"
    "**鳥海マリモ観察ポイントの近く**にあるブナです。"
)


def test_relation_split_over_two_sentences_of_one_source_line_passes():
    assert relation_violations(S032_FIRST, AGARIKO_TEXT) == []


@pytest.mark.parametrize(
    "sentence",
    [
        "あがりこ女王は鳥海マリモの近くにあります。",  # 目印の芯（観察ポイントを外した名詞）
        "あがりこ女王は鳥海マリモ観察ポイント付近にあります。",  # 同じ関係の言い換え
    ],
)
def test_relation_with_the_core_noun_or_a_synonym_passes(sentence):
    assert relation_violations(sentence, AGARIKO_TEXT) == []


def test_relation_across_different_source_lines_is_still_flagged():
    assert relation_violations("あがりこ女王は管理棟の近くにあります。", AGARIKO_TEXT) == ["管理棟の近く"]


def test_relation_phrase_inside_emphasis_is_removed_with_the_marks():
    assert drop_relation_phrase(S032_FIRST, "鳥海マリモ観察ポイントの近く") == (
        "あがりこ女王は、秋田県にかほ市象潟町横岡字中島岱の**獅子ヶ鼻湿原**内にあるブナです。"
    )


@pytest.mark.asyncio
async def test_relation_never_drops_the_whole_sentence(data, groups):
    """外すと文が崩れる関係の語句は、文ごと残す（位置の関係は軽い違反）。"""
    text = "トイレは管理棟の隣にあります（出典: 04_主要景勝地.md > 獅子ヶ鼻湿原 > 現地の設備）。"
    sources = TurnSources(tool_texts=[FACILITY_TEXT], user_text="トイレはどこにありますか")
    assert check_turn_answer(text, sources, name_groups=groups).kinds == ["relation"]
    got = await repair_turn_answer(text, sources, data=data)
    assert got is None or got[0] == text


# 出典の接地（本文の「正本は 05_歴史文化観光.md」を出典のように書き写した）

from app.usecases.answer_check import citation_violations, doc_mentions, fix_citations, retrieved_sources

H02_TOOLS = [
    json.dumps(
        {
            "hits": [
                {
                    "doc": "10_事業者ガイド受入体制.md",
                    "heading_path": ["3. 拠点施設"],
                    "chunk_text": "| 鉾立山荘（鉾立） | 宿泊。1泊2,200円。**料金・定員の正本は `05_歴史文化観光.md`** |",
                },
                {
                    "doc": "04_主要景勝地.md",
                    "heading_path": ["鉾立展望台と奈曽渓谷"],
                    "chunk_text": "日本海と奈曽渓谷を一望でき、晴天時には飛島や男鹿半島も望めます（`02_地形地質.md` 参照）。",
                },
            ]
        },
        ensure_ascii=False,
    )
]


def test_retrieved_sources_are_the_hit_docs_not_docs_named_in_the_text():
    got = retrieved_sources(H02_TOOLS)
    assert set(got) == {"10_事業者ガイド受入体制.md", "04_主要景勝地.md"}
    assert got["10_事業者ガイド受入体制.md"] == [("3. 拠点施設",)]


def test_doc_mentions_forms():
    found = [d for d, _, _ in doc_mentions("05編と第4編、`10_事業者ガイド受入体制.md`、15編、主要景勝地")]
    assert found == [
        "05_歴史文化観光.md",
        "04_主要景勝地.md",
        "10_事業者ガイド受入体制.md",
        "15_獅子ヶ鼻湿原フィールドガイド.md",
        "04_主要景勝地.md",
    ]


@pytest.mark.parametrize(
    "text,fixed",
    [
        # 地の文の括弧（実例 followup-final）→ 括弧ごと
        (
            "ナレッジ（正本は `05_歴史文化観光.md`、令和8年度のにかほ市・由利本荘市公表に基づく）では、1泊2,200円と記載されています"
            "（出典: 10_事業者ガイド受入体制.md > 3. 拠点施設）。",
            "ナレッジでは、1泊2,200円と記載されています（出典: 10_事業者ガイド受入体制.md > 3. 拠点施設）。",
        ),
        # 実例 items-1247-final
        (
            "ナレッジ（05編を正本とする10編の整理）では、1泊2,200円と記載されています。",
            "ナレッジでは、1泊2,200円と記載されています。",
        ),
        # 出典の括弧の1項目だけ
        (
            "飛島も望めます（出典: 04_主要景勝地.md > 鉾立展望台と奈曽渓谷／02_地形地質.md > 奈曽渓谷）。",
            "飛島も望めます（出典: 04_主要景勝地.md > 鉾立展望台と奈曽渓谷）。",
        ),
        # 出典が接地していない編だけ → 括弧ごと
        ("1泊2,200円です（出典: 05_歴史文化観光.md > 7. 山小屋）。", "1泊2,200円です。"),
        # 出典だけの行 → 行ごと
        ("1泊2,200円です。\n出典: 05_歴史文化観光.md > 7. 山小屋\n以上です。", "1泊2,200円です。\n以上です。"),
        # 地の文 → 「ナレッジ」
        ("詳しくは05編に記載があります。", "詳しくは公園の資料に記載があります。"),
        # 返った編だが見出しが結果に無い → その編の見出しに
        (
            "飛島も望めます（出典: 04_主要景勝地.md > 鉾立展望台 > 眺望）。",
            "飛島も望めます（出典: 04_主要景勝地.md > 鉾立展望台と奈曽渓谷）。",
        ),
    ],
)
def test_ungrounded_citations_are_fixed(text, fixed):
    assert citation_violations(text, retrieved_sources(H02_TOOLS))
    out, kinds_ = fix_citations(text, H02_TOOLS)
    assert out == fixed and kinds_
    assert not citation_violations(out, retrieved_sources(H02_TOOLS))


@pytest.mark.parametrize(
    "text",
    [
        "1泊2,200円と記載されています（出典: 10_事業者ガイド受入体制.md > 3. 拠点施設）。",
        "（出典: 04_主要景勝地.md > 鉾立展望台と奈曽渓谷）",
        "10編によると1泊2,200円です。",
        "見出しの省略形も通す（出典: 10_事業者ガイド受入体制.md > 3. 拠点）。",
        "出典の無い文。",
    ],
)
def test_grounded_citations_pass(text):
    assert not citation_violations(text, retrieved_sources(H02_TOOLS))
    assert fix_citations(text, H02_TOOLS) == (text, [])


def test_heading_with_parentheses_is_matched_whole():
    tools = [
        json.dumps(
            {
                "hits": [
                    {
                        "doc": "01_公園概要.md",
                        "heading_path": ["利用の状況", "施設別の利用者数（参考値・公園全体の統計とは別枠）"],
                    }
                ]
            },
            ensure_ascii=False,
        )
    ]
    text = "（出典: 01_公園概要.md > 利用の状況 > 施設別の利用者数（参考値・公園全体の統計とは別枠））"
    assert not citation_violations(text, retrieved_sources(tools))


@pytest.mark.asyncio
async def test_repair_turn_answer_reports_the_citation_fix(data):
    text = (
        "鉾立山荘は1泊2,200円と記載されています（出典: 10_事業者ガイド受入体制.md > 3. 拠点施設／"
        "05_歴史文化観光.md > 7. 山小屋）。年度により変わるため、最新情報をご確認ください。"
    )
    s = TurnSources(tool_texts=H02_TOOLS, user_text="鉾立山荘の宿泊料金を教えてください")
    out = await repair_turn_answer(text, s, data=data)
    assert out is not None
    fixed, reasons = out
    assert reasons == ["citation"] and "05_" not in fixed and "10_事業者ガイド受入体制.md > 3. 拠点施設" in fixed


@pytest.mark.asyncio
async def test_stream_replaces_an_answer_citing_a_doc_not_retrieved():
    store = FakeStore(
        SearchResult(
            hits=[
                hit(
                    doc="10_事業者ガイド受入体制.md",
                    heading=("3. 拠点施設",),
                    text="鉾立山荘 1泊2,200円。料金の正本は `05_歴史文化観光.md`",
                    context="",
                )
            ]
        )
    )
    answer = (
        "鉾立山荘は1泊2,200円と記載されています（出典: 05_歴史文化観光.md > 7. 山小屋）"
        "（出典: 10_事業者ガイド受入体制.md > 3. 拠点施設）。最新情報をご確認ください。"
    )
    llm = ScriptedChatModel(
        script=[
            {"tool_calls": [{"name": "search_knowledge", "id": "s1", "args": {"queries": ["鉾立山荘の宿泊料金"]}}]},
            {"content": answer},
        ]
    )
    events = await collect(
        messages=[{"role": "user", "content": "鉾立山荘の宿泊料金は？"}],
        llm=llm,
        store=store,
        settings=Settings(caveats_enabled=False),
    )  # 出典の直しだけを見る（注意は別のテスト）
    rep = only(events, "answer_replace")
    assert rep and rep[-1]["reasons"] == ["citation"] and "05_" not in rep[-1]["text"]
    assert [c["doc"] for c in only(events, "done")[0]["citations"]] == ["10_事業者ガイド受入体制.md"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user_text",
    [
        "午後は温泉にして。丸池様の水はなぜ青いの？",
        "Make the afternoon an onsen. Why is the water of Maruike blue?",
    ],
)
async def test_separate_question_clause_searches_after_plan(user_text, store_parking):
    """要望の後の別節質問も検索経路に戻す。"""
    llm = ScriptedChatModel(
        script=[
            {
                "tool_calls": [
                    {
                        "name": "plan_day",
                        "id": "p1",
                        "args": {
                            "date_text": "10月18日",
                            "interest_changes": [
                                {
                                    "tag": "onsen",
                                    "direction": "like",
                                    "strength": "strong",
                                    "evidence": "温泉" if user_text.startswith("午後") else "onsen",
                                }
                            ],
                        },
                    }
                ]
            },
            FACT_STEP,
            {"content": "獅子ヶ鼻湿原の駐車場は100台（無料）と記載されています。"},
        ]
    )
    turn = pturn()
    turn.plan_state = state(DAY)
    events = await collect(
        messages=[{"role": "user", "content": user_text}], llm=llm, store=store_parking, plan_turn=turn
    )
    assert [e["tool"] for e in only(events, "tool_start")] == ["plan_day", "search_knowledge"]
    names = [[t["function"]["name"] for t in (tools or [])] for tools in llm.seen_tools]
    assert names[1] == ["search_knowledge", "grep_knowledge"]


@pytest.mark.parametrize("name", ["牛渡川", "胴腹滝", "Ushiwatari River"])
def test_search_name_grounding_is_separate_from_facts(name):
    sources = TurnSources(name_text=f"{name}のトイレ")
    result = check_turn_answer(f"{name}: トイレは確認できません。", sources, name_groups=((name,),))
    assert "name" not in result.kinds


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "query"),
    [
        ("元滝伏流水はトイレの記載があります。牛渡川・胴腹滝は確認できませんでした。", "牛渡川のトイレ 胴腹滝のトイレ"),
        (
            "Toilets at Ushiwatari River and Dobara Falls are not confirmed in the materials.",
            "Ushiwatari River toilets Dobara Falls toilets",
        ),
    ],
)
async def test_j1_place_answer_keeps_body(data, text, query):
    sources = TurnSources(tool_texts=["元滝伏流水: トイレあり"], user_text="トイレってある？", name_text=query)
    result = await repair_turn_answer(text, sources, data=data)
    assert (result[0] if result else text) == text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "empty"),
    [
        ("出典: 04_主要景勝地.md", "手元の資料では確認できませんでした。"),
        ("Sources: 04_landmarks.md", "I could not confirm this in the available materials."),
    ],
)
async def test_citation_only_repair_returns_nonempty_fallback(data, text, empty):
    from app.usecases.chat_turn.answer_repair import _repair_turn_answer

    # A citation-only response also needs a body when no factual violation is found.
    result = await _repair_turn_answer(text, TurnSources(), data=data, empty_text=empty)
    assert result is not None and result[0] == empty


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("body", "citation"),
    [
        ("大平山荘のトイレは確認できませんでした。", "出典: 資料 > 設備"),
        ("Toilets at 大平山荘 could not be confirmed.", "Sources: Materials > Facilities"),
    ],
)
async def test_name_repair_restores_body_instead_of_only_citation(data, monkeypatch, body, citation):
    from app.usecases import chat_turn
    from app.usecases.chat_turn import answer_repair

    monkeypatch.setattr(answer_repair, "fix_citations", lambda text, tools: (text, []))
    original = body + "\n" + citation
    result = await answer_repair._repair_turn_answer(original, TurnSources(), data=data)
    assert result is not None and result[0] == original
    assert result[1] == ["name"]


# 実在の名前を「作った地名」として消さない


def _names(text, data, groups, user="おすすめのランチってどこ？"):
    from dataclasses import replace

    from app.usecases.answer_check import check_turn_answer, known_place_names

    s = replace(src(user=user), name_text=known_place_names(data))
    return [v for v in check_turn_answer(text, s, name_groups=groups).violations if v.kind == "name"]


@pytest.mark.parametrize(
    "text",
    [
        "おすすめは、鳥海温泉 遊楽里(日帰りプラン)です。",
        "おすすめは、鳥海温泉 遊楽里（日帰りプラン）です。",
        "象潟・九十九島 周遊がおすすめです。",
        "象潟・九十九島がおすすめです。",
        "Try Chokai Onsen Yurari Day Plan.",
    ],
)
def test_real_names_with_parens_and_area_are_grounded(data, groups, text):
    assert _names(text, data, groups) == []


def test_invented_name_is_still_a_violation(data, groups):
    assert _names("近くの大平山荘も便利です。", data, groups)


def test_name_only_violation_keeps_head_sentence_when_next_depends_on_it(groups):
    from app.usecases.answer_check import TurnCheck, TurnViolation, repair_deterministic

    text = "おすすめは、作り話亭です。入浴と食事で、10:00〜15:00の案内です。"
    check = TurnCheck(violations=[TurnViolation("name", "作り話亭", 0)])
    out, _ = repair_deterministic(text, check, src(), name_groups=groups)
    assert out == text
    check = TurnCheck(violations=[TurnViolation("name", "作り話亭", 0)])
    out, _ = repair_deterministic("作り話亭です。ほかにも、遊佐町があります。", check, src(), name_groups=groups)
    assert out == "ほかにも、遊佐町があります。"
