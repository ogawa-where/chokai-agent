"""対話試験の述語を I/O なしで検証する"""

import json
import sys
from datetime import UTC, date, datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from eval.dialogue.predicates import answer_language, check, evaluate, resolve_date, resolve_refs
from eval.dialogue_runner import normalize, parse_sse


@pytest.fixture
def record():
    p = {
        "status": "ok",
        "date": "2026-10-20",
        "snapshot_id": 2,
        "plan_state": {
            "conditions": {"start_time": {"value": 780}, "end_time": {"value": 960}, "pets": {"value": True}},
            "dismissed": [{"id": "ACT-1"}],
            "pinned": {"afternoon": "ACT-2"},
        },
        "slots": [{"slot": "afternoon", "activity_id": "ACT-2", "tags": ["water"]}],
        "assumptions": [{"key": "pets", "inferred": True}],
        "chips": [{"id": "avoid:water"}],
        "time_chips": [],
        "date_chips": [{"id": "date:tomorrow"}],
        "suggest_new_conversation": True,
        "change_note": "変更しました",
        "notes": ["安全に注意"],
    }
    return {
        "status": 200,
        "events": [{"event": "plan", "data": p}],
        "answer": "Please check 「元滝」.",
        "plan": p,
        "done": {"citations": [{"doc": "04.md"}]},
        "replace_reasons": ["plan_updated"],
        "tools": [{"tool": "search_knowledge"}],
        "snapshot_id": 2,
        "prev_plan": {"snapshot_id": 1, "slots": [{"slot": "afternoon", "activity_id": "ACT-1"}]},
        "prev_ref": "ACT-1",
        "logged_kinds": ["chat", "plan"],
    }


@pytest.mark.parametrize(
    "name,expected",
    [
        ("plan.status", "ok"),
        ("plan.date", "+1"),
        ("plan.start", 780),
        ("plan.end", 960),
        ("plan.slots_min", 1),
        ("plan.slots_max", 2),
        ("plan.slot_has_tag", {"slot": "afternoon", "tag": "water"}),
        ("plan.dismissed_includes", "$prev"),
        ("plan.pinned", {"slot": "afternoon", "ref": "ACT-2"}),
        ("plan.condition", {"key": "pets", "value": True}),
        ("plan.assumption_inferred", {"key": "pets", "bool": True}),
        ("plan.chips_include", "avoid:"),
        ("plan.time_chips", False),
        ("plan.date_chips", True),
        ("plan.suggest_new", True),
        ("plan.change_note_regex", "変更"),
        ("plan.notes_regex", "安全"),
        ("no_rebuild", False),
        ("rebuild", True),
        ("answer.lang", "en"),
        ("answer.regex", "Please"),
        ("answer.not_regex", "unsafe"),
        ("answer.has_citation", True),
        ("answer.replace_reasons_include", ["plan_updated"]),
        ("tools_any", ["grep_knowledge", "search_knowledge"]),
        ("tools_none", ["plan_day"]),
        ("http.status", 200),
        ("event.kind_logged", "plan"),
    ],
)
def test_all_predicates(record, name, expected):
    assert check(name, expected, record, today=date(2026, 10, 19))


@pytest.mark.parametrize(
    "name,expected",
    [
        ("plan.status", "none"),
        ("plan.date", "unset"),
        ("plan.start", 0),
        ("plan.end", 0),
        ("plan.slots_min", 2),
        ("plan.slots_max", 0),
        ("plan.slot_has_tag", {"slot": "morning", "tag": "water"}),
        ("plan.dismissed_includes", "ACT-X"),
        ("plan.pinned", {"slot": "morning", "ref": "ACT-2"}),
        ("plan.condition", {"key": "pets", "value": False}),
        ("plan.assumption_inferred", {"key": "pets", "bool": False}),
        ("plan.chips_include", "missing:"),
        ("plan.time_chips", True),
        ("plan.date_chips", False),
        ("plan.suggest_new", False),
        ("plan.change_note_regex", "missing"),
        ("plan.notes_regex", "missing"),
        ("no_rebuild", True),
        ("rebuild", False),
        ("answer.lang", "ja"),
        ("answer.regex", "missing"),
        ("answer.not_regex", "Please"),
        ("answer.has_citation", False),
        ("answer.replace_reasons_include", ["missing"]),
        ("tools_any", ["missing"]),
        ("tools_none", ["search_knowledge"]),
        ("http.status", 500),
        ("event.kind_logged", "missing"),
    ],
)
def test_failures(record, name, expected):
    assert not check(name, expected, record, today=date(2026, 10, 19))


@pytest.mark.parametrize(
    "text,lang",
    [
        ("日本語の回答です。", "ja"),
        ("Please check the information.", "en"),
        ("See 「日本語の非常に長い体験の名前」.", "en"),
        ('確認してね "Long English quotation"', "ja"),
        ("Don't go alone.", "en"),
        ('『英語 "quoted"』日本語', "ja"),
        ("`日本語` English", "en"),
        ("'日本語' English", "en"),
        ("123!?", None),
    ],
)
def test_language(text, lang):
    assert answer_language(text) == lang


def test_dates():
    today = date(2026, 10, 19)
    assert resolve_date("+0", today) == "2026-10-19"
    assert resolve_date("+1", today) == "2026-10-20"
    assert resolve_date("next:mon", today) == "2026-10-26"
    assert resolve_date("next:sat", today) == "2026-10-24"
    assert resolve_date("2027-01-01", today) == "2027-01-01"
    assert resolve_date("unset", today) is None
    assert resolve_date("+0", datetime(2026, 10, 19, 23, tzinfo=UTC)) == "2026-10-20"


def test_refs(record):
    assert resolve_refs({"id": ["$slot.afternoon.0", "$prev"]}, record["prev_plan"], "X") == {"id": ["ACT-1", "X"]}
    with pytest.raises(ValueError):
        resolve_refs("$prev")
    with pytest.raises(IndexError):
        resolve_refs("$slot.morning.0", record["prev_plan"])


def test_rebuild_kept_snapshot(record):
    record["snapshot_id"] = 1
    assert check("no_rebuild", True, record)
    record["events"] = []
    record["snapshot_id"] = 9
    assert check("no_rebuild", True, record)


def test_absent_and_unknown():
    assert check("plan.status", "none", {})
    assert check("answer.has_citation", False, {})
    assert not check("answer.lang", "ja", {})
    assert not evaluate({"unknown": True}, {})[0]["passed"]
    assert not evaluate({"plan.date": "wrong"}, {})[0]["passed"]


def test_sse_replacement_and_action():
    events = parse_sse(
        'event: token\r\ndata: {"text":"old"}\r\n\r\nevent: answer_replace\ndata: {"text":"new","reasons":["plan_updated"]}\n\nevent: done\ndata: {}\n\n'
    )
    r = normalize(200, events)
    assert r["answer"] == "new" and r["replace_reasons"] == ["plan_updated"] and r["done"] == {}
    r = normalize(200, [], {"snapshot_id": 1}, {"plan": {"snapshot_id": 2}, "snapshot_id": 2})
    assert check("rebuild", True, r)


def test_readme_refs(record):
    p = record["plan"]
    assert resolve_refs("$date_chip.0", p) == "date:tomorrow"
    assert resolve_refs("$date_id.next:sat", today="2026-10-19") == "date:2026-10-24"
    assert resolve_refs({"chip_id": "$avoid_prev_tag"}, p, "ACT-1", activity_tags={"ACT-1": ["water", "onsen"]}) == {
        "chip_id": "avoid:water"
    }
    with pytest.raises((KeyError, ValueError)):
        resolve_refs("$avoid_prev_tag", p)


@pytest.mark.parametrize(
    "name,expected,passed",
    [
        ("plan.dismissed_excludes", "ACT-X", True),
        ("plan.dismissed_excludes", "$prev", False),
        ("plan.pinned", {"slot": "morning", "ref": None}, True),
        ("plan.start", None, False),
        ("plan.end", None, False),
        ("plan.interest_liked", "onsen", True),
        ("plan.interest_liked", "water", False),
        ("plan.interest_liked", "missing", False),
        ("plan.slot_has_tag", {"slot": "*", "tag": "water"}, True),
        ("saved.count", 2, True),
        ("saved.count", 1, False),
        ("http.statuses_include", [200, 409], True),
        ("http.statuses_include", [503], False),
    ],
)
def test_readme_predicates(record, name, expected, passed):
    record["plan"]["plan_state"]["interests"] = {
        "onsen": {"mean": 1, "avoid": False},
        "water": {"mean": 1, "avoid": True},
    }
    record.update(saved_count=2, statuses=[200, 409])
    assert check(name, expected, record) == passed


def test_unknown_predicate_reason():
    verdict = evaluate({"unrecognized.key": True}, {})[0]
    assert not verdict["passed"]
    assert "unknown predicate unrecognized.key" in verdict["reason"]


@pytest.mark.parametrize(
    "text,lang",
    [
        ("See “日本語の非常に長い体験の名前”.", "en"),
        ("確認してね ‘Long English quotation’", "ja"),
        ("don’t go alone", "en"),
        ("確認 ‘unpaired English quotation", "en"),
    ],
)
def test_review_curly_quotes(text, lang):
    """対のある引用だけを言語判定から除く"""
    assert answer_language(text) == lang


# 体験・関心の札の述語と、段を期待していない手の「おまかせ」
def _options_plan():
    return {
        "status": "need_experience",
        "plan_state": {"pinned": {}},
        "question": {
            "kind": "experience",
            "key": "experience",
            "text": "どれが気になりますか？",
            "options": [
                {"label": "元滝伏流水 散策", "action": {"kind": "set_condition", "key": "focus", "value": "ACT-0601"}},
                {"label": "水の旅", "action": {"kind": "set_condition", "key": "interest", "value": "water"}},
                {"label": "おまかせで組む", "action": {"kind": "chip", "chip_id": "omakase"}},
            ],
        },
    }


def test_option_refs_and_predicates():
    from eval.dialogue_runner import needs_auto_omakase, option_placeholders

    p = _options_plan()
    assert resolve_refs("$option.0", p) == "ACT-0601"
    assert resolve_refs("$option.1", p) == "water"
    assert resolve_refs("$option.2", p) == "omakase"
    rec = {"plan": p, "prev_plan": p}
    assert check("plan.question_kind", "experience", rec)
    assert check("plan.options_min", 3, rec) and not check("plan.options_min", 4, rec)
    pinned = {"plan": {"plan_state": {"pinned": {"morning": "ACT-0601"}}}, "prev_plan": p}
    assert check("plan.pinned_any", "$option.0", pinned)
    assert not check("plan.pinned_any", "ACT-9999", pinned)
    assert check("plan.question_kind", "condition", {"plan": {"question": {"key": "party"}}})
    assert option_placeholders("{option.0}がいいです", p) == "元滝伏流水 散策がいいです"
    assert needs_auto_omakase({"expect": {"plan.status": "ok"}}, {"status": 200, "plan": p})
    assert not needs_auto_omakase({"expect": {"plan.status": "need_experience"}}, {"status": 200, "plan": p})
    assert not needs_auto_omakase({"expect": {}, "keep_options": True}, {"status": 200, "plan": p})
    assert not needs_auto_omakase({"expect": {}}, {"status": 200, "plan": {"status": "ok"}})


def test_day_predicates_count_only_activities(record):
    record["plan"]["slots"] += [
        {"slot": "afternoon", "kind": "lunch", "lunch": {"spot_id": "LUNCH-1"}},
        {"slot": "afternoon", "kind": "free"},
    ]
    assert check("plan.count_min", {"afternoon": 1}, record)
    assert not check("plan.count_min", {"afternoon": 2}, record)
    assert check("plan.lunch_kind", "lunch", record)
    assert not check("plan.lunch_kind", "lunch_placeholder", record)
    record["plan"]["plan_state"]["day"] = {"pace": "slow"}
    assert check("plan.day", {"pace": "slow"}, record)
    assert not check("plan.day", {"pace": "full"}, record)
    assert not check("plan.count_increased", "afternoon", record)
    record["plan"]["slots"].append({"slot": "afternoon", "activity_id": "ACT-3"})
    assert check("plan.count_increased", "afternoon", record)


def test_plan_status_accepts_a_list(record):
    """天気しだいで no_plan も正しい答えになる台本（犬連れ・雨）"""
    assert check("plan.status", ["ok", "no_plan"], record)
    assert not check("plan.status", ["need_date", "no_plan"], record)


@pytest.mark.parametrize("today_wd", range(7))
def test_ambiguous_date_scripts_confirm_coming_day(today_wd):
    import json
    from datetime import timedelta

    from eval.dialogue_runner import resolve_placeholders

    today = date(2026, 10, 26) + timedelta(days=today_wd)
    path = Path(__file__).resolve().parents[2] / "eval/dialogue/cases.jsonl"
    cases = [json.loads(line) for line in path.read_text().splitlines()]
    for case in cases:
        if case["id"] not in ("L2-EN-DATE-001", "L2-EN-OP-003"):
            continue
        expanded = resolve_placeholders(case, today.isoformat())
        changes = [t for t in expanded["turns"] if t.get("say", "").startswith("Actually,")]
        assert len(changes) == 1
        if today_wd < 2:
            assert changes[0]["expect"]["plan.status"] == "need_date"
        else:
            assert "plan.date" in changes[0]["expect"]
        answers = [t for t in expanded["turns"] if t.get("when") == "ambiguous_far_weekday" and "act" in t]
        assert len(answers) == (1 if today_wd < 2 else 0)
        if answers:
            answer = answers[0]
            chips = [{"date": "2026-10-31"}, {"date": "2026-11-07"}]
            assert check("plan.date_chips_count", 2, {"plan": {"date_chips": chips}})
            assert not check("plan.date_chips_count", 2, {"plan": {"date_chips": chips[:1]}})
            assert (
                resolve_refs(answer["act"]["chip_id"], today=today) == "date:" + (today + timedelta(days=5)).isoformat()
            )
            assert resolve_date(answer["expect"]["plan.date"], today) == (today + timedelta(days=5)).isoformat()


def test_plan36_auto_intake_options():
    from eval.dialogue.predicates import JST
    from eval.dialogue_runner import intake_option

    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import PlanState
    from app.usecases.planning.apply.stay import stay_question
    from app.usecases.planning.core.origin import origin_question
    from app.usecases.planning.core.plan_context import PlanContext

    data = get_planning_data()
    state = PlanState()
    state.conditions.visit_date.value = date(2027, 7, 15)
    ctx = PlanContext.build(data, state, datetime(2027, 7, 14, 20, tzinfo=JST), None)
    payload = dict(plan_state=state.model_dump(mode="json"))
    question = stay_question(state, ctx).model_dump(mode="json")
    assert intake_option(question, {}, payload)["action"]["chip_id"] == "stay:full"
    assert (
        intake_option(question, dict(start_time="13:00", end_time="17:00"), payload)["action"]["chip_id"] == "stay:pm"
    )
    assert intake_option(question, dict(start_time=600, end_time=900), payload)["action"]["chip_id"] == "stay:custom"
    assert (
        intake_option(question, dict(start_time="10:00", end_time="sunset"), payload)["action"]["chip_id"]
        == "stay:from600"
    )
    assert intake_option(question, dict(start_time=540, end_time="sunset"), payload)["action"]["chip_id"] == "stay:full"
    question = origin_question(state, data).model_dump(mode="json")
    assert intake_option(question, {}, payload)["action"]["chip_id"] == "origin:ORG-0006"
    assert intake_option(question, dict(origin="ORG-0001"), payload)["action"]["chip_id"] == "origin:ORG-0001"
    assert intake_option(question, dict(origin="here:39.30,140.00"), payload)["action"]["value"] == "here:39.30,140.00"
    assert (
        intake_option(dict(key="start_past", options=[dict(action=dict(chip_id="time:now"))]), {}, payload)["action"][
            "chip_id"
        ]
        == "time:now"
    )


@pytest.mark.parametrize(
    "name",
    [
        "plan.activities_lt_prev",
        "plan.activities_gt_prev",
        "plan.end_gt_prev",
        "plan.lunch_kept",
        "answer.differs_prev",
    ],
)
def test_context_predicates_require_previous(name):
    assert not check(name, True, {})


def test_context_edit_predicates():
    old = {
        "slots": [
            {"activity_id": "A", "end": "12:00"},
            {"activity_id": "B", "end": "15:00"},
            {"kind": "lunch", "lunch": {"spot_id": "L"}},
        ],
        "return_leg": {"time": "15:30"},
    }
    new = {
        "slots": [{"activity_id": "A", "end": "12:00"}, {"kind": "lunch", "lunch": {"spot_id": "L"}}],
        "return_leg": {"time": "14:00"},
    }
    r = {"prev_plan": old, "plan": new, "prev_answer": "前の回答。", "answer": "変更しました。"}
    assert check("plan.activities_lt_prev", True, r)
    assert not check("plan.activities_gt_prev", True, r)
    assert check("plan.lunch_kept", True, r)
    new["slots"][-1]["lunch"]["spot_id"] = "X"
    assert not check("plan.lunch_kept", True, r)
    assert check("plan.lunch_or_explanation", True, r)
    new["slots"][-1]["lunch"] = {}
    assert not check("plan.lunch_or_explanation", True, r)
    r["answer"] = "近くに昼食の場所が見つかりませんでした。お弁当を持参できます。"
    assert check("plan.lunch_or_explanation", True, r)
    r["answer"] = "No lunch spot is available. Bring a picnic instead."
    assert check("plan.lunch_or_explanation", True, r)
    r["answer"] = "前の回答。"
    assert not check("answer.differs_prev", True, r)
    r["answer"] = "変更しました。"
    assert check("answer.differs_prev", True, r)
    new["slots"].extend([{"activity_id": "C", "end": "16:00"}, {"activity_id": "D", "end": "17:00"}])
    new["return_leg"]["time"] = "17:30"
    assert check("plan.activities_gt_prev", True, r)
    assert check("plan.end_gt_prev", True, r)
    # 上限時刻だけ延ばしても、実際の帰着が早ければ失敗。
    new["return_leg"]["time"] = "14:00"
    assert not check("plan.end_gt_prev", True, r)


@pytest.mark.parametrize(
    "answer,passed",
    [
        ("同じ文です。同じ文です。", False),
        ("この近くに、店がありません。この近くに店がありません。", False),
        ("Same sentence. Same sentence.", False),
        ("一文目。\n二文目。", True),
        ("Same sentence!\nSame sentence?", False),
        ("11:00に出発です。12:00に到着です。", True),
    ],
)
def test_context_duplicate_sentence(answer, passed):
    assert check("answer.no_dup_sentence", True, {"answer": answer}) == passed


@pytest.mark.parametrize(
    "answer,count",
    [
        ("", 0),
        ("出発を10:30にしました。お昼は同じです！温泉は最後です？", 3),
        ("Changed the start. Kept lunch! Ready?", 3),
        ("Really?! Yes!!", 2),
        ("It is 1.5 km away. Leave at 10:30.", 2),
        ("Leave at 10 a.m. instead. Return at 4 p.m.", 2),
        ("Leave at 10 a.m. Lunch stays the same.", 2),
        ("Meet Dr. Smith at 9 A.M. instead, e.g. by the entrance.", 1),
        ("Changed the start\nand kept lunch", 1),
        ("Changed the start. Lunch stays the same", 2),
        ("一文目。二文目。三文目。四文目。", 4),
    ],
)
def test_answer_max_sentences(answer, count):
    assert check("answer.max_sentences", count, {"answer": answer})
    if count:
        assert not check("answer.max_sentences", count - 1, {"answer": answer})


# 札をめくる・聞き取り中の名指し・見ごろ
def _cards(*ids):
    return {
        "status": "need_experience",
        "plan_state": {},
        "question": {
            "kind": "experience",
            "key": "experience",
            "text": "",
            "options": [
                *(
                    {"label": i, "activity_id": i, "action": {"kind": "set_condition", "key": "focus", "value": i}}
                    for i in ids
                ),
                {"label": "おまかせで組む", "action": {"kind": "chip", "chip_id": "omakase"}},
            ],
        },
    }


def test_plan58_options_disjoint_prev():
    assert check("plan.options_disjoint_prev", True, {"prev_plan": _cards("A", "B"), "plan": _cards("C", "D")})
    assert not check("plan.options_disjoint_prev", True, {"prev_plan": _cards("A", "B"), "plan": _cards("B", "C")})
    # focus の value だけの札も体験として数える
    only_value = _cards()
    only_value["question"]["options"].insert(
        0, {"label": "A", "action": {"kind": "set_condition", "key": "focus", "value": "A"}}
    )
    assert not check("plan.options_disjoint_prev", True, {"prev_plan": _cards("A"), "plan": only_value})
    # 比べる札が無ければ通さない
    assert not check("plan.options_disjoint_prev", True, {"prev_plan": None, "plan": _cards("C")})
    assert not check("plan.options_disjoint_prev", True, {"prev_plan": _cards("A"), "plan": _cards()})


def test_plan58_named_reflected():
    spec = {"activity": "ACT-0407", "regex": "竜ヶ原湿原[^。]*(雨|季節|期間外|休み|組めません|外し|入れていません)"}
    placed = {"plan": {"slots": [{"activity_id": "ACT-0407"}]}, "answer": ""}
    assert check("named.reflected", spec, placed)
    card = {
        "plan": {"slots": [{"activity_id": "ACT-0101"}]},
        "answer": "明後日のプランです。",
        "question_texts": [
            "「竜ヶ原湿原 木道周回（祓川）」は雨の予報のため、この日は組めません。近い体験から選んでください。"
        ],
    }
    assert check("named.reflected", spec, card)
    silent = {"plan": {"slots": [{"activity_id": "ACT-0101"}]}, "answer": "竜ヶ原湿原ですね。明後日のプランです。"}
    assert not check("named.reflected", spec, silent)


def _peak_record(peak_first, answer, reason="", question_texts=()):
    return {
        "plan": {
            "plan_state": {"peak_first": peak_first},
            "slots": [{"activity_id": "ACT-0407", "reason": {"text": reason}}],
        },
        "answer": answer,
        "question_texts": list(question_texts),
    }


def test_plan58_peak_explained():
    ok = _peak_record(True, "紅葉の見ごろは「竜ヶ原湿原 木道周回（祓川）」で楽しめます。")
    assert check("peak.explained", True, ok) and "peak_skipped" not in ok
    assert check(
        "peak.explained",
        True,
        _peak_record(
            True, "紅葉の見ごろの場所（竜ヶ原湿原 木道周回（祓川）など）は雨の予報のため入れられませんでした。"
        ),
    )
    assert check(
        "peak.explained",
        True,
        _peak_record(
            True,
            "Here is your plan. You can enjoy the autumn leaves at Ryugahara.",
            "The autumn leaves are at their best",
        ),
    )
    # 見ごろを優先したのに季節の語も見ごろも言わない
    assert not check("peak.explained", True, _peak_record(True, "明後日のプランです。"))
    assert not check(
        "peak.explained",
        True,
        _peak_record(True, "明後日のプランです。", question_texts=["見ごろの場所を優先しますか？"]),
    )
    skipped = _peak_record(None, "明後日のプランです。")
    assert check("peak.explained", True, skipped) and skipped["peak_skipped"] is True


def test_plan58_intake_cases():
    path = Path(__file__).resolve().parents[2] / "eval/dialogue/cases.jsonl"
    cases = {c["id"]: c for c in map(json.loads, path.read_text().splitlines())}
    for cid in ("L2-JA-INTAKE-058", "L2-EN-INTAKE-058"):
        case = cases[cid]
        assert case["tags"] == ["plan58"] and case["llm_dependent"] is True
        turns = case["turns"]
        assert turns[0]["values"] == ["move", "unique"] and turns[0]["keep_options"] and turns[1]["keep_options"]
        assert turns[1]["expect"]["plan.options_disjoint_prev"] is True
        assert turns[3]["expect"]["named.reflected"]["activity"] == "ACT-0407"
        assert turns[3]["expect"]["peak.explained"] is True


@pytest.mark.parametrize(
    "old,new,same",
    [
        (["A", "B"], ["A", "B"], True),
        (["A", "B"], ["B", "A"], False),
        (["A", "B"], ["A"], False),
    ],
)
def test_activity_order_same_prev(old, new, same):
    record = {
        "prev_plan": {"slots": [{"activity_id": aid} for aid in old]},
        "plan": {"slots": [{"activity_id": aid} for aid in new]},
    }
    assert check("plan.activities_order_same_prev", same, record)
    assert not check("plan.activities_order_same_prev", not same, record)


def test_activity_order_needs_previous_plan():
    assert not check("plan.activities_order_same_prev", True, {"plan": {"slots": []}})


@pytest.mark.parametrize(
    "starts,passed",
    [
        (["8:00", "13:00"], True),
        (["7:59", "13:00"], False),
        ([], False),
    ],
)
def test_slots_start_min(starts, passed):
    assert check("plan.slots_start_min", 480, {"plan": {"slots": [{"start": s} for s in starts]}}) == passed


@pytest.mark.parametrize("status", ["ok", "no_plan"])
def test_b3_completed_plan_question_predicates(status):
    record = {"plan": {"status": status}}
    assert check("question.has_free_text", True, record)
    assert not check("question.has_free_text", False, record)
    assert check("question.not_repeat_prev", True, record)
    record["prev_plan"] = {"status": "need_time"}
    assert check("question.not_repeat_prev", True, record)


def test_b3_present_question_still_repeats():
    record = {
        "plan": {"status": "need_question", "question": {"key": "origin"}},
        "prev_plan": {"status": "need_question", "question": {"key": "origin"}},
    }
    assert not check("question.not_repeat_prev", True, record)
    assert check("question.has_free_text", True, record)
