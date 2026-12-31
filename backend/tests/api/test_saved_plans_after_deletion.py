"""会話を削除したあとのマイプランと、読めない snapshot を含むマイプラン。MemoryRepos だけ。"""

from datetime import UTC, date, datetime

import httpx
import pytest

from app.crud.repos_memory import MemoryRepos
from app.usecases.geo import route_legs
from app.usecases.records import conversations, saved_plans
from tests.support.routes_support import OK, _settings, _three_stops

NOW = datetime(2026, 11, 3, tzinfo=UTC)


def _dated():
    return _three_stops().model_copy(update={"date": date(2026, 11, 3)}).model_dump(mode="json")


async def _saved(repos, user, conv):
    payload = _dated()
    snap = await repos.add_snapshot(conv.id, payload, {}, None, "chat", None)
    result = await saved_plans.save(repos, user, conv.id, snap.id, NOW)
    return snap, result.row


@pytest.mark.asyncio
async def test_route_of_a_saved_plan_works_after_its_conversation_is_deleted(monkeypatch):
    repos = MemoryRepos()
    user = await repos.create_user("b1", "A", "ja")
    other = await repos.create_user("b1o", "B", "ja")
    conv = await repos.create_conversation(user.id, "t")
    snap, _ = await _saved(repos, user, conv)
    real = route_legs.build_route

    async def mocked(payload, origin, settings, **kwargs):
        return await real(
            payload, origin, settings, **kwargs, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=OK))
        )

    monkeypatch.setattr(route_legs, "build_route", mocked)
    await conversations.delete_conversation(repos, user, conv.id, NOW)
    out = await route_legs.route_for_snapshot(repos, user, conv.id, snap.id, None, _settings())
    assert out.legs and out.error is None
    # 他人は、削除済みの会話の snapshot を道順にできない
    with pytest.raises(conversations.ConversationNotFound):
        await route_legs.route_for_snapshot(repos, other, conv.id, snap.id, None, _settings())


@pytest.mark.asyncio
async def test_route_of_an_unsaved_snapshot_of_a_deleted_conversation_is_still_404():
    repos = MemoryRepos()
    user = await repos.create_user("b1b", "A", "ja")
    conv = await repos.create_conversation(user.id, "t")
    snap, row = await _saved(repos, user, conv)
    extra = await repos.add_snapshot(conv.id, _dated(), {}, None, "plan", None)
    await conversations.delete_conversation(repos, user, conv.id, NOW)
    with pytest.raises(conversations.ConversationNotFound):
        await route_legs.route_for_snapshot(repos, user, conv.id, extra.id, None, _settings())
    # 登録を消せば、道順も通らない
    await saved_plans.delete(repos, user, row.id, NOW)
    with pytest.raises(conversations.ConversationNotFound):
        await route_legs.route_for_snapshot(repos, user, conv.id, snap.id, None, _settings())


@pytest.mark.asyncio
async def test_one_unreadable_snapshot_does_not_break_the_saved_plans_list(caplog):
    repos = MemoryRepos()
    user = await repos.create_user("b2", "A", "ja")
    conv = await repos.create_conversation(user.id, "t")
    _, good = await _saved(repos, user, conv)
    bad_payload = _dated() | {"date": "2026-11-04"}
    bad_snap = await repos.add_snapshot(conv.id, bad_payload, {}, None, "plan", None)
    bad = (await saved_plans.save(repos, user, conv.id, bad_snap.id, NOW)).row
    repos._snapshots[bad_snap.id].payload.pop("plan_state")  # 今のスキーマで読めなくする
    caplog.set_level("WARNING")
    views = await saved_plans.list_saved(repos, user)
    assert [v.row.id for v in views] == [good.id]
    assert any(str(bad.id) in r.getMessage() for r in caplog.records)
    assert "秘密" not in caplog.text and "plan_state" not in caplog.text
    # 詳細は決まったエラー（snapshot_not_found）で返す。読める方は今までどおり
    assert (await saved_plans.get_saved(repos, user, good.id)) is not None
    with pytest.raises(conversations.SnapshotNotFound):
        await saved_plans.get_saved(repos, user, bad.id)
