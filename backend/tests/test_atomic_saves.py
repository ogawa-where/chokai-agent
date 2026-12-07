"""1 まとまりで成功か失敗かであるべき保存が、途中で失敗したら何も残さないことを確かめる（MemoryRepos。docs/25 D-1）。

Repos.transaction() を使う箇所：/plan の保存（snapshot・嗜好・会話の行・返信・touch）、登録（利用者・役割・セッション）、
登録プランの復元＋題、会話の復元＋題。Pg 側の契約は tests/repo_contract.py（transaction_*）。
"""
from __future__ import annotations

import pytest

from app.core.settings import Settings
from app.crud.repos_memory import MemoryRepos
from app.schemas.plan import PlanAction
from app.usecases import accounts, conversations, plan_action, saved_plans
from tests.test_conversations import T0, _payload, _user, fixed_build_plan, repos


async def _boom(self, *args, **kwargs):
    raise RuntimeError("途中で失敗")


@pytest.mark.asyncio
async def test_plan_action_leaves_nothing_when_the_last_write_fails(repos, monkeypatch):
    """/plan の最後の書き込み（touch）が失敗したら、snapshot・嗜好・会話の行・返信・events のどれも残さない。"""
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "条件のテスト")
    await plan_action.apply_plan_action(repos, user, conv.id, None, T0, settings=Settings(intake_questions=False))
    snapshots = await repos.list_snapshots(conv.id)
    messages = await repos.list_messages(conv.id)
    prefs = await repos.get_preferences(user.id)
    events = list(repos._events)
    monkeypatch.setattr(MemoryRepos, "touch_conversation", _boom)
    action = PlanAction(kind="set_conditions", items=[{"key": "party_size", "value": 4}])
    with pytest.raises(RuntimeError, match="途中で失敗"):
        await plan_action.apply_plan_action(repos, user, conv.id, action, T0, settings=Settings(intake_questions=False))
    assert await repos.list_snapshots(conv.id) == snapshots
    assert await repos.list_messages(conv.id) == messages
    assert await repos.get_preferences(user.id) == prefs
    assert repos._events == events


@pytest.mark.asyncio
async def test_plan_action_leaves_nothing_when_a_reply_write_fails(repos, monkeypatch):
    """snapshot を書いた後の会話の行（add_message）が失敗しても、snapshot と嗜好は残らない。"""
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "条件のテスト")
    await plan_action.apply_plan_action(repos, user, conv.id, None, T0, settings=Settings(intake_questions=False))
    snapshots = await repos.list_snapshots(conv.id)
    prefs = await repos.get_preferences(user.id)
    monkeypatch.setattr(MemoryRepos, "add_message", _boom)
    action = PlanAction(kind="set_conditions", items=[{"key": "party_size", "value": 4}])
    with pytest.raises(RuntimeError, match="途中で失敗"):
        await plan_action.apply_plan_action(repos, user, conv.id, action, T0, settings=Settings(intake_questions=False))
    assert await repos.list_snapshots(conv.id) == snapshots
    assert await repos.get_preferences(user.id) == prefs


@pytest.mark.asyncio
async def test_register_leaves_no_user_when_the_session_cannot_be_made(repos, monkeypatch):
    """セッションが作れなければ利用者も残らない（残ると、やり直しが「名前が使われています」になる）。"""
    monkeypatch.setattr(MemoryRepos, "create_session", _boom)
    with pytest.raises(RuntimeError, match="途中で失敗"):
        await accounts.register(repos, "はるか", "ja", T0)
    assert await repos.get_user_by_login(accounts.name_key("はるか")) is None
    monkeypatch.undo()
    user, token = await accounts.register(repos, "はるか", "ja", T0)  # やり直しが通る
    assert token and user.display_name == "はるか"


@pytest.mark.asyncio
async def test_register_still_reports_a_taken_name_as_value_error(repos):
    await accounts.register(repos, "はるか", "ja", T0)
    with pytest.raises(ValueError):
        await accounts.register(repos, "はるか", "ja", T0)


@pytest.mark.asyncio
async def test_saved_plan_restore_is_undone_when_the_rename_fails(repos, monkeypatch):
    """登録プランの復元と題の変更は 1 組：題が書けなければ復元も戻る。"""
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "旅")
    snap = await repos.add_snapshot(conv.id, _payload().model_dump(mode="json"), {}, None, "plan", None)
    saved = await repos.save_plan(user.id, conv.id, snap.id, "題", "hash-1")
    await repos.delete_saved(saved.id, T0)
    monkeypatch.setattr(MemoryRepos, "rename_saved", _boom)
    with pytest.raises(RuntimeError, match="途中で失敗"):
        await saved_plans.rename(repos, user, saved.id, title="新しい題", restore=True)
    row = await repos.get_saved(saved.id)
    assert row is not None and row.deleted_at is not None and row.title == "題"


@pytest.mark.asyncio
async def test_conversation_restore_is_undone_when_the_update_fails(repos, monkeypatch):
    """会話の復元と題の変更は 1 組：題が書けなければ復元も戻り、events も残らない。"""
    user = await _user(repos)
    conv = await repos.create_conversation(user.id, "旅")
    await repos.update_conversation(conv.id, deleted_at=T0)
    events = list(repos._events)
    monkeypatch.setattr(MemoryRepos, "update_conversation", _boom)
    with pytest.raises(RuntimeError, match="途中で失敗"):
        await conversations.update_conversation(repos, user, conv.id, title="新しい題", pinned=None, restore=True)
    row = await repos.get_conversation(conv.id)
    assert row is not None and row.deleted_at is not None
    assert repos._events == events
