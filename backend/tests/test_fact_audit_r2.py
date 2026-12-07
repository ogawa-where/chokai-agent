"""答えの事実の検証・第2回（eval/stage2/fact_audit_r2.md §2・§4・§5）で見つかった後処理の不具合。

- absence_recheck が答え全体を書き直し、正しい行が落ちた（E06・S039・E03・H01）→ 「無い」と述べた文だけ差し替える
- 範囲外の定型文を答えの途中に差し込み、「そのため、」がつながらない（G04）→ 頭に置き、接続の語を外す
- 内部の ID が答えに出た（S023「CNT-0002」）→ 名前・電話番号に
- 電話番号の持ち主の直しで括弧が二重（S013）→ 短い名前・1つの括弧に
- 英語の答えの作った地名・日本語の断片（S063・S061）→ 括弧書きを外す

答えの本文は実際のトランスクリプト（final-46・shishigahana-final-64）から写した fixtures/fact_audit_r2.json。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.schemas.knowledge import SearchResult
from app.usecases.answer_check import (
    TurnSources,
    absence_indices,
    append_paragraph,
    check_turn_answer,
    english_place_vocabulary,
    fact_name_groups,
    fix_english_place_names,
    internal_id_table,
    missing_key_facts,
    parse_absence_repairs,
    repair_absence,
    repair_deterministic,
    replace_internal_ids,
    split_sentences,
)
from app.usecases.chat_turn.prompt_blocks import EN_NAME_RULES, english_turn_block
from app.usecases.chat_turn.recheck import recheck_instruction
from app.usecases.contact_check import fix_contacts, short_label
from app.usecases.prompts import SYSTEM_PROMPT
from tests.chat_fakes import ScriptedChatModel, collect, only
from tests.test_answer_accuracy import S005_ANSWER, S005_Q, SEARCH_STEP
from tests.test_tools import FakeStore, hit

FIX = json.loads((Path(__file__).parent / "fixtures" / "fact_audit_r2.json").read_text(encoding="utf-8"))


def body(answer: str) -> str:
    """末尾の安全上の注意（【注意】）を除いた本文。"""
    return answer.split("【注意】")[0].strip()


def others(text: str) -> list[str]:
    """無いと述べた文以外の文。"""
    idx = set(absence_indices(text))
    return [s for i, s in enumerate(split_sentences(text)) if i not in idx and s.strip()]


# --- 1. 「無い」と述べた文だけの差し替え ------------------------------------------------

E06_REPAIR = ("[1] 路線バスについては、乗合タクシーのほかに定期の路線バスは案内されていないと記載されています"
              "（出典: 15_獅子ヶ鼻湿原フィールドガイド.md > 2. 現地に着くまで > 2.2 乗合タクシー）。")


def test_e06_targeted_repair_keeps_every_other_sentence():
    original = FIX["E06"]["streamed_answer"]
    fixed = repair_absence(original, E06_REPAIR, "| 定期の路線バス | なし |")
    assert fixed is not None and "路線バスについては" in fixed
    assert "それ以外の路線バス等の詳細はナレッジでは確認できませんでした" not in fixed
    for s in others(original):
        assert s in fixed
    for fact in ("0184-74-3071", "指定地外", "日本一太いブナ", "幹回り7.62m"):
        assert fact in fixed


@pytest.mark.parametrize("qid", ["E06", "S039", "E03"])
def test_a_whole_rewrite_does_not_drop_the_original_lines(qid):
    """返事が答え全体の書き直し（実際の `answer`）でも、元の答えの行は落とさない。"""
    original = FIX[qid]["streamed_answer"]
    rewrite = body(FIX[qid]["answer"])
    assert missing_key_facts(original, absence_indices(original), rewrite)  # 書き直しでは落ちていた
    fixed = repair_absence(original, rewrite, "")
    # 新しい事実が無ければ元の本文のまま（None）、あれば元の本文＋段落
    result = fixed if fixed is not None else original
    assert not missing_key_facts(original, absence_indices(original), result)
    assert result.startswith(original.split("\n")[0])


def test_s039_keeps_the_direct_answer_and_encounter_guidance():
    original = FIX["S039"]["streamed_answer"]
    reply = "[1] 変更なし"
    assert repair_absence(original, reply, "") is None  # 直すものが無い → 元の本文のまま
    reply = ("[1] 中島台・獅子ヶ鼻湿原そのものへの入山規制は、2026年10月12日の確認では発表されていないと記載されています"
             "（出典: 15_獅子ヶ鼻湿原フィールドガイド.md > 10. 現況と、取り直すべき情報源 > 10.1 安全に関わる現況）。")
    fixed = repair_absence(original, reply, "2026年10月12日確認：入山規制の発表なし")
    assert fixed.startswith("はい、出ます。")
    for fact in ("後ずさり", "背中", "https://kumadas.net/", "目撃30件"):
        assert fact in fixed


def test_e03_keeps_the_booking_phone_and_cancellation_fees():
    original = FIX["E03"]["streamed_answer"]
    reply = ("[1] ※ 遊佐町鳥海山ガイドの料金は2024年3月1日現在の料金表の値です（出典: 10_事業者ガイド受入体制.md > "
             "2. ガイド組織と認定制度 > 2.3 遊佐町鳥海山ガイド（遊佐鳥海観光協会））。")
    fixed = repair_absence(original, reply, "2024年3月1日現在の料金表")
    for fact in ("0234-72-5666", "キャンセル料", "登山者8名につきガイド1名", "森林限界まで"):
        assert fact in fixed


def test_h01_only_the_numbered_sentence_is_replaced():
    original = FIX["H01"]["streamed_answer"]
    idx = absence_indices(original)
    assert len(idx) == 1  # 括弧の途中で切れた「…定員記載がないため、…必要）。」は数えない
    reply = ("[1] - 予約方法は、由利本荘市観光振興課 0184-24-6376 に確認するよう記載されています"
             "（出典: 09_年間カレンダーと運行営業期間.md > 未確認・要検証事項）。")
    fixed = repair_absence(original, reply, "予約方法は由利本荘市観光振興課へ")
    line = next(ln for ln in fixed.split("\n") if "予約方法は、由利本荘市観光振興課" in ln)
    assert line.startswith("- 予約方法は")  # 箇条書きの印は1つ
    for fact in ("休日の前日", "ゴールデンウィーク", "お盆", "祓川キャンプ場", "63名"):
        assert fact in fixed


def test_parse_absence_repairs():
    assert parse_absence_repairs("森の中は禁煙です。", 1) is None
    assert parse_absence_repairs("[1] 変更なし\n[2] 森の中は禁煙と記載されています。", 2) == {
        1: "森の中は禁煙と記載されています。"}
    assert parse_absence_repairs("［3］範囲外の番号", 2) == {}


def test_unmarked_short_reply_replaces_the_single_absence_sentence():
    original = "駐車場は約100台と記載されています。\n\nトイレの数はナレッジでは確認できませんでした。"
    fixed = repair_absence(original, "トイレは入口の駐車場脇に1棟と記載されています。", "駐車場脇")
    assert fixed == "駐車場は約100台と記載されています。\n\nトイレは入口の駐車場脇に1棟と記載されています。"


def test_appended_paragraph_goes_before_the_source_list():
    text = "本文です。\n\n出典:\n- 15_獅子ヶ鼻湿原フィールドガイド.md > 3. 現地の設備"
    out = append_paragraph(text, "追加の事実です。")
    assert out == "本文です。\n\n追加の事実です。\n\n出典:\n- 15_獅子ヶ鼻湿原フィールドガイド.md > 3. 現地の設備"


def test_recheck_instruction_numbers_the_absence_sentences():
    text = recheck_instruction(["Aは確認できませんでした。", "Bは記載がありません。"])
    assert "[1] Aは確認できませんでした。" in text and "[2] Bは記載がありません。" in text
    assert "回答全体を書き直さない" in text


@pytest.mark.asyncio
async def test_turn_replaces_only_the_absence_sentence():
    store = FakeStore(SearchResult(hits=[hit()]))
    reply = ("[2] 獅子ヶ鼻湿原の来訪者向けのルールでは「森の中は禁煙」と記載されています"
             "（出典: 15_獅子ヶ鼻湿原フィールドガイド.md > 8. 利用ルール）。")
    llm = ScriptedChatModel(script=[SEARCH_STEP, {"content": S005_ANSWER}, {"content": reply}])
    events = await collect(messages=[{"role": "user", "content": S005_Q}], llm=llm, store=store,
                           settings=Settings(search_rare_term_max_docs=0, caveats_enabled=False))
    (replace,) = only(events, "answer_replace")
    assert "absence_recheck" in replace["reasons"]
    text = replace["text"]
    assert "「森の中は禁煙」と記載されています" in text
    assert "たき火・火入れは許可制" in text  # ほかの行はそのまま
    assert "一律に禁止されているかどうかは、手元の資料では確認できませんでした" not in text
    last = llm.seen_messages[-1][-1]
    assert isinstance(last, HumanMessage) and "[1]" in last.content and "[2]" in last.content
    # 元の本文は裏取りの呼び出しと1つの AIMessage で見せる（ほかの文の事実を繰り返さないため）
    calls = [m for m in llm.seen_messages[-1] if isinstance(m, AIMessage) and m.tool_calls]
    assert "たき火・火入れは許可制" in calls[-1].content


def test_bold_that_closes_in_the_next_sentence_stays_balanced():
    """ライブ E06: 「ただし、**…確認できませんでした。** 実際の…」の文を差し替えて「**」が余った。"""
    original = ("ただし、**乗合タクシーの運賃は、今回の検索結果では確認できませんでした。** "
                "実際の運賃は事業者へご確認ください。")
    reply = ("[1] ただし、**乗合タクシーの運賃は片道2,200円と記載されています。**"
             "（出典: 10_事業者ガイド受入体制.md > 5.4）")
    fixed = repair_absence(original, reply, "片道2,200円")
    assert fixed.count("**") == 2 and "2,200円" in fixed and "実際の運賃は事業者へ" in fixed


def test_replacement_does_not_repeat_sentences_already_in_the_answer():
    original = "運行は6月1日〜11月30日です。\n路線バスの詳細はナレッジでは確認できませんでした。"
    reply = "[1] 運行は6月1日〜11月30日です。路線バスは無いと記載されています（出典: 15_獅子ヶ鼻湿原フィールドガイド.md > 2.2）。"
    fixed = repair_absence(original, reply, "路線バス")
    assert fixed.count("6月1日") == 1 and "路線バスは無いと記載されています" in fixed


# --- 2. 範囲外の定型文の位置（G04） ---------------------------------------------------

G04_TOOLS = ['{"hits":[{"doc":"09_年間カレンダーと運行営業期間.md","heading_path":["8. 年中行事・祭事・イベント年間表"],'
             '"chunk_text":"年中行事"},{"doc":"08_体験アクティビティ総覧.md","heading_path":["6.2 民俗芸能の鑑賞"],'
             '"chunk_text":"民俗芸能"}]}']


def test_g04_out_of_scope_declaration_goes_first_without_dangling_connective():
    g = FIX["G04"]
    s = TurnSources(tool_texts=G04_TOOLS, user_text=g["question"])
    groups = fact_name_groups(get_planning_data())
    check = check_turn_answer(g["streamed_answer"], s, name_groups=groups)
    fixed, unresolved = repair_deterministic(g["streamed_answer"], check, s, name_groups=groups)
    assert not unresolved
    assert fixed.startswith("秋田竿燈まつりは、鳥海国定公園のナレッジの対象外のため、お答えできません。")
    assert "そのため" not in fixed
    assert "開催日程や観覧席の予約方法について、このナレッジから正確にお伝えすることはできません。" in fixed
    assert fixed.count("対象外のため") == 1


# --- 3. 内部の ID（S023） -----------------------------------------------------------


def test_s023_contact_ids_become_phone_numbers():
    table = internal_id_table()
    fixed = replace_internal_ids(FIX["S023"]["answer"], table)
    assert "CNT-" not in fixed
    assert "中島台管理棟（連絡先 090-8202-2787）" in fixed
    assert "にかほ市役所観光課（0184-43-3230）" in fixed


@pytest.mark.parametrize("text, expected", [
    ("問い合わせは CNT-0001 へ。", "問い合わせは にかほ市商工観光部観光課（0184-43-3230） へ。"),
    ("詳しくは文化財保護課（CNT-0003）へ。", "詳しくは文化財保護課へ。"),  # 電話番号の無い窓口 → 括弧ごと
    ("獅子ヶ鼻湿原（SITE-0004）の入口", "獅子ヶ鼻湿原の入口"),
    ("規則（GATE-VOL-1、噴火警戒レベル）", "規則（噴火警戒レベル）"),
    ("ID の無い本文はそのまま。", "ID の無い本文はそのまま。"),
])
def test_internal_ids_are_replaced_or_removed(text, expected):
    assert replace_internal_ids(text, internal_id_table()) == expected


# --- 4. 電話番号の持ち主の直し（S013） ------------------------------------------------


def test_s013_owner_fix_uses_the_short_name_and_one_bracket():
    fixed, kinds = fix_contacts(FIX["S013"]["streamed_answer"])
    assert kinds == ["phone_owner"]
    assert "にかほ市観光二次アクセス協議会事務局（象潟合同交通内、0184-43-2030）" in fixed
    assert "）（" not in fixed and "同社公式では" not in fixed


def test_owner_inside_parentheses_has_no_nested_brackets():
    fixed, _ = fix_contacts("問い合わせ先（にかほ市観光協会 0184-43-2030）へ。")
    assert fixed == "問い合わせ先（にかほ市観光二次アクセス協議会事務局 0184-43-2030）へ。"


def test_short_label():
    assert short_label("にかほ市観光二次アクセス協議会事務局（象潟合同交通内。同社公式では富士タクシー営業所の電話）") == \
        "にかほ市観光二次アクセス協議会事務局（象潟合同交通内）"
    assert short_label("中島台管理棟（中島台レクリエーションの森）") == "中島台管理棟（中島台レクリエーションの森）"


# --- 5. 英語の答えの地名・日本語の断片（S063・S061）・読み仮名（A01） ----------------------


def test_s063_invented_road_name_is_removed():
    g = FIX["S063"]
    vocab = english_place_vocabulary(TurnSources(user_text=g["question"]))
    fixed = fix_english_place_names(g["answer"], vocab)
    assert "Katakai" not in fixed and "Aomoto" not in fixed
    assert "- The access road is closed to traffic in winter" in fixed
    assert "Shishigahana Wetland (中島台)" in fixed  # 名前の併記は残す
    assert "15_獅子ヶ鼻湿原フィールドガイド.md > 3. 現地の設備" in fixed


def test_s061_japanese_fragment_is_removed_but_citations_stay():
    g = FIX["S061"]
    vocab = english_place_vocabulary(TurnSources(user_text=g["question"]))
    fixed = fix_english_place_names(g["answer"], vocab)
    assert "ペットは入山禁止" not in fixed and "is prohibited." in fixed
    assert "8.1 来訪者に伝えるルール（にかほ市観光協会・にかほ市観光課）" in fixed


def test_known_romanized_names_and_japanese_answers_are_untouched():
    vocab = english_place_vocabulary(TurnSources(user_text="How do I get to Mototaki?"))
    text = "Take the shared taxi from Kisakata Station (Nikaho City) to Nakajimadai (Mototaki side)."
    assert fix_english_place_names(text, vocab) == text
    ja = "県道（青本線）は冬期閉鎖と記載されています。"
    assert fix_english_place_names(ja, vocab) == ja


def test_prompt_rules_for_readings_and_english_names():
    assert "読み仮名は、ツール結果に書かれているものだけを付ける" in SYSTEM_PROMPT
    block = english_turn_block()
    assert block.endswith(EN_NAME_RULES) and "Never invent" in block


def test_repeated_sentence_in_the_repair_is_kept_once():
    """代わりの文の中で同じ文が2回出ても（LLM の繰り返し。実機 2026-10-21 祓川ヒュッテ）、1回だけ残す。"""
    original = ("祓川ヒュッテは、「予約が必要かどうか」はナレッジでは確認できていません。\n\n"
                "確認できたのは次の点です。\n\n利用期間: 4月24日〜10月31日。")
    s2 = "予約開始日・予約方法の記載が由利本荘市の公式ページにもなく、「予約開始日が公表されていないのか、開始日を設けず随時受付なのか」が未確認とされています。"
    reply = f"[1] 「予約が必要かどうか」は資料で確かめられませんでした。{s2}{s2}"
    fixed = repair_absence(original, reply, "予約開始日 予約方法 由利本荘市")
    assert fixed is not None
    assert fixed.count(s2) == 1
    assert "利用期間: 4月24日〜10月31日。" in fixed


def test_dedupe_sentences_keeps_short_and_first():
    from app.usecases.answer_check import dedupe_sentences
    text = "はい。はい。長めの文がここにあります、これは長い。長めの文がここにあります、これは長い。終わり。"
    assert dedupe_sentences(text) == "はい。はい。長めの文がここにあります、これは長い。終わり。"
