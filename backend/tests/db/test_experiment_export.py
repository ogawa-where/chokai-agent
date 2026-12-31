"""書き出し集計の検証"""

from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.usecases.records.experiment_export import (
    EVENT_COLUMNS,
    PARTICIPANT_COLUMNS,
    PLAN_COLUMNS,
    TURN_COLUMNS,
    event_rows,
    fmt_jst,
    load_participant,
    load_participants,
    participant_columns,
    participant_row,
    plan_rows,
    summary_markdown,
    turn_rows,
)
from tests.db.export_fixture import repos, seeded


@pytest.mark.asyncio
async def test_participant_row_counts(repos, seeded):
    a, b, c = [participant_row(d) for d in await load_participants(repos, None, None, None)]
    assert (a["login_id"], a["lang"]) == ("EXPA0001", "ja")
    assert tuple(a) == PARTICIPANT_COLUMNS
    assert a["ev_timeline_tap"] == 0
    assert (a["conversations"], a["user_turns"], a["unanswered_turns"], a["plan_turns"], a["question_turns"]) == (
        1,
        4,
        1,
        2,
        1,
    )
    assert (a["turns_to_first_plan"], a["snapshots"]) == (2, 5)
    assert [a["ev_" + k] for k in ("plan", "remove", "save", "route", "unsave", "chip", "set_condition")] == [
        2,
        1,
        1,
        1,
        0,
        1,
        1,
    ]
    assert (a["remove_too_hard"], a["remove_not_interested"]) == (1, 0)
    assert (a["proposed_activities"], a["proposed_ids"], a["dismissed_ids"]) == (3, "ACT-1;ACT-2;ACT-3", "ACT-2")
    assert (a["saved_plans"], a["saved_activity_ids"]) == (1, "ACT-1;ACT-3")
    assert (a["last_plan_status"], a["last_plan_date"]) == ("ok", "2026-11-03")
    assert (a["interests_initial"], a["interests_final"]) == ("waterfalls", "waterfalls:1.50;onsen:0.50")
    assert a["registered_at"] == "2026-11-03 10:00:00" and a["active_minutes"] > 0
    assert (b["saved_plans"], b["ev_unsave"], b["lang"]) == (0, 1, "en")
    assert [c[k] for k in ("conversations", "user_turns", "snapshots", "turns_to_first_plan", "interests_final")] == [
        0,
        0,
        0,
        "",
        "",
    ]
    assert [c[k] for k in ("first_seen", "last_seen", "active_minutes")] == ["", "", ""]


@pytest.mark.asyncio
async def test_with_names_adds_display_name(repos, seeded):
    row = participant_row(await load_participant(repos, seeded["a"]), True)
    assert tuple(row) == participant_columns(True)
    assert list(row)[:2] == ["login_id", "display_name"] and row["display_name"] == "A"


@pytest.mark.asyncio
async def test_turn_rows(repos, seeded):
    rows = turn_rows(await load_participant(repos, seeded["a"]))
    assert [r["turn_no"] for r in rows] == [1, 2, 3, 4]
    assert tuple(rows[0]) == TURN_COLUMNS
    assert TURN_COLUMNS[-2:] == ("llm_profile", "llm_model")
    assert all(row["llm_profile"] == row["llm_model"] == "" for row in rows)
    assert (rows[2]["tools"], rows[2]["citations"]) == ("search_knowledge", 1)
    assert rows[3]["assistant_text"] == rows[3]["answered_at"] == rows[3]["plan"] == ""
    assert rows[0]["plan"] is True and rows[0]["plan_status"] == "need_date"
    assert all(r["user_text"] for r in rows) and not any("plan_note" in str(r) for r in rows)


@pytest.mark.asyncio
async def test_plan_rows(repos, seeded):
    rows = plan_rows(await load_participant(repos, seeded["a"]))
    assert tuple(rows[0]) == PLAN_COLUMNS
    assert [(r["seq"], r["trigger"], r["kind"], r["status"]) for r in rows] == [
        (1, "chat", "plan", "need_date"),
        (2, "chat", "plan", "ok"),
        (3, "plan", "remove", "ok"),
        (4, "plan", "chip", "ok"),
        (5, "plan", "set_condition", "ok"),
    ]
    assert (rows[2]["afternoon"], rows[2]["dismissed"], rows[2]["saved"], rows[1]["saved"]) == ("ACT-3", 1, True, False)


@pytest.mark.asyncio
async def test_event_rows(repos, seeded):
    rows = event_rows(await load_participant(repos, seeded["a"]))
    assert tuple(rows[0]) == EVENT_COLUMNS
    assert [r["kind"] for r in rows] == ["plan", "plan", "remove", "save", "route", "chip", "set_condition"]
    assert (rows[2]["target"], rows[2]["reason"], rows[2]["action_kind"]) == ("ACT-2", "too_hard", "remove")
    assert [(r["target"], r["reason"]) for r in rows[3:]] == [("", ""), ("", ""), ("rain", ""), ("effort", "")]
    assert '"saved_id"' in rows[3]["detail"]
    assert '"origin_mode": "station"' in rows[4]["detail"] and rows[0]["target"] == ""


@pytest.mark.asyncio
async def test_filters(repos, seeded):
    assert [d.user for d in await load_participants(repos, seeded["b"].created_at, None, None)] == [
        seeded["b"],
        seeded["c"],
    ]
    assert [d.user for d in await load_participants(repos, None, None, ["EXPC0003"])] == [seeded["c"]]
    assert len(await load_participants(repos, None, seeded["a"].created_at + timedelta(days=1), None)) == 3
    assert await load_participants(repos, None, seeded["a"].created_at, None) == []
    assert await load_participants(repos, None, None, []) == []


@pytest.mark.asyncio
async def test_undo_and_restore_count_as_operations(repos, seeded):
    a, conv, s3 = seeded["a"], seeded["conv"], seeded["snaps"][-1]
    for kind in ("undo", "restore"):
        s = await repos.add_snapshot(
            conv.id,
            s3.payload,
            s3.state,
            {"kind": kind},
            "undo" if kind == "undo" else "plan",
            s3.id if kind == "undo" else None,
        )
        await repos.add_event(a.id, conv.id, kind, {"snapshot_id": s.id})
    d = await load_participant(repos, a)
    row = participant_row(d)
    assert (row["ev_undo"], row["ev_restore"], row["remove_too_hard"]) == (1, 1, 1)
    assert plan_rows(d)[-2]["undo_of"] == s3.id


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(datetime(2026, 11, 3, 1, 0), "2026-11-03 10:00:00", id="naive-utc"),
        pytest.param(datetime(2026, 11, 3, 1, 0, tzinfo=UTC), "2026-11-03 10:00:00", id="aware-utc"),
        pytest.param(
            datetime(2026, 11, 3, 10, 0, tzinfo=ZoneInfo("Asia/Tokyo")), "2026-11-03 10:00:00", id="aware-jst"
        ),
        pytest.param(None, "", id="none"),
    ],
)
def test_fmt_jst(value, expected):
    assert fmt_jst(value) == expected


@pytest.mark.asyncio
async def test_summary_markdown(repos, seeded):
    rows = [participant_row(d) for d in await load_participants(repos, None, None, None)]
    md = summary_markdown(rows, generated_at=seeded["a"].created_at, filters={"since": "2026-11-03"})
    assert "2026-11-03 10:00:00 JST" in md and "since: 2026-11-03" in md
    assert "参加者: 3・会話: 2・発話: 5・snapshot: 6・登録: 1" in md
    assert "| EXPA0001 | ja | 4 | 2 | 1 | 1 |" in md
    assert "| EXPB0002 | en |" in md and "| EXPC0003 | ja |" in md
    assert "unanswered_turns" in md


@pytest.mark.asyncio
async def test_multiple_conversations_and_unanswered_boundaries(repos, seeded):
    from dataclasses import replace

    d = await load_participant(repos, seeded["a"])
    conv2 = await repos.create_conversation(d.user.id, "別の会話")
    first = await repos.add_message(conv2.id, "user", "質問1", {})
    await repos.add_message(conv2.id, "user", "質問2\n続き", {})
    await repos.add_message(
        conv2.id,
        "assistant",
        "回答\n続き",
        {"plan": False, "tools": [{"tool": "custom_tool"}], "replace_reasons": ["雨", "休業"]},
    )
    loaded = await load_participant(repos, d.user)
    # 会話2の発話が会話1より早い場合も、最初の完成プランまでの数は時刻で決まる。
    messages = {
        **loaded.messages,
        conv2.id: [replace(m, created_at=d.user.created_at) for m in loaded.messages[conv2.id]],
    }
    loaded = replace(loaded, messages=messages)
    rows = turn_rows(loaded)
    assert [r["turn_no"] for r in rows] == [1, 2, 3, 4, 1, 2]
    assert rows[-2]["assistant_text"] == "" and rows[-2]["user_text"] == first.content
    assert rows[-1]["user_text"] == "質問2\n続き" and rows[-1]["assistant_text"] == "回答\n続き"
    assert (rows[-1]["tools"], rows[-1]["replace_reasons"], rows[-1]["plan"]) == ("custom_tool", "雨;休業", False)
    row = participant_row(loaded)
    assert (row["user_turns"], row["unanswered_turns"], row["question_turns"], row["turns_to_first_plan"]) == (
        6,
        2,
        2,
        4,
    )


@pytest.mark.asyncio
async def test_missing_action_unknown_event_and_other_slots(repos, seeded):
    a, conv = seeded["a"], seeded["conv"]
    snapshot = await repos.add_snapshot(
        conv.id,
        {
            "status": "ok",
            "slots": [
                {"slot": "morning", "activity_id": "ACT-1"},
                {"slot": "morning", "activity_id": "ACT-4"},
                {"slot": "lunch", "activity_id": "ACT-5"},
                {"slot": "afternoon", "activity_id": None},
            ],
            "excluded": ["x", "y"],
        },
        {},
        {"kind": "set_condition", "key": "effort", "value": "easy"},
        "plan",
        None,
    )
    await repos.add_event(a.id, conv.id, "set_condition", {"snapshot_id": snapshot.id, "action_kind": "set_condition"})
    await repos.add_event(a.id, None, "remove", {"snapshot_id": 999999})
    await repos.add_event(a.id, None, "future_kind", {"undo_of": 123, "note": "日本語"})
    d = await load_participant(repos, a)
    row = participant_row(d)
    assert row["remove_none"] == 1 and row["ev_remove"] == 2 and "ev_future_kind" not in row
    assert row["proposed_ids"] == "ACT-1;ACT-2;ACT-3;ACT-4;ACT-5"
    plan = plan_rows(d)[-1]
    assert (plan["morning"], plan["afternoon"], plan["slots_other"], plan["excluded"]) == (
        "ACT-1;ACT-4",
        "",
        "ACT-5",
        2,
    )
    events = event_rows(d)
    assert events[-3]["target"] == "effort"
    assert events[-2]["conversation_id"] == events[-2]["reason"] == ""
    assert events[-1]["detail"] == '{"note": "日本語"}'


def test_summary_empty():
    md = summary_markdown([], generated_at=datetime(2026, 11, 3, tzinfo=UTC), filters={})
    assert "参加者: 0・会話: 0・発話: 0・snapshot: 0・登録: 0" in md
    assert "絞り込み: なし" in md


@pytest.mark.asyncio
async def test_plan_note_does_not_end_pending_turn(repos):
    """操作メモを挟んでも次の答えと対応する"""
    user = await repos.create_user("NOTE0001", "A", "ja")
    conv = await repos.create_conversation(user.id, "旅")
    await repos.add_message(conv.id, "user", "質問", {})
    await repos.add_message(conv.id, "user", "操作", {"kind": "plan_note"})
    await repos.add_message(conv.id, "assistant", "回答", {})
    data = await load_participant(repos, user)
    rows = turn_rows(data)
    assert len(rows) == 1 and rows[0]["assistant_text"] == "回答"
    assert participant_row(data)["unanswered_turns"] == 0


@pytest.mark.asyncio
async def test_plan_assistant_rows_do_not_answer_typed_turns(repos):
    user = await repos.create_user("PAIR0001", "User", "ja")
    conv = await repos.create_conversation(user.id, "Trip")
    await repos.add_message(conv.id, "user", "typed request", {})
    await repos.add_message(conv.id, "assistant", "pending question", {"kind": "plan_question"})
    await repos.add_message(conv.id, "user", "tap answer", {"kind": "plan_note", "answer": "tomorrow"})
    await repos.add_message(conv.id, "assistant", "plan sentence", {"kind": "plan_reply"})
    await repos.add_message(conv.id, "assistant", "real answer", {})
    d = await load_participant(repos, user)
    rows = list(turn_rows(d))
    assert len(rows) == 1
    assert rows[0]["user_text"] == "typed request"
    assert rows[0]["assistant_text"] == "real answer"


@pytest.mark.asyncio
async def test_day_event_fields(repos, seeded):
    user, conv = seeded["a"], seeded["conv"]
    await repos.add_event(
        user.id, conv.id, "lunch_chosen", {"position": "morning", "spot_id": "LUNCH-1", "near": None, "source": "text"}
    )
    await repos.add_event(
        user.id,
        conv.id,
        "activity_count",
        {"total": 3, "morning": 2, "afternoon": 1, "pace": "full", "lunch_spot_id": "LUNCH-1", "packed": False},
    )
    data = await load_participant(repos, user)
    lunch, count = event_rows(data)[-2:]
    assert (lunch["position"], lunch["spot_id"], lunch["source"]) == ("morning", "LUNCH-1", "text")
    assert (count["total"], count["morning"], count["packed"]) == (3, 2, False)
    summary = participant_row(data)
    assert summary["ev_lunch_chosen"] == summary["ev_activity_count"] == 1


@pytest.mark.asyncio
async def test_screen_and_suggestion_event_counts(repos, seeded):
    user = seeded["a"]
    await repos.add_event(user.id, None, "timeline_tap", {"kind": "pin", "no": 1})
    row = participant_row(await load_participant(repos, user))
    assert row["ev_timeline_tap"] == 1
