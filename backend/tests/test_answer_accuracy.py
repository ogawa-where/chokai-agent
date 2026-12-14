"""答えの事実の誤り（eval/stage2/fact_audit.md）への対策。

- 「ナレッジに無い」の裏取り（S005 喫煙・E02 桑ノ木台湿原のガイド料）: コードが1回だけ探し、新しい根拠があれば書き直す
- 地域の取り違え（S047 秋田県の獅子ヶ鼻湿原に山形県側の通報先）: 照合で落とす／定型の1文にする
- 噴火警戒レベルの言い過ぎ（S043 山麓もレベル3で中止）: gate_rules のレベルに直す

ナレッジの行は実ファイル（chokai_knowledge）を読む。LLM はフェイク。
"""
from __future__ import annotations

import json

import pytest
from langchain_core.messages import ToolMessage

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.knowledge import SearchResult
from app.usecases.answer_check import (
    REGION_EMERGENCY_POINTER,
    RegionScope,
    TurnSources,
    absence_sentences,
    check_turn_answer,
    fact_name_groups,
    region_violations,
    repair_deterministic,
    scoped_phones,
)
from app.usecases.chat_turn.sources import foothill_stop_level, region_scope, subject_sites
from app.usecases.tools import recheck_lines, recheck_topic_terms
from tests.chat_fakes import ScriptedChatModel, collect, kinds, only
from tests.test_tools import FakeStore, hit


@pytest.fixture(scope="module")
def data():
    return get_planning_data()


@pytest.fixture(scope="module")
def groups(data):
    return fact_name_groups(data)


# --- 「無い」と述べた文 ---------------------------------------------------------

S005_Q = "森の中でタバコを吸ってもいいですか"
S005_ANSWER = (
    "ナレッジに「喫煙」そのものの明確な禁止規定は見つかりませんでしたが、火気に関するルールは確認できます。\n\n"
    "- 特別保護地区では**たき火・火入れは許可制**と記載されています"
    "（出典: 07_保全管理と防災・利用ルール.md > 来訪者が守るルール）。\n\n"
    "ただし、タバコ（喫煙）が森林内で一律に禁止されているかどうかは、手元の資料では確認できませんでした。"
)
S005_REWRITTEN = (
    "獅子ヶ鼻湿原の来訪者向けのルールでは、喫煙について「森の中は禁煙」と記載されています"
    "（出典: 15_獅子ヶ鼻湿原フィールドガイド.md > 8. 利用ルール）。"
)
E02_Q = ("桑ノ木台湿原に行きたいのですが、シャトルバスはいつ運行していて予約はどうすればいいですか。"
         "歩くとどれくらいかかるかと、ガイドをお願いする場合の料金も知りたいです。")
E02_ABSENCE = ["桑ノ木台湿原専用のガイド料金は、手元の資料では確認できませんでした。"]


def test_absence_sentences_finds_not_in_knowledge_claims():
    found = absence_sentences(S005_ANSWER)
    assert len(found) == 2 and "見つかりませんでした" in found[0]
    assert absence_sentences("岩木山は、鳥海国定公園のナレッジの対象外のため、お答えできません。") == []
    assert absence_sentences("営業は5月からと記載されています（最新は一次情報でご確認ください）。") == []
    for s in ("駐車場の記載はありません。", "料金は明示されていません。", "該当する記述は見当たりません。"):
        assert absence_sentences(s), s


def test_topic_terms_use_the_synonym_group():
    terms, grep_terms = recheck_topic_terms(S005_Q, absence_sentences(S005_ANSWER), [])
    assert {"喫煙", "禁煙", "タバコ"} <= set(terms)
    assert "円" not in terms  # 場所が無いと「円」は広すぎる
    terms, grep_terms = recheck_topic_terms(E02_Q, E02_ABSENCE, ["桑ノ木台湿原"])
    assert {"料金", "ガイド料", "円"} <= set(terms) and "円" not in grep_terms


def test_s005_recheck_finds_the_no_smoking_row():
    settings = Settings()
    terms, _ = recheck_topic_terms(S005_Q, absence_sentences(S005_ANSWER), [])
    lines = recheck_lines(settings, terms, [], question=S005_Q, absence=absence_sentences(S005_ANSWER),
                          already="")
    assert any(l["doc"].startswith("15_") and "禁煙" in l["line"] for l in lines)


def test_recheck_lines_skip_rows_already_returned():
    settings = Settings()
    terms, _ = recheck_topic_terms(S005_Q, absence_sentences(S005_ANSWER), [])
    first = recheck_lines(settings, terms, [], question=S005_Q, absence=[], already="")
    already = "\n".join(l["line"] for l in first)
    assert not any(l in recheck_lines(settings, terms, [], question=S005_Q, absence=[], already=already)
                   for l in first)


def test_e02_recheck_finds_the_guide_fee_in_place_sections(data, groups):
    settings = Settings()
    sites = subject_sites(E02_Q, data)
    assert [s.id for s in sites] == ["SITE-0009"]
    from app.usecases.placeless import _site_terms
    places = sorted({t for s in sites for t in _site_terms(s.name, groups)})
    terms, _ = recheck_topic_terms(E02_Q, E02_ABSENCE, places)
    lines = recheck_lines(settings, terms, places, question=E02_Q, absence=E02_ABSENCE, already="")
    assert any("7,700円" in l["line"] and "案内人の会" in l["line"] for l in lines)
    # 場所に触れていない節の行は使わない（御室参籠所の 7,700円 など）
    assert not any("御室" in l["line"] for l in lines)


# --- ターン全体（裏取り → 書き直し → answer_replace） ------------------------------

SEARCH_STEP = {"tool_calls": [{"name": "search_knowledge",
                               "args": {"queries": ["鳥海国定公園の森林での喫煙"]}, "id": "call_a"}]}


@pytest.mark.asyncio
async def test_absence_claim_triggers_one_recheck_and_rewrite():
    store = FakeStore(SearchResult(hits=[hit()]))
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": S005_ANSWER}, {"content": S005_REWRITTEN}])
    # 珍しい語の補い（search の結果に禁煙の行が入る）を切って、裏取りだけを確かめる
    events = await collect(messages=[{"role": "user", "content": S005_Q}], llm=llm, store=store,
                           settings=Settings(search_rare_term_max_docs=0, caveats_enabled=False))

    names = kinds(events)
    first_token = names.index("token")
    starts = only(events, "tool_start")
    assert [s["tool"] for s in starts] == ["search_knowledge", "grep_knowledge", "search_knowledge"]
    assert names.index("tool_start", first_token) > first_token  # 裏取りは本文を流したあと
    assert "喫煙" in starts[1]["pattern"]
    ends = only(events, "tool_end")
    assert ends[1]["hit_count"] >= 1 and "15_獅子ヶ鼻湿原フィールドガイド.md" in ends[1]["docs"]

    (replace,) = only(events, "answer_replace")
    assert "absence_recheck" in replace["reasons"]
    assert "森の中は禁煙" in replace["text"]
    # 書き直しの生成は、裏取りの結果（禁煙の行）を読んでいる・ツールは渡さない
    last = llm.seen_messages[-1]
    assert any(isinstance(m, ToolMessage) and "森の中は禁煙" in str(m.content) for m in last)
    assert llm.seen_tools[-1] is None
    assert len(llm.seen_messages) == 3  # 裏取りの書き直しは1回だけ
    (done,) = only(events, "done")
    assert done["tool_calls"] == 3
    assert any(c["doc"].startswith("15_") for c in done["citations"])


@pytest.mark.asyncio
async def test_no_rewrite_when_the_recheck_finds_nothing_new():
    # このターンのツール結果に、もう禁煙の行がある → 書き直さない（LLM は2回だけ）
    row = "| 喫煙 | 森の中は禁煙［N15-05］ |"
    store = FakeStore(SearchResult(hits=[hit(doc="15_獅子ヶ鼻湿原フィールドガイド.md",
                                             heading=("8. 利用ルール", "8.1 来訪者に伝えるルール"),
                                             text=row, context=row)]))
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": S005_ANSWER}, {"content": "使われない"}])
    settings = Settings(answer_check_enabled=False)
    events = await collect(messages=[{"role": "user", "content": S005_Q}], llm=llm, store=store,
                           settings=settings)
    # 裏取りの行は「既に返した行」を除くので、禁煙の行は新しくない（ナレッジの喫煙の行はこの1行だけ）
    assert [s["tool"] for s in only(events, "tool_start")][1:] == ["grep_knowledge", "search_knowledge"]
    replacements = only(events, "answer_replace")
    assert all(r["reasons"] == ["language_cleanup"] for r in replacements)
    assert len(llm.seen_messages) == 2
    assert "使われない" not in "".join(t["text"] for t in only(events, "token"))


@pytest.mark.asyncio
async def test_recheck_is_skipped_when_disabled_or_budget_is_gone():
    store = FakeStore(SearchResult(hits=[hit()]))
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": S005_ANSWER}, {"content": S005_REWRITTEN}])
    events = await collect(messages=[{"role": "user", "content": S005_Q}], llm=llm, store=store,
                           settings=Settings(absence_recheck_enabled=False))
    assert [s["tool"] for s in only(events, "tool_start")] == ["search_knowledge"]
    assert not any("absence_recheck" in r["reasons"] for r in only(events, "answer_replace"))

    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": S005_ANSWER}, {"content": S005_REWRITTEN}])
    events = await collect(messages=[{"role": "user", "content": S005_Q}], llm=llm, store=store,
                           settings=Settings(loop_max_tool_calls=1))
    assert all(s["tool"] != "grep_knowledge" for s in only(events, "tool_start"))
    assert not any("absence_recheck" in r["reasons"] for r in only(events, "answer_replace"))


# --- 地域の取り違え（S047） -----------------------------------------------------

S047_TOOL = json.dumps({"hits": [{
    "doc": "10_事業者ガイド受入体制.md", "heading_path": ["7. 受入環境", "7.6 医療機関・緊急連絡先"],
    "chunk_text": (
        "### 7.6 医療機関・緊急連絡先\n**山形県側（遊佐町・酒田市。遊佐鳥海観光協会公表）の通報先**。\n"
        "| 情報種別（山形県側） | 通報先 | 担当 |\n| --- | --- | --- |\n"
        "| **山形県側**：事件・事故、行方不明・道迷いによる捜索救助要請 | **110番** | 山形県警 酒田警察署 地域課 |\n"
        "| **山形県側**：ケガ・急病等による救助要請 | **119番** | 酒田地区消防本部 |\n"
        "| **山形県側**：熊出没通報 | 110番 または 0234-72-5882 | 遊佐町役場 産業課 農業振興係 |\n"
        "**秋田県側（にかほ市・由利本荘市）**：緊急通報は**110番／119番**。中島台管理棟 090-8202-2787\n"),
}]}, ensure_ascii=False)
S047_Q = "獅子ヶ鼻湿原で怪我をしたらどこに連絡すればいいですか"
S047_ANSWER = (
    "園内で怪我をした場合は、**119番（酒田地区消防本部）**に救助要請を出してください。"
    "ケガ・急病等による救助要請の担当は酒田地区消防本部で、必要に応じ酒田警察署・遊佐町・酒田市と連携します"
    "（出典: 10_事業者ガイド受入体制.md > 7. 受入環境 > 7.6 医療機関・緊急連絡先）。\n"
    "- クマを見たら → 0234-72-5882\n"
    "現地では中島台管理棟（090-8202-2787）にも連絡できます。\n"
)


def test_region_scope_of_the_question(data):
    assert region_scope(S047_Q, data).prefecture == "秋田県"
    assert region_scope("丸池様の駐車場はどこ？", data).prefecture == "山形県"
    assert region_scope("新山（鳥海山山頂）で怪我をしたら？", data) is None  # 県をまたぐ山頂
    assert region_scope("丸池様と元滝伏流水に行きたい", data) is None  # 2県
    assert region_scope("園内で怪我をしたらどこに連絡すればいいですか", data) is None


def test_s047_other_prefecture_contacts_are_flagged_and_removed(data, groups):
    region = region_scope(S047_Q, data)
    sources = TurnSources(tool_texts=[S047_TOOL], user_text=S047_Q, region=region)
    check = check_turn_answer(S047_ANSWER, sources, name_groups=groups)
    spans = {v.span for v in check.violations if v.kind == "region"}
    assert {"酒田地区消防本部", "酒田警察署", "0234-72-5882"} <= spans
    fixed, unresolved = repair_deterministic(S047_ANSWER, check, sources, name_groups=groups)
    assert not unresolved
    for bad in ("酒田", "0234-72-5882", "山形県警"):
        assert bad not in fixed
    assert "**119番**に救助要請" in fixed  # 括弧の補足だけ外して文は残す
    assert REGION_EMERGENCY_POINTER in fixed  # 文の中心が山形県側の担当 → 定型の1文
    assert "090-8202-2787" in fixed  # 秋田県側（現地）の連絡先は残す


def test_region_check_leaves_unscoped_and_explicit_answers_alone(data, groups):
    # 場所の分からない問いでは照合しない
    sources = TurnSources(tool_texts=[S047_TOOL], user_text="園内で怪我をしたら？")
    assert not [v for v in check_turn_answer(S047_ANSWER, sources, name_groups=groups).violations
                if v.kind == "region"]
    region = RegionScope("秋田県", ("丸池様",))
    assert region_violations("なお山形県側では、119番は酒田地区消防本部につながります。", region) == []
    assert region_violations("丸池様は遊佐鳥海観光協会へお問い合わせください。", region) == []
    assert region_violations("秋田県警やにかほ市消防本部につながる場合があります。", region) == []
    # 山形県の場所には、秋田県側の組織が当たる
    assert region_violations("にかほ市観光協会（0184-43-6608）へ。", RegionScope("山形県")) == [
        "にかほ市観光協会", "0184-43-6608"]


def test_scoped_phones_reads_the_prefecture_labels():
    phones = scoped_phones([S047_TOOL], "山形県")
    assert "0234-72-5882" in phones and "090-8202-2787" not in phones


# --- 噴火警戒レベル（S043） ------------------------------------------------------

S043_ANSWER = (
    "- 五合目以上のプログラムはすべて中止とされています。\n"
    "- 山麓のプログラム（元滝伏流水・丸池様・獅子ヶ鼻湿原・海辺）も、レベル3以上では中止の方向です。\n"
)
S043_TOOL = ("| 2 | 山麓（元滝伏流水・丸池様・獅子ヶ鼻湿原・海辺）のプログラムは個別判断で継続可 |\n"
             "| 4 | 高齢者等避難 | 山麓プログラムも**中止** |\n獅子ヶ鼻湿原はレベル3以上は即時退避")


def test_foothill_stop_level_comes_from_gate_rules(data):
    assert foothill_stop_level(data) == 4


def test_s043_foothill_level_is_corrected(groups):
    sources = TurnSources(tool_texts=[S043_TOOL], user_text="噴火警戒レベル3のときは？", foothill_stop_level=4)
    check = check_turn_answer(S043_ANSWER, sources, name_groups=groups)
    assert [(v.kind, v.span) for v in check.violations] == [("volcano", "レベル3")]
    fixed, _ = repair_deterministic(S043_ANSWER, check, sources, name_groups=groups)
    assert "レベル4以上では中止" in fixed
    assert "即時退避" in fixed  # 獅子ヶ鼻湿原の例外（ツール結果にある）を添える
    ok = "山麓（元滝伏流水・丸池様）のプログラムはレベル2・3では個別判断、レベル4で中止と記載されています。"
    assert not check_turn_answer(ok, sources, name_groups=groups).violations


def test_recheck_needed_respects_the_call_budget_and_the_char_slack():
    from app.usecases.chat_turn.recheck import RECHECK_CHAR_SLACK, recheck_needed

    settings = Settings()
    budget = settings.turn_budget_chars
    ok = {"tool_call_count": 4, "context_chars_used": budget + 500, "forced": True}  # 46問 E02 の形
    assert recheck_needed(S005_ANSWER, S005_Q, [], ok, settings, None)
    assert not recheck_needed(S005_ANSWER, S005_Q, [], {**ok, "tool_call_count": settings.loop_max_tool_calls},
                              settings, None)
    assert not recheck_needed(S005_ANSWER, S005_Q, [],
                              {**ok, "context_chars_used": budget + RECHECK_CHAR_SLACK + 1}, settings, None)
    assert not recheck_needed("丸池様は青く見えると記載されています。", S005_Q, [], ok, settings, None)
    assert not recheck_needed(S005_ANSWER, "岩木山でタバコを吸ってもいい？", [], ok, settings, None)  # 範囲外


@pytest.mark.parametrize("source", ["ナレッジ", "資料", "手元の資料"])
@pytest.mark.parametrize("particle", ["で", "では"])
@pytest.mark.parametrize("ending", ["確認できませんでした", "確認できない", "確認できなかった"])
def test_absence_detector_accepts_legacy_and_materials_wording(source, particle, ending):
    sentence = f"トイレの数は{source}{particle}{ending}。"
    assert absence_sentences(sentence) == [sentence]


def test_recheck_terms_exclude_materials_wording():
    terms, grep_terms = recheck_topic_terms(
        "トイレの数は？", ["トイレの数は手元の資料では確認できませんでした。"], []
    )
    assert not ({"ナレッジ", "資料", "手元"} & set(terms + grep_terms))

@pytest.mark.parametrize('question', [S005_Q, 'Are there toilets at Mototaki?'])
def test_recheck_reuses_identical_search_but_still_checks_original_lines(monkeypatch, question):
    from app.usecases import chat_turn
    from app.usecases.chat_turn import recheck
    settings = Settings()
    calls = []
    monkeypatch.setattr(recheck, 'recheck_lines', lambda *a, **kw: calls.append('lines') or [{'line': 'new evidence'}])
    monkeypatch.setattr(recheck, 'recheck_topic_terms', lambda *a, **kw: (['トイレ'], ['トイレ']))
    monkeypatch.setattr(recheck, 'recheck_search_hits', lambda *a, **kw: calls.append('search') or [])
    sources = [json.dumps({'queries': [question], 'hits': [{'chunk_text': 'old evidence'}]})]
    rc = recheck.run_recheck(question, ['確認できませんでした。'], sources, settings, None)
    assert calls == ['lines']
    assert rc.new_items == 1
    assert [c['name'] for c in rc.calls] == ['grep_knowledge']
    # Failed retrieval must be retried; a differently phrased query remains useful.
    for source in [{'queries': [question], 'hits': [], 'error': 'failed'}, {'queries': ['other query'], 'hits': []}]:
        calls.clear()
        rc = recheck.run_recheck(question, ['確認できませんでした。'], [json.dumps(source)], settings, None)
        assert calls == ['lines', 'search']

@pytest.mark.asyncio
async def test_same_query_search_not_repeated_after_answer_but_absence_repaired():
    store = FakeStore(SearchResult(hits=[hit()]))
    step = {'tool_calls': [{'name': 'search_knowledge', 'args': {'queries': [S005_Q]}, 'id': 'same'}]}
    llm = ScriptedChatModel(script=[step, {'content': S005_ANSWER}, {'content': S005_REWRITTEN}])
    events = await collect(messages=[{'role': 'user', 'content': S005_Q}], llm=llm, store=store,
                           settings=Settings(search_rare_term_max_docs=0, caveats_enabled=False))
    assert [s['tool'] for s in only(events, 'tool_start')] == ['search_knowledge', 'grep_knowledge']
    assert any('absence_recheck' in r['reasons'] and '森の中は禁煙' in r['text'] for r in only(events, 'answer_replace'))


def test_repair_absence_does_not_repeat_the_absence_phrase():
    """裏取りの返事が「…は確認できませんでした。確認できませんでした。」と重なっても、本文に重ねて入れない（実 LLM 確認）。"""
    from app.usecases.answer_check import repair_absence
    original = ('元滝伏流水の駐車場にはトイレがあると記載されています。月光川水系のサケ遡上・採捕見学については、'
                '手元の資料では確認できませんでした。\n\n当日は、現地案内でご確認ください。')
    reply = '月光川水系のサケ遡上・採捕見学については、手元の資料では確認できませんでした。手元の資料では確認できませんでした。'
    fixed = repair_absence(original, reply, '', '')
    assert fixed is None or fixed.count('手元の資料では確認できませんでした') == 1
    marked = original.replace('見学については、手元の資料では確認できませんでした。', '見学については、手元の資料では確認できませんでした。手元の資料では確認できませんでした。')
    fixed = repair_absence(marked, '[1] 月光川水系の見学については、手元の資料では確認できませんでした。\n[2] 手元の資料では確認できませんでした。', '', '')
    assert fixed is not None and fixed.count('手元の資料では確認できませんでした') == 1
