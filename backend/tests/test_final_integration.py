"""最終の組み込み: 連絡先の照合・安全上の注意・答えの言語・珍しい語の取りこぼしの補い。

- contact_check（fact_audit §4）: 通常の答えとプランのターンの事実の段落で、電話番号の持ち主の取り違え
  （D03・E06）と市町村名の字の誤り（S033）を決まった形で直し、answer_replace の理由に phone_owner・name_form
- caveats（fact_audit 3章）: ふつうの答えの末尾に注意を最大2件（S044 に場所を足した問い → GATE-SOLO-5、
  E04 → GATE-FERRY-2）。歴史の問い・場所の聞き返し・範囲外の問いには足さない
- 言語（fail64_analysis S062・S063）: 英語の問いには英語の指示・英語の定型文・"Caution:" の見出し
- 珍しい語（fail64_analysis 3章 a）: ナレッジの少数の編にしか出ない語は、その語を含む節を検索結果に入れる。
  閾値未満しか無いときは low_confidence として上位を返す
LLM はフェイク。ナレッジ・データは実物（chokai_knowledge/）。
"""
from __future__ import annotations

import json
from datetime import datetime

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.knowledge import SearchResult
from app.usecases.answer_check import (
    TurnSources,
    check_turn_answer,
    fact_name_groups,
    repair_deterministic,
    split_sentences,
)
from app.usecases.caveats import render_caveats, required_caveats
from app.usecases.chat_turn.answer_repair import repair_turn_answer
from app.usecases.chat_turn.constants import EMPTY_ANSWER, EMPTY_ANSWER_EN, NO_GROUNDED_ANSWER_EN
from app.usecases.contact_check import fix_contacts
from app.usecases.lang import EN, JA, answer_language, language_block, text_language
from app.usecases.placeless import PlacelessHint, asks_back
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.prompts import SYSTEM_PROMPT
from app.usecases.prompts.answer import BUDGET_INSTRUCTION_EN
from app.usecases.tools import ToolContext, rare_terms
from tests.chat_fakes import ScriptedChatModel, collect, kinds, only
from tests.planning_fakes import NOW, fair
from tests.test_tools import FakeStore, hit, run_search

OCT = datetime(2026, 10, 12, 10, 0, tzinfo=JST)


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


def search_step(q: str, cid: str = "s1") -> dict:
    return {"tool_calls": [{"name": "search_knowledge", "args": {"queries": [q]}, "id": cid}]}


def no_caveats(**kw) -> Settings:
    return Settings(caveats_enabled=False, **kw)


# ===========================================================================
# 1. 連絡先・固有名（contact_check の組み込み）
# ===========================================================================

D03 = ("ただし、正式名称が「太平山荘」なのか「大平山荘」なのかは表記ゆれのため、"
       "念のため遊佐鳥海観光協会(0234-72-5886)に確認されることをおすすめします。")
E06 = ("※運行期間・ダイヤ・運賃は年度により変わるため、最新情報はにかほ市観光協会(0184-43-2030)"
       "または象潟合同交通(0184-74-3071)にご確認ください。")
S033 = "なお、同じブナ林について、秋田県側のかほ市・中島台には「あがりこ」と呼ばれる奇形ブナ林があり"


def test_fix_contacts_real_spans():
    fixed, kinds_ = fix_contacts(D03)
    assert kinds_ == ["phone_owner"]
    assert "遊佐町役場企画課観光物産係(0234-72-5886)" in fixed and "遊佐鳥海観光協会" not in fixed
    fixed, kinds_ = fix_contacts(E06)
    assert kinds_ == ["phone_owner"]
    assert "にかほ市観光協会(0184-43-2030)" not in fixed
    assert "二次アクセス協議会事務局" in fixed and "象潟合同交通(0184-74-3071)" in fixed  # 正しい組はそのまま
    fixed, kinds_ = fix_contacts(S033)
    assert kinds_ == ["name_form"] and "秋田県側のにかほ市・中島台" in fixed
    assert fix_contacts("にかほ市観光協会（0184-43-6608）") == ("にかほ市観光協会（0184-43-6608）", [])


def _tools(*rows: str) -> str:
    return json.dumps({"hits": [{"doc": "10_事業者ガイド受入体制.md", "heading_path": ["1. 窓口"],
                                 "chunk_text": r} for r in rows]}, ensure_ascii=False)


@pytest.mark.asyncio
async def test_repair_turn_answer_reports_phone_owner_and_name_form(data):
    src = TurnSources(tool_texts=[_tools("遊佐町役場企画課観光物産係 0234-72-5886", "にかほ市 中島台")],
                      user_text="大平山荘は営業していますか")
    text = "大平山荘の営業は一次情報でご確認ください。" + D03
    fixed, reasons = await repair_turn_answer(text, src, data=data, settings=Settings())
    assert reasons == ["phone_owner"]
    assert "遊佐町役場企画課観光物産係(0234-72-5886)" in fixed
    fixed, reasons = await repair_turn_answer(
        "中島台は秋田県側のかほ市にあります（出典: 10_事業者ガイド受入体制.md > 1. 窓口）。", src, data=data,
        settings=Settings())
    assert reasons == ["name_form"] and "にかほ市" in fixed
    # 違反が無ければ None のまま
    assert await repair_turn_answer("遊佐町役場企画課観光物産係（0234-72-5886）へ。", src, data=data,
                                    settings=Settings()) is None


@pytest.mark.asyncio
async def test_stream_replaces_the_wrong_owner_e06():
    store = FakeStore(SearchResult(hits=[hit(doc="08_体験アクティビティ総覧.md", heading=("1.4 低山・湿原",),
                                             text="乗合タクシー 予約 0184-43-2030（象潟合同交通内）／象潟合同交通 0184-74-3071",
                                             context="")]))
    answer = "獅子ヶ鼻湿原へは乗合タクシーがあります（出典: 08_体験アクティビティ総覧.md > 1.4 低山・湿原）。" + E06
    llm = ScriptedChatModel(script=[search_step("獅子ヶ鼻湿原への乗合タクシー"), {"content": answer}])
    events = await collect(messages=[{"role": "user", "content": "獅子ヶ鼻湿原への乗合タクシーの予約先は？"}],
                           llm=llm, store=store, settings=no_caveats())
    (rep,) = only(events, "answer_replace")
    assert rep["reasons"] == ["phone_owner"]
    assert "にかほ市観光協会(0184-43-2030)" not in rep["text"] and "二次アクセス協議会事務局" in rep["text"]


@pytest.mark.asyncio
async def test_plan_turn_fact_paragraph_gets_the_contact_fix():
    store = FakeStore(SearchResult(hits=[hit(doc="08_体験アクティビティ総覧.md", heading=("1.4 低山・湿原",),
                                             text="| 獅子ヶ鼻湿原 | 駐車場100台（無料） | 予約 0184-43-2030 |",
                                             context="")]))
    msg = "今度の日曜、子どもと行きたい。獅子ヶ鼻湿原の駐車場は何台？"
    answer = ("獅子ヶ鼻湿原の駐車場は100台（無料）と記載されています（出典: 08_体験アクティビティ総覧.md）。"
              "最新情報はにかほ市観光協会(0184-43-2030)にご確認ください。")
    llm = ScriptedChatModel(script=[
        {"tool_calls": [{"name": "plan_day", "id": "p1", "args": {"date_text": "10月18日"}}]},
        search_step("獅子ヶ鼻湿原の駐車場の台数"), {"content": answer}])
    from datetime import date
    events = await collect(messages=[{"role": "user", "content": msg}], llm=llm, store=store,
                           plan_turn=PlanTurn(now=NOW, weather=fair(date(2026, 10, 18))))
    fact = only(events, "token")[-1]["text"]
    assert "100台" in fact and "にかほ市観光協会(0184-43-2030)" not in fact
    assert "二次アクセス協議会事務局" in fact
    assert "【注意】" not in "".join(t["text"] for t in only(events, "token"))  # プランのターンは注意を足さない


# ===========================================================================
# 2. 安全上の注意（caveats の組み込み）
# ===========================================================================

S044 = "獅子ヶ鼻湿原を一人で早朝に散策したいのですが"
E04 = "飛島に日帰りで行ってみたいのですが、船は1日に何便あって運賃はいくらですか。島では何が見られますか。"


def _store(doc="15_獅子ヶ鼻湿原フィールドガイド.md", text="獅子ヶ鼻湿原は中島台にある湿原です。"):
    return FakeStore(SearchResult(hits=[hit(doc=doc, heading=("1. 基本情報",), text=text, context="")]))


@pytest.mark.asyncio
async def test_s044_with_place_gets_solo5_caveat():
    answer = "獅子ヶ鼻湿原は中島台にある湿原です（出典: 15_獅子ヶ鼻湿原フィールドガイド.md > 1. 基本情報）。"
    llm = ScriptedChatModel(script=[search_step("獅子ヶ鼻湿原の早朝の散策"), {"content": answer}])
    events = await collect(messages=[{"role": "user", "content": S044}], llm=llm, store=_store(),
                           plan_turn=PlanTurn(now=OCT))
    assert kinds(events)[-2:] == ["answer_replace", "done"]
    (rep,) = only(events, "answer_replace")
    assert rep["reasons"] == ["caveat"]
    assert rep["text"].startswith(answer)
    lines = rep["text"].split("\n\n", 1)[1].splitlines()
    assert 1 <= len(lines) <= 2 and all(l.startswith("【注意】") for l in lines)
    assert any("単独入山の自粛" in l for l in lines)  # GATE-SOLO-5（15編 8.1）


@pytest.mark.asyncio
async def test_e04_gets_ferry2_caveat_and_merges_with_other_reasons():
    store = _store(doc="09_年間カレンダーと運行営業期間.md", text="飛島航路は10〜3月は1日1往復。")
    answer = ("飛島航路は10〜3月は1日1往復と記載されています（出典: 09_年間カレンダーと運行営業期間.md > 1. 基本情報）。"
              "必ず行けます。")
    llm = ScriptedChatModel(script=[search_step("飛島航路の便数と運賃"), {"content": answer}])
    events = await collect(messages=[{"role": "user", "content": E04}], llm=llm, store=store,
                           plan_turn=PlanTurn(now=OCT))
    (rep,) = only(events, "answer_replace")
    assert rep["reasons"] == ["assertion", "caveat"]
    after = [c.rule_id for c in required_caveats(E04, rep["text"], OCT, get_planning_data())]
    assert "GATE-FERRY-2" not in after  # 足したあとの本文にはもう要点がある
    assert any(r in rep["text"] for r in ("滞在", "島に泊"))
    assert "GATE-FERRY-2" in [c.rule_id for c in required_caveats(E04, answer, OCT, get_planning_data())]


@pytest.mark.asyncio
@pytest.mark.parametrize("question", [
    "獅子ヶ鼻湿原の名前の由来は？",  # 歴史・由来（行く話ではない）
    "岩木山に登りたいのですが、登山口はどこですか",  # 範囲外の対象
])
async def test_no_caveat_for_history_or_out_of_scope(question):
    answer = "ナレッジには由来の記載があります（出典: 15_獅子ヶ鼻湿原フィールドガイド.md > 1. 基本情報）。"
    llm = ScriptedChatModel(script=[search_step(question), {"content": answer}])
    events = await collect(messages=[{"role": "user", "content": question}], llm=llm, store=_store(),
                           plan_turn=PlanTurn(now=OCT))
    assert not any("caveat" in r["reasons"] for r in only(events, "answer_replace"))
    assert "【注意】" not in "".join(t["text"] for t in only(events, "token"))


@pytest.mark.asyncio
async def test_no_caveat_without_a_search():
    llm = ScriptedChatModel(script=[{"tool_calls": [{"name": "scope_note", "args": {"reason": "挨拶"}, "id": "n1"}]},
                                    {"content": "こんにちは。鳥海国定公園のご案内をします。"}])
    events = await collect(messages=[{"role": "user", "content": "こんにちは、明日一人で行く予定です"}], llm=llm,
                           store=_store(), plan_turn=PlanTurn(now=OCT))
    assert "answer_replace" not in kinds(events)


@pytest.mark.asyncio
async def test_no_caveat_on_the_placeless_clarification_turn():
    from app.usecases.chat_turn.caveat_notes import caveats_apply
    hint = PlacelessHint(topic="トイレ", places=["獅子ヶ鼻湿原", "鉾立"])
    assert not caveats_apply("一人で散策するけどトイレはどこ？", ["search_knowledge"], hint, [], Settings())
    assert caveats_apply(S044, ["search_knowledge"], None, [], Settings())


def test_caveats_render_in_english(data):
    cav = required_caveats(S044, "", OCT, data)
    out = render_caveats(cav, lang=EN)
    assert out.splitlines()[0].startswith("Caution: ")
    assert "【注意】" not in out and "確認先" not in out
    assert all(c.lead_en and c.lead_en in out for c in cav)
    assert not __import__("re").search(r"[ぁ-ゖァ-ヺ一-龯]", out)


# ===========================================================================
# 3. 答えの言語
# ===========================================================================

S062 = "What is Chokai marimo?"
S063 = "Is there parking at Shishigahana Wetland?"


@pytest.mark.parametrize("text,lang", [
    (S062, EN), (S063, EN), ("Is there parking at 獅子ヶ鼻湿原?", EN), ("주차장이 있나요?", EN),
    ("獅子ヶ鼻湿原に駐車場はありますか", JA), ("WiFiはありますか", JA), ("鳥海山 駐車場", JA), ("SUPの料金は？", JA),
])
def test_answer_language(text, lang):
    assert answer_language(text) == lang


def test_text_language_ignores_japanese_citations():
    ans = "Yes, there is free parking (Source: 15_獅子ヶ鼻湿原フィールドガイド.md > 3. 現地の設備)."
    assert text_language(ans) == EN
    assert split_sentences("Yes. It has about 100 spaces (Source: 15_獅子ヶ鼻湿原フィールドガイド.md > 3. 現地の設備). "
                           "Check Mt. Chokai news.") == [
        "Yes.", " It has about 100 spaces (Source: 15_獅子ヶ鼻湿原フィールドガイド.md > 3. 現地の設備).",
        " Check Mt. Chokai news."]


def test_system_prompt_no_longer_forces_japanese():
    assert "根拠に日本語で答えます" not in SYSTEM_PROMPT and "質問と同じ言語で答えます" in SYSTEM_PROMPT
    block = language_block()
    assert "Shishigahana Wetland" in block and "Chokai marimo" in block and "Agariko" in block
    assert "15_獅子ヶ鼻湿原フィールドガイド.md > 12. 外国語での表記" in block


@pytest.mark.asyncio
@pytest.mark.parametrize("question,answer", [
    (S062, "Chokai marimo is a rounded collection of mosses, not algae "
           "(Source: 15_獅子ヶ鼻湿原フィールドガイド.md > 1. 基本情報)."),
    (S063, "Yes. Shishigahana Wetland has a free parking lot with about 100 spaces "
           "(Source: 15_獅子ヶ鼻湿原フィールドガイド.md > 1. 基本情報). Please check the latest information."),
])
async def test_english_turn_gets_the_language_block_and_no_false_repairs(question, answer):
    store = _store(text="鳥海マリモはコケの集まり。駐車場あり（無料・約100台）。")
    llm = ScriptedChatModel(script=[search_step("獅子ヶ鼻湿原 駐車場"), {"content": answer}])
    events = await collect(messages=[{"role": "user", "content": question}], llm=llm, store=store,
                           plan_turn=PlanTurn(now=OCT))
    system = llm.seen_messages[0][0]
    assert isinstance(system, SystemMessage) and "## Answer language" in system.content
    assert "Shishigahana Wetland" in system.content
    assert "answer_replace" not in kinds(events)  # 照合が英語の本文を誤って直さない
    assert "".join(t["text"] for t in only(events, "token")) == answer


@pytest.mark.asyncio
async def test_japanese_turn_has_no_language_block():
    llm = ScriptedChatModel(script=[search_step("獅子ヶ鼻湿原 駐車場"), {"content": "駐車場があります。"}])
    await collect(messages=[{"role": "user", "content": "獅子ヶ鼻湿原の駐車場の場所の名前は？"}], llm=llm,
                  store=_store(), settings=no_caveats())
    assert "## Answer language" not in llm.seen_messages[0][0].content


@pytest.mark.asyncio
async def test_english_fallback_texts():
    # 本文が空 → 英語の定型文
    llm = ScriptedChatModel(script=[{"tool_calls": [{"name": "scope_note", "args": {"reason": "x"}, "id": "n1"}]},
                                    {"content": " "}])
    events = await collect(messages=[{"role": "user", "content": S063}], llm=llm, store=_store())
    assert "".join(t["text"] for t in only(events, "token")).strip() == EMPTY_ANSWER_EN
    assert EMPTY_ANSWER not in EMPTY_ANSWER_EN
    # 照合で本文がすべて落ちた → 英語の定型文
    store = _store(text="駐車場あり。")
    bad = "Call 0184-99-9999."
    llm = ScriptedChatModel(script=[search_step("駐車場"), {"content": bad}, {"content": bad}])
    events = await collect(messages=[{"role": "user", "content": S063}], llm=llm, store=store,
                           rewrite_llm=ScriptedChatModel(script=[{"content": bad}]), settings=no_caveats())
    (rep,) = only(events, "answer_replace")
    assert rep["text"] == NO_GROUNDED_ANSWER_EN


@pytest.mark.asyncio
async def test_english_budget_instruction():
    store = _store()
    steps = [search_step(f"q{i}", f"s{i}") for i in range(8)] + [{"content": "Here is what I found."}]
    llm = ScriptedChatModel(script=steps)
    await collect(messages=[{"role": "user", "content": S063}], llm=llm, store=store, settings=no_caveats())
    humans = [m.content for msgs in llm.seen_messages for m in msgs if isinstance(m, HumanMessage)]
    assert BUDGET_INSTRUCTION_EN in humans


def test_english_placeless_clarification():
    hint = PlacelessHint(topic="トイレ", places=["獅子ヶ鼻湿原", "鉾立"])
    q = hint.clarification(EN)
    assert q.startswith("Which place do you mean?") and "獅子ヶ鼻湿原 / 鉾立" in q
    assert asks_back("The toilets differ by place. Which place are you asking about?")
    assert asks_back(q)
    assert hint.clarification().startswith("どちらの場所")


def test_english_assertions_are_hedged_without_false_positives(data):
    groups = fact_name_groups(data)
    src = TurnSources(tool_texts=["{}"], user_text=S063)
    text = "The boardwalk is about 2.5 km. It is safe for children. You can definitely see Mt. Chokai. Is it safe?"
    check = check_turn_answer(text, src, name_groups=groups)
    assert check.kinds == ["assertion"] and len(check.violations) == 2
    fixed, unresolved = repair_deterministic(text, check, src, name_groups=groups)
    assert not unresolved
    assert fixed == ("The boardwalk is about 2.5 km. It is not necessarily safe for children. "
                     "You may be able to see Mt. Chokai. Is it safe?")
    for ok in ("It is not safe to walk after dark.", "Parking is free, with about 100 spaces.",
               "I couldn't confirm this in the materials I have."):
        assert check_turn_answer(ok, src, name_groups=groups).ok, ok


# ===========================================================================
# 4. 珍しい語の取りこぼしの補い・閾値未満の候補
# ===========================================================================


def test_rare_terms_from_the_question_and_queries():
    s = Settings()
    assert rare_terms(["喫煙 火気 禁止 ルール"], s)[0] == "喫煙"
    assert rare_terms(["獅子ヶ鼻湿原の森の中でタバコを吸ってもいいですか"], s) == ["喫煙"]  # 言い換えの組
    assert rare_terms(["獅子ヶ鼻湿原にニホンカモシカはいますか"], s) == ["ニホンカモシカ"]
    assert rare_terms(["子ども連れで獅子ヶ鼻湿原を歩けますか"], s) == ["子ども連れ"]
    # よく出る語・数＋助数詞・動詞は対象にしない
    assert rare_terms(["獅子ヶ鼻湿原を一人で早朝に散策したいのですが"], s) == []
    assert rare_terms(["獅子ヶ鼻湿原で団体で訪れる場合、事前の届出は必要ですか"], s) == []
    assert rare_terms(["喫煙"], Settings(search_rare_term_max_docs=0)) == []


def test_search_adds_the_rare_term_section_within_top_k():
    others = [hit(doc=f"0{i}_x.md", heading=(f"{i}. x",), text=f"火気の注意 {i}", context="") for i in range(1, 6)]
    store = FakeStore(SearchResult(hits=others))
    turn = PlanTurn(user_text="獅子ヶ鼻湿原の森の中でタバコを吸ってもいいですか")
    out = run_search(ToolContext(settings=Settings(), store=store, plan_turn=turn),
                     queries=["獅子ヶ鼻湿原 喫煙 ルール"])
    assert len(out["hits"]) == 5  # 件数は変えない（末尾を差し替える）
    assert out["hits"][0]["doc"] == "01_x.md"
    last = out["hits"][-1]
    assert last["doc"].startswith("15_") and "禁煙" in last["chunk_text"] and last["matched_term"] == "喫煙"
    assert last["heading_path"][-1].startswith("8.1")
    # 結果にすでにその語があれば足さない
    store = FakeStore(SearchResult(hits=[hit(text="| 喫煙 | 森の中は禁煙 |", context="")]))
    out = run_search(ToolContext(settings=Settings(), store=store, plan_turn=turn), queries=["喫煙"])
    assert len(out["hits"]) == 1 and "matched_term" not in out["hits"][0]


def test_no_hit_returns_low_confidence_candidates():
    low = [hit(doc="11_x.md", text="早朝・夕方は避ける", score=0.80), hit(doc="12_x.md", text="複数で行動", score=0.78),
           hit(doc="08_x.md", text="x", score=0.7), hit(doc="09_x.md", text="y", score=0.6)]
    store = FakeStore(SearchResult(hits=[], no_hit=True, low_hits=low,
                                   suggestion="grep_knowledge で『早朝』を試してください。"))
    out = run_search(ToolContext(settings=Settings(), store=store), queries=["一人で早朝に散策"])
    assert out["low_confidence"] is True and out["no_hit"] is False
    assert [h["doc"] for h in out["hits"]] == ["11_x.md", "12_x.md", "08_x.md"]  # top_k_retry 件まで
    assert "一致の弱い候補" in out["suggestion"] and "grep_knowledge" in out["suggestion"]
    # 閾値未満の候補も無ければ従来どおり no_hit
    out = run_search(ToolContext(settings=Settings(), store=FakeStore(SearchResult(hits=[], no_hit=True))),
                     queries=["一人で早朝に散策"])
    assert out["no_hit"] is True and out["hits"] == [] and "low_confidence" not in out


def test_store_keeps_low_hits_on_no_hit():
    """crud の search は no_hit のとき閾値未満の上位を low_hits に残す（hits は空のまま）。"""
    import inspect

    from app.catalog.knowledge_store import KnowledgeStore
    src = inspect.getsource(KnowledgeStore.search)
    assert "low_hits=hits" in src


def test_english_turn_block_uses_materials_wording():
    from app.usecases.chat_turn.prompt_blocks import english_turn_block

    assert "I couldn't confirm this in the materials I have" in english_turn_block()
