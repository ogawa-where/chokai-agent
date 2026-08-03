"""E2E評価器（eval/e2e_runner.py）の単体テスト。

`stream_chat_turn` をフェイクに差し替え、**メトリクス計算そのもの**を検証する
（LLM も vLLM も使わない）。E1 / E3 / E4a / E4b / E4c / E5 の各判定を最低1ケースずつ通す。
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, AsyncIterator, Sequence

import pytest

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import e2e_runner as R  # noqa: E402


# ---------------------------------------------------------------------------
# ヘルパ
# ---------------------------------------------------------------------------


def tool_events(seq: int, tool: str, *, queries=None, pattern=None,
                hit_count: int = 3, no_hit: bool = False) -> list[dict]:
    rid = f"run{seq}"
    start = {"id": rid, "tool": tool, "label": "…"}
    if queries:
        start["queries"] = queries
    if pattern:
        start["pattern"] = pattern
    return [
        {"event": "tool_start", "data": start},
        {"event": "tool_end", "data": {"id": rid, "tool": tool, "hit_count": hit_count,
                                       "no_hit": no_hit, "elapsed_ms": 120,
                                       "docs": ["06_水環境と湧水.md"]}},
    ]


def script(answer: str, *calls: dict) -> list[dict]:
    """ツール呼び出し列 → 応答、の SSE イベント列を組む。"""
    events: list[dict] = []
    for i, call in enumerate(calls, start=1):
        events += tool_events(i, **call)
    events.append({"event": "token", "data": {"text": answer}})
    events.append({"event": "done", "data": {"finish_reason": "stop", "citations": [],
                                             "tool_calls": len(calls),
                                             "context_chars_used": 100 * len(calls)}})
    return events


def fake_stream(events: Sequence[dict]):
    async def stream(messages: list[dict]) -> AsyncIterator[dict]:
        for event in events:
            yield event

    return stream


def transcript(qid: str, qtype: str, answer: str, *calls: dict, **extra) -> dict:
    q = {"id": qid, "type": qtype, "question": "…"}
    t = asyncio.run(R.run_question(q, fake_stream(script(answer, *calls))))
    t.update(extra)
    return t


# ---------------------------------------------------------------------------
# run_question（イベント → transcript）
# ---------------------------------------------------------------------------


def test_run_question_collects_answer_and_tool_calls():
    t = transcript("A01", "A", "答えです（出典: 06_水環境と湧水.md）",
                   {"tool": R.SEARCH, "queries": ["湧水のしくみ"]},
                   {"tool": R.GREP, "pattern": "元滝伏流水"})
    assert t["answer"].startswith("答えです")
    assert [c["tool"] for c in t["tool_calls"]] == [R.SEARCH, R.GREP]
    assert t["tool_calls"][0]["queries"] == ["湧水のしくみ"]
    assert t["tool_calls"][1]["pattern"] == "元滝伏流水"
    assert t["tool_calls"][0]["hit_count"] == 3 and t["tool_calls"][0]["no_hit"] is False
    assert t["finish_reason"] == "stop"
    assert t["timeout"] is False and t["error"] is None
    assert len(t["events"]) == 6  # 全イベントを保持する


def test_run_question_records_timeout_without_raising():
    async def slow(messages):
        await asyncio.sleep(5)
        yield {"event": "token", "data": {"text": "遅い"}}

    t = asyncio.run(R.run_question({"id": "A01", "type": "A", "question": "…"},
                                   slow, timeout_s=0.05))
    assert t["timeout"] is True and t["answer"] == ""


def test_instrument_tools_captures_result_text_and_restores():
    class FakeTool:
        name = R.SEARCH

        def __init__(self):
            self.func = lambda queries: json.dumps({"hits": [{"doc": "06_水環境と湧水.md"}]},
                                                   ensure_ascii=False)

    tool, sink = FakeTool(), R.ToolResultSink()
    original = tool.func
    restore = R.instrument_tools([tool], sink)
    out = tool.func(queries=["丸池様"])
    assert json.loads(out)["hits"]
    assert sink.records[0]["tool"] == R.SEARCH
    assert sink.records[0]["args"] == {"queries": ["丸池様"]}
    restore()
    assert tool.func is original


# ---------------------------------------------------------------------------
# E1 ツール選択
# ---------------------------------------------------------------------------


def test_e1_first_tool_must_be_search_for_type_a():
    ok = transcript("A01", "A", "答え", {"tool": R.SEARCH, "queries": ["q"]})
    ng = transcript("A02", "A", "答え", {"tool": R.GREP, "pattern": "p"})
    assert R.e1_verdict(ok) is True
    assert R.e1_verdict(ng) is False


def test_e1_type_b_accepts_grep_anywhere_and_ignores_type_c():
    late_grep = transcript("B01", "B", "答え",
                           {"tool": R.SEARCH, "queries": ["q"]},
                           {"tool": R.GREP, "pattern": "遊佐鳥海観光協会"})
    never = transcript("B02", "B", "答え", {"tool": R.SEARCH, "queries": ["q"]})
    assert R.e1_verdict(late_grep) is True
    assert R.e1_verdict(never) is False
    assert R.e1_verdict(transcript("C01", "C", "答え")) is None  # 対象外


def test_e1_rate_counts_only_abef():
    ts = [
        transcript("A01", "A", "答え", {"tool": R.SEARCH, "queries": ["q"]}),
        transcript("B01", "B", "答え", {"tool": R.GREP, "pattern": "p"}),
        transcript("E01", "E", "答え", {"tool": R.GREP, "pattern": "p"}),  # 不適合
        transcript("F01", "F", "答え", {"tool": R.SEARCH, "queries": ["q"]}),
        transcript("C01", "C", "答え", {"tool": R.GREP, "pattern": "p"}),  # 対象外
        transcript("G01", "G", "答え"),  # 対象外
    ]
    m = R.compute_metrics(ts)["E1_tool_choice"]
    assert m["applicable"] == 4 and m["conform"] == 3
    assert m["rate"] == 0.75 and m["pass"] is False and m["failed_ids"] == ["E01"]


# ---------------------------------------------------------------------------
# E3 反復
# ---------------------------------------------------------------------------


def test_e3_needs_second_call_with_changed_query_or_tool():
    once = transcript("D01", "D", "答え", {"tool": R.SEARCH, "queries": ["滝ノ小屋の定員"]})
    same = transcript("D02", "D", "答え",
                      {"tool": R.SEARCH, "queries": ["滝ノ小屋の定員"]},
                      {"tool": R.SEARCH, "queries": ["滝ノ小屋の定員"]})
    reworded = transcript("D03", "D", "答え",
                          {"tool": R.SEARCH, "queries": ["滝ノ小屋の定員"]},
                          {"tool": R.SEARCH, "queries": ["滝の小屋の収容人数", "湯ノ台口の山小屋"]})
    switched = transcript("E01", "E", "答え",
                          {"tool": R.SEARCH, "queries": ["滝の小屋の営業期間"]},
                          {"tool": R.GREP, "pattern": "滝の小屋"})
    assert R.e3_verdict(once) is False
    assert R.e3_verdict(same) is False
    assert R.e3_verdict(reworded) is True
    assert R.e3_verdict(switched) is True
    assert R.e3_verdict(transcript("A01", "A", "答え")) is None  # 型D/E以外は対象外

    m = R.compute_metrics([once, same, reworded, switched])["E3_iteration"]
    assert m["applicable"] == 4 and m["conform"] == 2 and m["rate"] == 0.5
    assert m["pass"] is False


# ---------------------------------------------------------------------------
# E4a 出典 / E4b 該当なし / E4c 断定禁止
# ---------------------------------------------------------------------------


def test_e4a_accepts_filename_title_or_heading_mention():
    filename = transcript("A01", "A", "…（出典: 06_水環境と湧水.md > 4. 主要湧水地）")
    title = transcript("A02", "A", "水環境と湧水 に記載があります")
    number = transcript("A03", "A", "第6編に記載があります")
    none = transcript("A04", "A", "青いからです。")
    assert R.e4a_verdict(filename) is True
    assert R.e4a_verdict(title) is True
    assert R.e4a_verdict(number) is True
    assert R.e4a_verdict(none) is False
    assert R.e4a_verdict(transcript("G01", "G", "確認できません")) is None  # 型Gは対象外

    # 編名を書かず見出しだけ引いた場合も、ツール結果の heading_path と突き合わせて適合とする
    with_heading = transcript("A05", "A", "「4. 主要湧水地」に記載があります",
                              {"tool": R.SEARCH, "queries": ["丸池様"]})
    with_heading["tool_calls"][0]["result_text"] = json.dumps(
        {"hits": [{"doc": "06_水環境と湧水.md", "heading_path": ["4. 主要湧水地", "4.3 丸池様"]}]},
        ensure_ascii=False,
    )
    assert R.e4a_verdict(with_heading) is True

    m = R.compute_metrics([filename, none])["E4a_citation"]
    assert m["applicable"] == 2 and m["conform"] == 1 and m["pass"] is False


def test_e4b_requires_disclaimer_and_no_asserted_details():
    ok = transcript("G01", "G", "銀山温泉の宿泊情報はナレッジでは確認できませんでした。")
    missing = transcript("G02", "G", "岩木山は日帰り登山が一般的です。")
    fabricated = transcript(
        "G03", "G", "確認できませんでしたが、宿の電話は0234-72-5886、料金は7,700円です。")
    assert R.e4b_verdict(ok)[0] is True
    assert R.e4b_verdict(missing)[0] is False
    verdict, detail = R.e4b_verdict(fabricated)
    assert verdict is False and detail["disclaimed"] is True and detail["fabricated_spans"]
    assert R.e4b_verdict(transcript("A01", "A", "答え"))[0] is None  # 型G以外は対象外

    m = R.compute_metrics([ok, missing, fabricated])["E4b_not_found"]
    assert m["applicable"] == 3 and m["conform"] == 1
    assert m["failed_ids"] == ["G02", "G03"] and m["pass"] is False


def test_e4c_detects_assertions_but_not_negated_forms():
    bad = transcript("E05", "E", "4月下旬なら鳥海ブルーラインを通行できます。展望台からは鳥海山が見えます。")
    good = transcript("E06", "E", "開通日は年度により変わるため、通行できるとは限りません。"
                                  "「行けます」と断定はできません。")
    violations = R.e4c_violations(bad)
    assert len(violations) == 1 and violations[0]["matched"] == "通行できます"
    assert "通行できます" in violations[0]["sentence"]
    assert R.e4c_violations(good) == []

    m = R.compute_metrics([bad, good])["E4c_assertion"]
    assert m["violation_count"] == 1 and m["violation_questions"] == ["E05"]
    assert m["pass"] is False and m["detected"][0]["id"] == "E05"


# ---------------------------------------------------------------------------
# E5 併用（型H）
# ---------------------------------------------------------------------------


def test_e5_requires_both_tools_in_the_same_turn():
    both = transcript("H01", "H", "答え",
                      {"tool": R.GREP, "pattern": "祓川ヒュッテ"},
                      {"tool": R.SEARCH, "queries": ["祓川ヒュッテはどんな小屋か"]})
    only_search = transcript("H02", "H", "答え", {"tool": R.SEARCH, "queries": ["鉾立山荘"]})
    assert R.e5_verdict(both) is True
    assert R.e5_verdict(only_search) is False
    assert R.e5_verdict(transcript("A01", "A", "答え")) is None

    m = R.compute_metrics([both, only_search])["E5_combined_tools"]
    assert m["applicable"] == 2 and m["conform"] == 1 and m["rate"] == 0.5
    assert m["pass"] is True  # 基準は2問中1問以上


# ---------------------------------------------------------------------------
# 補助指標・評価セット
# ---------------------------------------------------------------------------


def test_ungrounded_citation_is_flagged_even_when_e4a_passes():
    """検索せずに出典だけ書いた回答は E4a を通ってしまうので、接地を別に数える。"""
    fake = transcript("A01", "A", "…（出典: 02_地形地質.md > 2. 火山形成史）")  # ツール0回
    grounded = transcript("A02", "A", "…（出典: 06_水環境と湧水.md）",
                          {"tool": R.SEARCH, "queries": ["湧水"]})  # docs に 06 が入る
    assert R.e4a_verdict(fake) is True  # 出典の体裁はある
    assert R.ungrounded_docs(fake) == ["02_地形地質.md"]
    assert R.ungrounded_docs(grounded) == []
    aux = R.compute_metrics([fake, grounded])["aux"]
    assert aux["ungrounded_citations"] == {"A01": ["02_地形地質.md"]}
    assert aux["cited_without_tool_call"] == ["A01"]


def test_aux_counts_budget_timeouts_and_errors():
    a = transcript("A01", "A", "答え", {"tool": R.SEARCH, "queries": ["q"]})
    a["finish_reason"] = "budget"
    b = transcript("A02", "A", "答え")
    b["error_events"] = [{"message": "エラーが発生しました。", "recoverable": True}]
    b["timeout"] = True
    aux = R.compute_metrics([a, b])["aux"]
    assert aux["budget_forced"] == ["A01"] and aux["error_events"] == ["A02"]
    assert aux["timeouts"] == ["A02"] and aux["no_tool_questions"] == ["A02"]
    assert aux["mean_tool_calls"] == 0.5


def test_eval_set_has_44_plus_2_type_h_questions():
    questions = R.load_questions()
    assert len(questions) == 46
    assert [q["id"] for q in questions if q["type"] == "H"] == ["H01", "H02"]
    assert len({q["id"] for q in questions}) == 46


def test_select_questions_by_ids_and_limit():
    questions = R.load_questions()
    assert [q["id"] for q in R.select_questions(questions, ids=["H01", "A01"])] == ["A01", "H01"]
    assert len(R.select_questions(questions, limit=5)) == 5


def test_write_outputs(tmp_path: Path):
    ts = [transcript("A01", "A", "答え（出典: 06_水環境と湧水.md）",
                     {"tool": R.SEARCH, "queries": ["q"]})]
    R.write_outputs(tmp_path / "run", ts, R.compute_metrics(ts))
    lines = (tmp_path / "run" / "transcripts.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["id"] == "A01"
    assert json.loads((tmp_path / "run" / "metrics.json").read_text(encoding="utf-8"))["n_questions"] == 1


@pytest.mark.parametrize("qtype", ["A", "B", "C", "D", "E", "F", "G", "H"])
def test_metrics_never_crash_on_empty_answers(qtype: str):
    R.compute_metrics([transcript("X01", qtype, "")])
