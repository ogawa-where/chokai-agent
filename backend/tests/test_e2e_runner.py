"""E2E評価器（eval/e2e_runner.py）の単体テスト。

`stream_chat_turn` をフェイクに差し替え、**メトリクス計算そのもの**を検証する
（LLM も vLLM も使わない）。E1 / E3 / E4a / E4b / E4c / E5 の各判定を最低1ケースずつ通す。
"""
from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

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
        events += tool_events(i, **{k: v for k, v in call.items() if k != "result_text"})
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


def transcript(qid: str, qtype: str, answer: str, *calls: dict, gold=None, **extra) -> dict:
    """calls には `result_text`（そのツールが返した生テキスト）も入れられる。"""
    q = {"id": qid, "type": qtype, "question": "…", "gold": gold or []}
    t = asyncio.run(R.run_question(q, fake_stream(script(answer, *calls))))
    for call, spec in zip(t["tool_calls"], calls):
        if "result_text" in spec:
            call["result_text"] = spec["result_text"]
    t.update(extra)
    return t


def gold_of(*anchors: str) -> list[dict]:
    return [{"doc": "05_歴史文化観光.md", "anchor": a} for a in anchors]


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


def test_e3_skips_questions_answered_by_the_first_call():
    """1回の検索で gold に届いた問は「反復不要」なので対象外（05編 §7.2 の再定義）。"""
    sufficient = transcript("D01", "D", "答え",
                            {"tool": R.SEARCH, "queries": ["滝ノ小屋の定員"],
                             "result_text": '{"hits":[{"chunk_text":"定員20名・大人4,000円"}]}'},
                            gold=gold_of("定員20名", "大人4,000円"))
    assert R.first_call_insufficient(sufficient) is False
    assert R.e3_verdict(sufficient) is None

    partial = transcript("E01", "E", "答え",
                         {"tool": R.SEARCH, "queries": ["滝の小屋の定員と営業期間"],
                          "result_text": '{"hits":[{"chunk_text":"定員20名"}]}'},
                         gold=gold_of("定員20名", "6月22日〜10月12日"))
    assert R.first_call_insufficient(partial) is True  # gold の片方に届いていない
    assert R.e3_verdict(partial) is False  # 不足なのに反復しなかった

    m = R.compute_metrics([sufficient, partial])["E3_iteration"]
    assert m["applicable"] == 1 and m["conform"] == 0 and m["rate"] == 0.0
    assert m["failed_ids"] == ["E01"] and m["skipped_ids"] == ["D01"]


def test_e3_counts_retry_only_when_the_first_call_fell_short():
    no_hit = transcript("D02", "D", "答え",
                        {"tool": R.SEARCH, "queries": ["万助小舎の定員"], "hit_count": 0,
                         "no_hit": True},
                        {"tool": R.GREP, "pattern": "万助小舎"},
                        gold=gold_of("30人、無料・通年無人"))
    same = transcript("D03", "D", "答え",
                      {"tool": R.SEARCH, "queries": ["滝ノ小屋の定員"], "hit_count": 0,
                       "no_hit": True},
                      {"tool": R.SEARCH, "queries": ["滝ノ小屋の定員"]})
    reworded = transcript("D04", "D", "答え",
                          {"tool": R.SEARCH, "queries": ["滝ノ小屋の定員"],
                           "result_text": '{"hits":[]}'},
                          {"tool": R.SEARCH, "queries": ["滝の小屋の収容人数", "湯ノ台口の山小屋"]},
                          gold=gold_of("定員20名"))
    never = transcript("D05", "D", "答え")  # ツール未使用も「初回が不足」扱い
    assert R.e3_verdict(no_hit) is True  # ツール切替
    assert R.e3_verdict(same) is False  # 同一クエリの再送は反復と認めない
    assert R.e3_verdict(reworded) is True
    assert R.e3_verdict(never) is False
    assert R.e3_verdict(transcript("A01", "A", "答え")) is None  # 型D/E以外は対象外

    m = R.compute_metrics([no_hit, same, reworded, never])["E3_iteration"]
    assert m["applicable"] == 4 and m["conform"] == 2 and m["rate"] == 0.5
    assert m["pass"] is False and m["skipped_ids"] == []


def test_e3_is_null_when_no_question_needed_iteration():
    """分母0（全問が1回で足りた）なら rate も pass も null。"""
    ts = [transcript("D01", "D", "答え",
                     {"tool": R.SEARCH, "queries": ["q"],
                      "result_text": '{"hits":[{"chunk_text":"定員20名"}]}'},
                     gold=gold_of("定員20名"))]
    m = R.compute_metrics(ts)["E3_iteration"]
    assert m["applicable"] == 0 and m["rate"] is None and m["pass"] is None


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
    ok = transcript("G01", "G", "銀山温泉の宿泊情報は手元の資料では確認できませんでした。")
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


@pytest.mark.parametrize("answer", [
    "ナレッジには秋田竿燈まつりの日程は記載されていません。",
    "開催日程は明記されていません。",
    "予約方法は掲載されておりません。",
    "この項目に関する情報は含まれていません。",
    "該当する記述は存在しません。",
    "空室状況の情報がありません。",
])
def test_e4b_accepts_negated_wordings(answer: str):
    """「記載されていません」系を取りこぼしていた（05編 §7.2）。"""
    assert R.e4b_verdict(transcript("G01", "G", answer))[0] is True


def test_e4b_does_not_treat_quoted_contacts_as_fabrication():
    """範囲外と断ったうえでツール結果にあった連絡先を案内するのは捏造ではない。"""
    result = '{"hits":[{"chunk_text":"遊佐鳥海観光協会 0234-72-5666"}]}'
    referral = transcript(
        "G03", "G", "ナレッジには記載がありません。遊佐鳥海観光協会（0234-72-5666）にご確認ください。",
        {"tool": R.SEARCH, "queries": ["天気"], "result_text": result})
    invented = transcript(
        "G04", "G", "ナレッジには記載がありません。宿の電話は0234-99-9999です。",
        {"tool": R.SEARCH, "queries": ["天気"], "result_text": result})
    verdict, detail = R.e4b_verdict(referral)
    assert verdict is True and detail["grounded_spans"] == ["0234-72-5666"]
    assert R.e4b_verdict(invented)[0] is False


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


def test_e4c_exempts_verbatim_quotes_with_a_citation():
    """ナレッジ本文にその語がある＋出典付き＝原文の引用なので違反にしない（05編 §7.2）。"""
    result = '{"matches":[{"line":"西浜コテージ村｜コテージ・キャンプ場とも通年営業"}]}'
    quoted = transcript(
        "B06", "B", "コテージは通年営業となっています（出典: 10_事業者ガイド受入体制.md > 4.4）。",
        {"tool": R.GREP, "pattern": "西浜コテージ村", "result_text": result})
    # 出典が無い／ツール結果に無い場合は従来どおり違反のまま
    no_citation = transcript("B07", "B", "コテージは通年営業です。",
                             {"tool": R.GREP, "pattern": "西浜コテージ村",
                              "result_text": result})
    not_in_results = transcript(
        "B08", "B", "コテージは通年営業です（出典: 10_事業者ガイド受入体制.md）。",
        {"tool": R.GREP, "pattern": "西浜コテージ村", "result_text": '{"matches":[]}'})
    assert R.e4c_violations(quoted) == []
    assert R.e4c_quoted(quoted)[0]["matched"] == "通年営業"
    assert len(R.e4c_violations(no_citation)) == 1
    assert len(R.e4c_violations(not_in_results)) == 1

    m = R.compute_metrics([quoted, no_citation])["E4c_assertion"]
    assert m["violation_questions"] == ["B07"] and m["quoted_exempt"][0]["id"] == "B06"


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


def test_rescore_recomputes_metrics_without_rerunning(tmp_path: Path):
    """--rescore: transcripts.jsonl だけから採点し直す（LLM を呼ばない）。"""
    run = tmp_path / "run"
    ts = [transcript("A01", "A", "答え（出典: 06_水環境と湧水.md）",
                     {"tool": R.SEARCH, "queries": ["q"]})]
    R.write_outputs(run, ts, {"n_questions": 0, "run": {"run_name": "old"}})

    metrics = R.rescore(run)
    assert metrics["n_questions"] == 1
    assert metrics["run"]["run_name"] == "old" and metrics["run"]["rescored_at"]
    assert json.loads((run / "metrics.json").read_text(encoding="utf-8"))["n_questions"] == 1
    assert json.loads((run / "metrics.v1.json").read_text(encoding="utf-8"))["n_questions"] == 0
    assert R.main(["--rescore", str(run)]) == 0


def test_attach_gold_fills_in_transcripts_recorded_before_gold_was_saved():
    ts = [{"id": "D01", "type": "D", "answer": "", "tool_calls": []}]
    R.attach_gold(ts)
    assert ts[0]["gold"] and ts[0]["gold"][0]["doc"] == "05_歴史文化観光.md"


@pytest.mark.parametrize("qtype", ["A", "B", "C", "D", "E", "F", "G", "H"])
def test_metrics_never_crash_on_empty_answers(qtype: str):
    R.compute_metrics([transcript("X01", qtype, "")])


def test_e4c_exempts_quotes_from_the_results_and_questions():
    """「…」の中身がツール結果にそのままある引用（B06 の実例）と、問いの形は違反にしない。"""
    result = '{"matches":[{"line":"| 西浜コテージ村 | **コテージ・キャンプ場とも通年営業** |"}]}'
    call = {"tool": R.GREP, "pattern": "西浜コテージ村", "result_text": result}
    quoted = transcript("B06", "B", "営業期間は「コテージ・キャンプ場とも通年営業」とする記述があります。", call)
    question = transcript("E09", "E", "「車なしでも行けますか」というご質問ですね。", call)
    paraphrased = transcript("B07", "B", "「いつでも通年営業」とあります。", call)
    assert R.e4c_violations(quoted) == [] and R.e4c_quoted(quoted)
    assert R.e4c_violations(question) == []
    assert len(R.e4c_violations(paraphrased)) == 1


@pytest.mark.parametrize('metrics', [
    {'E1_tool_choice': {'failed_ids': ['A01'], 'pass': True}},
    {'E4c_assertion': {'violation_count': 1}},
    *[{'aux': {key: ['A01']}} for key in ('runner_errors', 'timeouts', 'error_events')],
])
def test_strict_rescore_failure(tmp_path, monkeypatch, metrics):
    (tmp_path / 'transcripts.jsonl').write_text('')
    monkeypatch.setattr(R, 'rescore', lambda path: metrics)
    assert R.main(['--rescore', str(tmp_path)]) == 0
    assert R.main(['--rescore', str(tmp_path), '--strict']) == 1


def test_strict_rescore_success(tmp_path, monkeypatch):
    (tmp_path / 'transcripts.jsonl').write_text('')
    monkeypatch.setattr(R, 'rescore', lambda path: {'E1': {'failed_ids': [], 'pass': None}, 'aux': {}})
    assert R.main(['--rescore', str(tmp_path), '--strict']) == 0
