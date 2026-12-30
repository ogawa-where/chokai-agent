"""集計用の共通データ"""

from datetime import UTC, datetime, timedelta, timezone

import pytest
import pytest_asyncio

from app.crud.repos_memory import MemoryRepos


@pytest.fixture
def repos():
    return MemoryRepos()


async def seed(repos):
    """3人の発話・操作・登録を作る"""
    a = await repos.create_user("EXPA0001", "A", "ja")
    conv = await repos.create_conversation(a.id, "旅")
    # 実の snapshot と同じ形：state は会話の分だけ（嗜好は split_state で外れる）、関心は payload の plan_state にある
    state = {"pinned": {}, "history": []}
    interests = {
        "waterfalls": {"mean": 2.0, "n": 1.0, "status": "inferred"},
        "onsen": {"mean": 0.0, "n": 0.0, "status": "inferred"},
    }

    async def chat(text, payload):
        await repos.add_message(conv.id, "user", text, {})
        s = await repos.add_snapshot(conv.id, payload, state, None, "chat", None)
        await repos.add_message(
            conv.id,
            "assistant",
            "提案です",
            {
                "plan": True,
                "snapshot_id": s.id,
                "tools": [{"tool": "plan_day"}],
                "citations": [],
                "replace_reasons": [],
            },
        )
        await repos.add_event(
            a.id, conv.id, "plan", {"snapshot_id": s.id, "trigger": "chat", "action_kind": None, "undo_of": None}
        )
        return s

    s1 = await chat(
        "明日、子どもと",
        {"status": "need_date", "date": None, "slots": [], "plan_state": {**state, "interests": interests}},
    )
    p2 = {
        "status": "ok",
        "date": "2026-11-03",
        "mode": "fair",
        "area": "yuza",
        "slots": [{"slot": "morning", "activity_id": "ACT-1"}, {"slot": "afternoon", "activity_id": "ACT-2"}],
        "dismissed_items": [],
    }
    s2 = await chat("11月3日", p2)
    p3 = {
        **p2,
        "slots": [{"slot": "morning", "activity_id": "ACT-1"}, {"slot": "afternoon", "activity_id": "ACT-3"}],
        "dismissed_items": [{"activity_id": "ACT-2", "reason": "too_hard"}],
    }
    s3 = await repos.add_snapshot(
        conv.id, p3, state, {"kind": "remove", "activity_id": "ACT-2", "reason": "too_hard"}, "plan", None
    )
    await repos.add_message(conv.id, "user", "却下しました", {"kind": "plan_note"})
    await repos.add_event(
        a.id, conv.id, "remove", {"snapshot_id": s3.id, "trigger": "plan", "action_kind": "remove", "undo_of": None}
    )
    await repos.add_message(conv.id, "user", "元滝の駐車場は？", {})
    await repos.add_message(
        conv.id,
        "assistant",
        "駐車場があります",
        {"plan": False, "tools": [{"tool": "search_knowledge"}], "citations": [{"id": "x"}]},
    )
    saved_a = await repos.save_plan(a.id, conv.id, s3.id, "旅", "a")
    await repos.add_event(a.id, conv.id, "save", {"saved_id": saved_a.id, "snapshot_id": s3.id})
    await repos.add_event(
        a.id,
        conv.id,
        "route",
        {
            "snapshot_id": s3.id,
            "origin": None,
            "origin_mode": "station",
            "origin_ref": "ORG-0001",
            "legs": 0,
            "error": None,
            "error_code": None,
        },
    )
    for action in ({"kind": "chip", "chip_id": "rain"}, {"kind": "set_condition", "key": "effort", "value": "easy"}):
        snap = await repos.add_snapshot(conv.id, p3, state, action, "plan", None)
        await repos.add_event(
            a.id,
            conv.id,
            action["kind"],
            {"snapshot_id": snap.id, "trigger": "plan", "action_kind": action["kind"], "undo_of": None},
        )
    await repos.add_message(conv.id, "user", "もう一つ", {})
    await repos.set_preferences(
        a.id,
        {
            "interests": {
                "waterfalls": {"mean": 1.5, "n": 2.0, "status": "confirmed"},
                "onsen": {"mean": 0.5, "n": 1.0, "status": "inferred"},
            }
        },
    )
    b = await repos.create_user("EXPB0002", "B", "en")
    bc = await repos.create_conversation(b.id, "Trip")
    await repos.add_message(bc.id, "user", "Tomorrow", {})
    bs = await repos.add_snapshot(
        bc.id, {"status": "ok", "slots": [{"slot": "morning", "activity_id": "ACT-1"}]}, {}, None, "chat", None
    )
    await repos.add_message(bc.id, "assistant", "Plan", {"plan": True, "snapshot_id": bs.id})
    await repos.add_event(
        b.id, bc.id, "plan", {"snapshot_id": bs.id, "trigger": "chat", "action_kind": None, "undo_of": None}
    )
    saved = await repos.save_plan(b.id, bc.id, bs.id, "Trip", "b")
    await repos.add_event(b.id, bc.id, "save", {"saved_id": saved.id, "snapshot_id": bs.id})
    from app.crud import repos_memory

    await repos.delete_saved(saved.id, repos_memory._now())
    await repos.add_event(b.id, bc.id, "unsave", {"saved_id": saved.id, "snapshot_id": bs.id})
    c = await repos.create_user("EXPC0003", "C", "ja")
    return dict(a=a, b=b, c=c, conv=conv, snaps=[s1, s2, s3])


@pytest_asyncio.fixture
async def seeded(repos, monkeypatch):
    now = datetime(2026, 11, 3, 1, tzinfo=UTC)

    def clock():
        nonlocal now
        result = now
        now += timedelta(minutes=1)
        return result

    monkeypatch.setattr("app.crud.repos_memory._now", clock)
    return await seed(repos)
