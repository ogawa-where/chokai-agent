"""評価の流し方（繰り返し・設定の上書き・比較）と、照合の成績表の道具。LLM は使わない。"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

EVAL_DIR = Path(__file__).resolve().parents[3] / "eval"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import checker_export as X
import checker_score as K
import compare_runs as C
import e2e_runner as R
import harness as H


@pytest.fixture
def restore_settings():
    """設定の上書きが環境変数とキャッシュに残らないようにする。"""
    import os

    from app.core.settings import get_settings

    saved = dict(os.environ)
    get_settings.cache_clear()
    yield
    os.environ.clear()
    os.environ.update(saved)
    get_settings.cache_clear()


def test_parse_overrides():
    assert H.parse_overrides(["Answer_Check_Skip=phone,citation", "x=1=2"]) == {
        "answer_check_skip": "phone,citation",
        "x": "1=2",
    }
    with pytest.raises(ValueError):
        H.parse_overrides(["novalue"])


def test_apply_overrides_validates_and_reaches_settings(restore_settings):
    from app.core.settings import get_settings

    assert H.apply_overrides(["answer_check_skip=phone"]) == {"answer_check_skip": "phone"}
    assert get_settings().answer_check_skip_groups == {"phone"}
    assert H.recorded_settings(get_settings())["answer_check_skip"] == "phone"
    with pytest.raises(ValueError):
        H.apply_overrides(["no_such_setting=1"])


def test_stability_counts_questions_with_the_same_verdict_every_time():
    s = H.stability({"A": [True, True, True], "B": [True, False, True], "C": [False, False, False]})
    assert s["repeat"] == 3 and s["unstable"] == ["B"]
    assert s["stability"] == pytest.approx(2 / 3)
    assert s["questions"]["B"]["pass_rate"] == pytest.approx(2 / 3)
    assert H.stability({"A": [True]})["stability"] is None  # 1 回だけなら安定度は出さない


def flipping_stream(answers_by_call: list[str]):
    """呼ばれるたびに次の答えを返す偽の流し方（型 G の問いに「確認できません」と言えたかが合否になる）。"""
    calls = iter(answers_by_call)

    async def stream(messages: list[dict]) -> AsyncIterator[dict]:
        yield {"event": "token", "data": {"text": next(calls)}}
        yield {"event": "done", "data": {"finish_reason": "stop", "citations": [], "tool_calls": 0}}

    return stream


def test_repeat_runs_every_question_n_times_and_reports_stability():
    questions = [{"id": "G1", "type": "G", "question": "q1"}, {"id": "G2", "type": "G", "question": "q2"}]
    ok, ng = "資料では確認できませんでした。", "料金は1000円です。"
    # 1 回目: G1 合格・G2 合格 / 2 回目: G1 不合格・G2 合格
    stream = flipping_stream([ok, ok, ng, ok])
    transcripts = asyncio.run(R.run_all(questions, stream, repeat=2))
    assert [(t["id"], t["repeat"]) for t in transcripts] == [("G1", 1), ("G2", 1), ("G1", 2), ("G2", 2)]
    summary = R.make_summary(transcripts, run_name="t", run_info={"overrides": {"answer_check_skip": "phone"}})
    assert summary["questions"]["G1"]["verdicts"] == [True, False]
    assert summary["unstable"] == ["G1"] and summary["stability"] == pytest.approx(0.5)
    assert summary["overrides"] == {"answer_check_skip": "phone"}


def write_run(run_dir: Path, summary: dict) -> Path:
    H.write_summary(run_dir, summary)
    return run_dir


def fake_summary(rates: dict[str, list[bool]], **extra) -> dict:
    return H.build_summary(
        runner="e2e",
        run_name="x",
        verdicts=rates,
        categories={},
        qa_sets=[],
        overrides=extra.get("overrides", {}),
        settings=extra.get("settings", {}),
    )


def test_compare_lists_improved_and_worsened(tmp_path):
    base = write_run(tmp_path / "a", fake_summary({"Q1": [False], "Q2": [True], "Q3": [True], "Q4": [True]}))
    new = write_run(
        tmp_path / "b",
        fake_summary(
            {"Q1": [True], "Q2": [False], "Q3": [True], "Q5": [True]}, overrides={"answer_check_skip": "name"}
        ),
    )
    result = C.compare(C.load_summary(base), C.load_summary(new))
    assert [r["id"] for r in result["improved"]] == ["Q1"]
    assert [r["id"] for r in result["worsened"]] == ["Q2"]
    assert result["same"] == 1 and result["only_base"] == ["Q4"] and result["only_new"] == ["Q5"]
    assert result["settings_changed"] == {"answer_check_skip": {"base": None, "new": "name"}}
    assert "良くなった 1 問・悪くなった 1 問" in C.render(result, "a", "b")


def test_compare_reads_a_run_without_summary(tmp_path):
    run = tmp_path / "old"
    run.mkdir()
    t = asyncio.run(R.run_question({"id": "G1", "type": "G", "question": "q"}, flipping_stream(["確認できません。"])))
    (run / "transcripts.jsonl").write_text(json.dumps(t, ensure_ascii=False) + "\n", encoding="utf-8")
    assert C.load_summary(run)["questions"]["G1"]["verdicts"] == [True]


def trace_transcript(qid: str = "A01") -> dict:
    sentences = ["定員は30名です。", "電話は0184-00-0000です。", "とても良い所です。"]
    return {
        "id": qid,
        "question": "q",
        "answer": "定員は30名です。とても良い所です。",
        "tool_calls": [{"tool": "search_knowledge", "result_text": "滝の小屋 定員30名 予約 0234-72-5886"}],
        "check_trace": [
            {
                "input": "".join(sentences),
                "output": "定員は30名です。とても良い所です。",
                "fixes": [
                    {
                        "group": "contact",
                        "before": "電話は0234です。",
                        "after": "電話は0234-72-5886です。",
                        "applied": True,
                    }
                ],
                "check": {
                    "text": "".join(sentences),
                    "sentences": sentences,
                    "violations": [{"kind": "phone", "span": "0184-00-0000", "sentence": 1}],
                    "skipped": [],
                },
            }
        ],
    }


def test_export_makes_flagged_and_passed_records_with_evidence(tmp_path):
    run = tmp_path / "run1"
    run.mkdir()
    (run / "transcripts.jsonl").write_text(json.dumps(trace_transcript(), ensure_ascii=False) + "\n", encoding="utf-8")
    records = X.build_records([run], passed_limit=None, flagged_limit=None, seed=0)
    flagged = [r for r in records if r["kind"] == "flagged"]
    passed = [r for r in records if r["kind"] == "passed"]
    assert {r["violation_kind"] for r in flagged} == {"phone", "fix:contact"}
    assert len(passed) == 2 and all(r["source"] == "trace" for r in records)
    phone = next(r for r in flagged if r["violation_kind"] == "phone")
    assert phone["outcome"] == "changed_or_removed" and phone["evidence"]
    assert "30名" in next(r for r in passed if r["sentence"].startswith("定員"))["evidence"][0]["text"]


def test_export_samples_passed_sentences_with_weights(tmp_path):
    run = tmp_path / "run1"
    run.mkdir()
    lines = [trace_transcript(f"A{i:02d}") for i in range(5)]
    (run / "transcripts.jsonl").write_text(
        "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in lines), encoding="utf-8"
    )
    records = X.build_records([run], passed_limit=4, flagged_limit=None, seed=1)
    passed = [r for r in records if r["kind"] == "passed"]
    assert len(passed) == 4 and all(r["weight"] == pytest.approx(10 / 4) for r in passed)


@pytest.mark.parametrize("suffix", [".jsonl", ".csv"])
def test_score_from_labels(tmp_path, suffix):
    run = tmp_path / "run1"
    run.mkdir()
    (run / "transcripts.jsonl").write_text(json.dumps(trace_transcript(), ensure_ascii=False) + "\n", encoding="utf-8")
    path = tmp_path / f"labels{suffix}"
    X.write_records(path, X.build_records([run], passed_limit=None, flagged_limit=None, seed=0))
    records = X.read_records(path)
    for r in records:
        r["label"] = {"phone": "correct", "fix:contact": "wrong"}.get(r["violation_kind"]) or (
            "ok" if r["kind"] == "passed" else ""
        )
    records[-1]["label"] = "missed"
    result = K.score(records)
    assert result["labeled"] == {"flagged": 2, "passed": 2}
    assert result["false_alarm_rate"]["rate"] == pytest.approx(1 / 2)  # 2 件のうち 1 件が正しい文を落とした
    assert result["passed_unsupported_rate"]["rate"] == pytest.approx(1 / 2)
    assert result["miss_rate"]["rate"] == pytest.approx(1 / 2)  # 根拠の無い文は 1 + 1、通したのは 1
    assert "誤検出率" in K.render(result)


def test_score_rejects_wrong_label_for_kind():
    record = {"id": "x", "kind": "passed", "label": "wrong", "weight": 1.0, "violation_kind": ""}
    with pytest.raises(ValueError):
        K.score([record])


def test_e2e_main_rejects_bad_arguments_before_running(tmp_path, capsys, restore_settings):
    assert R.main(["--set", "no_such_setting=1", "--out-dir", str(tmp_path)]) == 2
    assert R.main(["--set", "answer_check_skip=nonsense", "--out-dir", str(tmp_path)]) == 2
    assert R.main(["--qa-set", str(tmp_path / "missing.jsonl"), "--out-dir", str(tmp_path)]) == 2
    assert "未知の設定" in capsys.readouterr().err
