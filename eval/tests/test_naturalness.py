"""Small synthetic fixtures: no backend, model or network required."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eval import naturalness as n
from eval import naturalness_judge as j
from eval.dialogue_runner import main as runner_main


def conversation(answers, users=None, lang="en"):
    return {
        "id": "L3-" + lang.upper() + "-NAT-001",
        "run": 1,
        "turns": [
            {"input": {"say": user}, "answer": answer}
            for user, answer in zip(users or ["thanks"] * len(answers), answers)
        ],
    }


def judgment(count=1):
    return {
        "turns": [
            {
                "turn": i,
                "natural": 2,
                "responsive": 4,
                "concise": 1,
                "flags": ["repeats_earlier"],
                "note": "Repeated offer.",
            }
            for i in range(1, count + 1)
        ],
        "overall": {"natural": 2, "comment": "Formulaic."},
    }


def test_split_normalize_and_bullets():
    assert n.split_sentences("へえ。いいね！\n- 雨具。防寒着も。\n本当？") == [
        "へえ。",
        "いいね！",
        "雨具。防寒着も。",
        "本当？",
    ]
    assert n.split_sentences("Hi! Really?\n1. Bring boots. And water.\nThanks.", "en") == [
        "Hi!",
        "Really?",
        "Bring boots. And water.",
        "Thanks.",
    ]
    assert n.normalize(" ＯＫ， Hello！") == n.normalize("ok hello.")


def test_repeats_are_per_conversation_and_turn():
    row = conversation(
        ["Hello there. Ready to go?", "Hello there. Ready to go?", "Hello there. New sentence.", "Ready to go?"]
    )
    out = n.analyze_conversation(row)
    assert out["consec_exact"] == 3
    assert out["consec_exact_turns"] == 2
    assert out["global_repeat_total"] == 6
    assert len(out["global_repeat"]) == 2
    assert out["repeat_question"] == 2
    assert out["ngram_sim"]["max"] == 1
    assert out["ngram_sim"]["over_0_6_turns"] >= 1
    assert (
        n.analyze([conversation(["Hello there."]), conversation(["Hello there."])])["overall"]["global_repeat_total"]
        == 0
    )


def test_similar_questions_count_once_per_turn():
    out = n.analyze_conversation(
        conversation(
            [
                "Would you like to see the forest?",
                "Would you like to see the forests? Would you like to see the forests?",
            ]
        )
    )
    assert out["repeat_question"] == 1
    assert n.jaccard("abcd", "abcd") == 1
    assert n.jaccard("", "") == n.jaccard("yes", "yes") == 0


def test_lengths_and_plan_option():
    row = conversation(
        ["1234567890", "12345678901234567890", "123456789012345678901234567890"],
        ["yes", "please tell me more about this place", "OK"],
    )
    row["turns"][0]["plan"] = {"question": {"text": "Where to?"}, "change_note": "Updated."}
    a, b = n.analyze_conversation(row), n.analyze_conversation(row, include_plan=True)
    assert a["length"]["values"] == [10, 20, 30]
    assert a["length"]["first_half_mean"] == 10
    assert a["length"]["second_half_mean"] == 25
    assert a["length"]["short_user_mean"] == 20
    assert b["length"]["values"][0] == len("1234567890\nWhere to?\nUpdated.")
    assert n.is_short_user("なるほどね", "ja")
    assert not n.is_short_user("", "ja")
    assert not n.is_short_user("one two three four", "en")


def test_fixed_templates_without_application_imports(tmp_path):
    path = tmp_path / "constants.py"
    path.write_text('''"""This docstring should not become a fixed line."""
A = "Hello {name}, please bring your walking boots."
B = f"お昼の時間は{hour}です。帰る前に忘れ物を確認してください。"
C = "短い"
D = "Stay {{here}} and wait for the group."
''')
    fixed = n.extract_fixed_lines([path])
    assert not any("docstring" in f["text"] for f in fixed)
    assert any("帰る前" in f["text"] for f in fixed)
    row = conversation(["Hello Jo, please bring your walking boots."] * 2)
    out = n.analyze_conversation(row, fixed)
    assert out["fixed_repeat"] == 2
    assert out["fixed_lines"][0]["count"] == 2
    assert n.template_pattern("Stay {{here}} and wait for the group.").fullmatch("Stay {here} and wait for the group.")


def test_aggregate_weighted_means_and_comparison():
    a = n.analyze_conversation(conversation(["abcd", "abcd"]))
    b = n.analyze_conversation(conversation(["efgh", "ijkl", "mnop"]))
    overall = n.aggregate([a, b])
    assert overall["ngram_sim"]["mean"] == pytest.approx(1 / 3)
    assert overall["length"]["short_user_count"] == 5
    before = {"overall": overall}
    after = {"overall": {**overall, "fixed_repeat": 10}}
    diff = {d["metric"]: d for d in n.compare_reports(before, after)}
    assert diff["fixed_repeat"]["delta"] == 10
    assert n.analyze([])["overall"]["turns"] == 0


def test_cli_multiple_inputs_comparison_and_dry_run(tmp_path, capsys):
    for name in ("one", "two"):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "transcripts.jsonl").write_text(json.dumps(conversation(["Hello there."])))
    sources = tmp_path / "source.py"
    sources.write_text('A = "Hello there, this is a fixed sentence."')
    assert (
        n.main(
            [
                str(tmp_path / "one"),
                str(tmp_path / "two"),
                "--fixed-sources",
                str(sources),
                "--name",
                "tiny",
                "--output-dir",
                str(tmp_path),
            ]
        )
        == 0
    )
    report = json.loads((tmp_path / "naturalness-tiny.json").read_text())
    assert report["overall"]["conversations"] == 2
    assert {c["source"] for c in report["conversations"]} == {"one", "two"}
    assert (
        n.main(
            [
                "--compare",
                str(tmp_path / "naturalness-tiny.json"),
                str(tmp_path / "naturalness-tiny.json"),
                "--name",
                "diff",
                "--output-dir",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert all(d["delta"] == 0 for d in json.loads((tmp_path / "naturalness-diff.json").read_text())["differences"])
    assert j.main([str(tmp_path / "one"), "--dry-run"]) == 0
    assert "TRANSCRIPT DATA" in capsys.readouterr().out
    assert not (tmp_path / "judge-report.json").exists()


def test_judge_format_and_validation():
    row = conversation(["Thanks!"])
    row["turns"][0]["plan"] = {"status": "ok", "slots": [{"start": "09:00", "end": "10:00", "title": "Forest walk"}]}
    prompt = j.build_prompt(row)
    assert "Forest walk" in prompt and "Thanks!" in prompt and "natural" in prompt
    assert j.parse_judgment(json.dumps(judgment()), 1)["overall"]["natural"] == 2
    with pytest.raises((ValueError, KeyError)):
        j.parse_judgment("{}", 1)
    bad = judgment()
    bad["turns"][0]["concise"] = True
    with pytest.raises(ValueError):
        j.parse_judgment(json.dumps(bad), 1)
    bad = judgment(2)
    bad["turns"][1]["turn"] = 1
    with pytest.raises(ValueError):
        j.parse_judgment(json.dumps(bad), 2)


def test_judge_retry_and_failure(monkeypatch):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert command[:7] == ["codex", "exec", "-m", "gpt-6.1-sol", "--sandbox", "read-only", "-o"]
        Path(command[7]).write_text("broken" if len(calls) == 1 else json.dumps(judgment()))
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(j.subprocess, "run", run)
    row = conversation(["Thanks!"])
    result = j.judge_conversation(row)
    assert result["attempts"] == 2 and len(calls) == 2
    report = j.judge_report([result], [row])
    assert report["overall"]["natural"] == 2
    assert len(report["low_scoring_turns"]) == 1
    assert "Thanks!" in j.markdown(report, "test")

    def broken(command, **kwargs):
        Path(command[7]).write_text("broken")
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(j.subprocess, "run", broken)
    failed = j.judge_conversation(row)
    assert failed["attempts"] == 2 and failed["error"]
    assert j.judge_report([failed], [row])["overall"]["failed_conversations"] == 1


def test_long_cases_shape():
    rows = n.load_transcripts([n.ROOT / "eval/dialogue/long_cases.jsonl"])
    assert len(rows) == 14
    assert sum(len(r["turns"]) for r in rows) == 352
    for lang in ("ja", "en"):
        cases = [r for r in rows if r["lang"] == lang]
        assert len(cases) == 7
        assert [r["id"] for r in cases] == [f"L3-{lang.upper()}-NAT-{i:03}" for i in range(1, 8)]
        for r in cases:
            assert 20 <= len(r["turns"]) <= 40
            assert "long_natural" in r["tags"]
            assert set(r["profile"]["interests"]) <= {"water", "wetland_forest"}
            for t in r["turns"]:
                if "answers" in t:
                    expected = "ORG-0001" if ("ねむの丘" in t["say"] or "Nemu no Oka" in t["say"]) else "ORG-0018"
                    assert t["answers"]["origin"] == expected
            assert all(t["expect"]["answer.lang"] == lang for t in r["turns"])


def test_runner_cases_applied_during_rescore(tmp_path, monkeypatch):
    from eval import dialogue_runner as runner

    paths = []
    for i in (1, 2):
        path = tmp_path / f"cases{i}.jsonl"
        path.write_text(json.dumps({"id": f"C{i}", "turns": [{"say": "hello", "expect": {"answer.regex": "new"}}]}))
        paths.append(path)
    directory = tmp_path / "results"
    directory.mkdir()
    rows = [
        {
            "id": f"C{i}",
            "today": "2026-10-28",
            "turns": [{"answer": "new", "input": {"expect": {"answer.regex": "old"}}, "events": []}],
        }
        for i in (1, 2)
    ]
    (directory / "transcripts.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    captured = []
    monkeypatch.setattr(runner, "write_report", lambda rows, *args: captured.extend(rows))
    assert runner_main(["--cases", ",".join(map(str, paths)), "--rescore", str(directory)]) == 0
    assert len(captured) == 2 and all(r["passed"] for r in captured)


def test_citations_excluded_from_all_repetition_metrics():
    citations = [
        "出典: guide.md > 1.4 見出し",
        "（出典: guide.md > 見出し）",
        "Source: guide.md > Heading",
        "Sources: guide.md > Heading",
        "guide.md > Heading",
    ]
    for citation in citations:
        out = n.analyze_conversation(
            conversation(["First body.\n" + citation, "Different body.\n" + citation]),
            [{"text": "Source: guide.md > Heading"}],
        )
        assert out["global_repeat_total"] == out["consec_exact"] == out["fixed_repeat"] == 0
        assert out["ngram_sim"]["mean"] == n.jaccard("First body.", "Different body.")
    assert n.split_sentences("Hello (Source: guide.md > 1.4 Topic). Next sentence.", "en") == [
        "Hello .",
        "Next sentence.",
    ]
    assert n.split_sentences("Read guide.md for version 1.4. Done!", "en") == [
        "Read guide.md for version 1.4.",
        "Done!",
    ]
    assert n.split_sentences("本文です（出典: guide.md > 見出し）。別の文。") == ["本文です。", "別の文。"]


def test_fixed_thresholds_and_longest_match_original_display():
    source = """
A = "shishigahana wetland"
B = "the knowledge base"
C = "rain is forecast"
PLACE = "Shishigahana Wetland Visitor Center."
D = "{name} please go now"
E = "{name} is already in your plan."
F = "{name} is already in your plan (from {time})."
G = "短い{name}です。"
H = "帰る前に忘れ物を確認してください。"
"""
    fragments = n.literal_fragments(source)
    assert all(
        bad not in fragments
        for bad in [
            "shishigahana wetland",
            "the knowledge base",
            "rain is forecast",
            "Shishigahana Wetland Visitor Center.",
            "{name} please go now",
            "短い{name}です。",
        ]
    )
    assert "帰る前に忘れ物を確認してください。" in fragments
    fixed = [{"text": value} for value in fragments]
    text = "Forest walk is already in your plan (from 9:10)."
    report = n.analyze([conversation([text, text.upper()])], fixed)
    out = report["overall"]
    assert out["fixed_repeat"] == 2
    assert len(out["fixed_lines"]) == 1
    assert out["fixed_lines"][0]["template"] == "{name} is already in your plan (from {time})."
    assert out["fixed_lines"][0]["text"] == text
    assert out["repeated_sentences"][0]["text"] == text
    rendered = n.markdown(report, "fixture")
    assert text in rendered
    assert n.normalize(text) not in rendered


def test_elapsed_subtotals_and_first_original():
    a = conversation(["First sentence.", "FIRST SENTENCE."], ["OK", "tell me something more"], "en")
    a["tags"] = ["trip", "mixed"]
    a["turns"][0]["elapsed_ms"] = 100
    a["turns"][1]["elapsed_ms"] = 500
    b = conversation(["日本語です。"], lang="ja")
    b["lang"] = "ja"
    b["tags"] = ["acks"]
    b["turns"][0]["elapsed_ms"] = 900
    report = n.analyze([a, b])
    assert report["overall"]["elapsed"]["median_ms"] == 500
    assert report["overall"]["elapsed"]["short_user_mean_ms"] == 500
    assert report["by_tag"]["trip"]["turns"] == report["by_tag"]["mixed"]["turns"] == 2
    assert report["by_tag"]["safety"]["turns"] == 0
    assert report["by_lang"]["ja"]["turns"] == 1
    assert report["by_lang"]["en"]["elapsed"]["short_user_mean_ms"] == 100
    assert report["overall"]["repeated_sentences"][0]["text"] == "First sentence."
    assert "種類: trip" in n.markdown(report, "fixture")
    assert "言語: ja" in n.markdown(report, "fixture")
    assert n.analyze([conversation(["No timing data."])])["overall"]["elapsed"]["count"] == 0


def test_first_original_can_precede_conversation_with_repetition():
    report = n.analyze([conversation(["First sentence."]), conversation(["FIRST SENTENCE.", "first sentence."])])
    assert report["overall"]["repeated_sentences"][0]["text"] == "First sentence."
