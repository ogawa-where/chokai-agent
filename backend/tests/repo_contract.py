"""Repos の契約テスト（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.2）。

MemoryRepos（tests/test_repos_memory.py）と PgRepos（tests/test_repos_pg.py）の両方から同じ関数を呼び、
2つの実装が同じ振る舞いをすることを確かめる。各関数は空の Repos を受け取る。
連番の id は実装ごとに違う（PostgreSQL の連番は巻き戻しても戻らない）ので、無い id には十分大きな値を使う。
"""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError

from app.crud.repos import DuplicateTurn, Repos
from app.usecases.event_log import add_event_quietly

T0 = dt.datetime(2026, 10, 17, 9, 0, tzinfo=dt.UTC)
MISSING = 10**9  # どの実装でも使われない id


async def users_and_sessions_roundtrip(r: Repos) -> None:
    u = await r.create_user("a01", "Aさん", "ja")
    assert (await r.get_user(u.id)) == u
    assert (await r.get_user_by_login("a01")) == u
    assert await r.get_user_by_login("zzz") is None
    assert await r.get_user(MISSING) is None
    await r.set_user_lang(u.id, "en")
    assert (await r.get_user(u.id)).lang == "en"
    with pytest.raises(KeyError):
        await r.set_user_lang(MISSING, "en")
    assert await r.get_session("nope") is None
    s = await r.create_session("tok", u.id, T0)
    assert (await r.get_session("tok")) == s and s.revoked_at is None
    assert s.user_id == u.id and s.expires_at == T0
    await r.revoke_session("tok", T0)
    assert (await r.get_session("tok")).revoked_at == T0
    await r.revoke_session("nope", T0)  # 無い token は何もしない
    assert await r.get_session("nope") is None


async def duplicate_login_is_rejected(r: Repos) -> None:
    await r.create_user("a01", "A", "ja")
    with pytest.raises(ValueError):
        await r.create_user("a01", "別人", "en")
    b = await r.create_user("b01", "B", "ja")  # 失敗のあとも続けて使える
    assert (await r.get_user_by_login("b01")) == b


async def preferences_roundtrip(r: Repos) -> None:
    u = await r.create_user("a01", "A", "ja")
    assert await r.get_preferences(u.id) is None
    await r.set_preferences(u.id, {"x": 1})
    await r.set_preferences(u.id, {"x": 2, "l": [1, 2]})
    got = await r.get_preferences(u.id)
    assert got == {"x": 2, "l": [1, 2]}
    got["l"].append(3)  # 返した dict を書き換えても保存側は変わらない
    assert await r.get_preferences(u.id) == {"x": 2, "l": [1, 2]}


async def conversations_and_messages(r: Repos) -> None:
    u = await r.create_user("a01", "A", "ja")
    assert await r.latest_conversation(u.id) is None
    c1 = await r.create_conversation(u.id, "一つ目")
    c2 = await r.create_conversation(u.id, "二つ目")
    assert c1.started_at == c1.last_at and c1.title == "一つ目"
    assert (await r.get_conversation(c1.id)) == c1
    assert await r.get_conversation(MISSING) is None
    later = dt.datetime.now(dt.UTC) + dt.timedelta(days=1)
    await r.touch_conversation(c1.id, later)
    assert (await r.get_conversation(c1.id)).last_at == later
    assert (await r.latest_conversation(u.id)).id == c1.id
    await r.touch_conversation(c2.id, later)  # 同じ last_at なら id の大きい方
    assert (await r.latest_conversation(u.id)).id == c2.id
    with pytest.raises(KeyError):
        await r.touch_conversation(MISSING, later)
    assert [c.id for c in await r.list_conversations(u.id)] == [c1.id, c2.id]
    other = await r.create_user("b01", "B", "ja")
    assert await r.list_conversations(other.id) == []
    assert await r.latest_conversation(other.id) is None
    m1 = await r.add_message(c1.id, "user", "こんにちは", {})
    m2 = await r.add_message(c1.id, "assistant", "どうも", {"k": 1})
    assert [m.id for m in await r.list_messages(c1.id)] == [m1.id, m2.id]
    assert m2.meta == {"k": 1} and m2.role == "assistant" and m2.content == "どうも"
    assert await r.list_messages(c2.id) == []
    # 返した meta を書き換えても保存側は変わらない
    m2.meta["k"] = 99
    (await r.list_messages(c1.id))[1].meta["k"] = 98
    assert (await r.list_messages(c1.id))[1].meta == {"k": 1}


async def update_conversation_title_keeps_times(r: Repos) -> None:
    user = await r.create_user("title", "A", "ja")
    conv = await r.create_conversation(user.id, "新しい相談")
    await r.update_conversation(conv.id, title="最初の発話")
    updated = await r.get_conversation(conv.id)
    assert updated.title == "最初の発話" and updated.title_source == conv.title_source
    assert updated.started_at == conv.started_at and updated.last_at == conv.last_at


async def list_conversation_items(r: Repos) -> None:
    user = await r.create_user("a", "A", "ja")
    other = await r.create_user("b", "B", "ja")
    assert await r.list_conversation_items(user.id) == []
    await r.create_conversation(user.id, "empty")
    foreign = await r.create_conversation(other.id, "foreign")
    await r.add_message(foreign.id, "user", "hi", {})
    rows = []
    at = T0
    for i in range(4):
        conv = await r.create_conversation(user.id, str(i))
        await r.add_message(conv.id, "user", "hi", {})
        await r.touch_conversation(conv.id, at)
        rows.append(conv)
    await r.add_snapshot(rows[-1].id, {"status": "ok"}, {}, None, "chat", None)
    # 同じ会話で ok の後に need_date が保存されても、過去のプランありを保つ。
    for conv in rows[-2:]:
        await r.add_snapshot(conv.id, {"status": "need_date"}, {}, None, "chat", None)
    items = await r.list_conversation_items(user.id, limit=3)
    assert [r.id for r in items] == [r.id for r in reversed(rows)][:3]
    assert items[0].has_plan is True
    assert all(not r.has_plan for r in items[1:])
    assert items[0].title == rows[-1].title
    assert items[0].started_at == rows[-1].started_at
    assert items[0].last_at == at
    assert await r.list_conversation_items(user.id, limit=1) == items[:1]
    assert await r.list_conversation_items(user.id, limit=0) == []
    # last_at takes precedence over id.
    await r.touch_conversation(rows[0].id, at + dt.timedelta(days=1))
    assert (await r.list_conversation_items(user.id, limit=1))[0].id == rows[0].id


async def snapshots_seq_and_latest(r: Repos) -> None:
    u = await r.create_user("a01", "A", "ja")
    c1 = await r.create_conversation(u.id, "t")
    c2 = await r.create_conversation(u.id, "t")
    s1 = await r.add_snapshot(c1.id, {"p": 1}, {"s": 1}, None, "chat", None)
    s2 = await r.add_snapshot(c1.id, {"p": 2}, {"s": 2}, {"a": 1}, "chat", s1.id)
    o1 = await r.add_snapshot(c2.id, {}, {}, None, "chat", None)
    assert (s1.seq, s2.seq, o1.seq) == (1, 2, 1)
    assert s2.undo_of == s1.id and s2.action == {"a": 1} and s1.action is None
    assert (s2.payload, s2.state, s2.trigger) == ({"p": 2}, {"s": 2}, "chat")
    assert (await r.latest_snapshot(c1.id)) == s2
    assert [s.seq for s in await r.list_snapshots(c1.id)] == [1, 2]
    assert (await r.get_snapshot(s1.id)) == s1
    assert await r.get_snapshot(MISSING) is None
    c3 = await r.create_conversation(u.id, "t")
    assert await r.latest_snapshot(c3.id) is None
    assert await r.list_snapshots(c3.id) == []
    # 返した payload/state/action を書き換えても保存側は変わらない
    s2.payload["p"] = 99
    s2.state["s"] = 99
    s2.action["a"] = 99
    got = await r.get_snapshot(s2.id)
    got.payload["p"] = 98
    (await r.latest_snapshot(c1.id)).state["s"] = 98
    (await r.list_snapshots(c1.id))[1].action["a"] = 98
    again = await r.get_snapshot(s2.id)
    assert (again.payload, again.state, again.action) == ({"p": 2}, {"s": 2}, {"a": 1})


async def saved_plans_and_events(r: Repos) -> None:
    u = await r.create_user("a01", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    sn = await r.add_snapshot(c.id, {}, {}, None, "chat", None)
    p1 = await r.save_plan(u.id, c.id, sn.id, "案1", "h1")
    p2 = await r.save_plan(u.id, c.id, sn.id, "案2", "h2")
    assert p1.deleted_at is None and p1.content_hash == "h1" and p1.title == "案1"
    assert (p1.user_id, p1.conversation_id, p1.snapshot_id) == (u.id, c.id, sn.id)
    assert (await r.find_saved_by_hash(u.id, "h1")) == p1
    assert await r.find_saved_by_hash(u.id, "zz") is None
    assert [p.id for p in await r.list_saved(u.id)] == [p2.id, p1.id]
    assert (await r.get_saved(p1.id)) == p1
    await r.delete_saved(p1.id, T0)
    assert await r.find_saved_by_hash(u.id, "h1") is None
    assert [p.id for p in await r.list_saved(u.id)] == [p2.id]
    assert (await r.get_saved(p1.id)).deleted_at == T0
    assert await r.get_saved(MISSING) is None
    await r.delete_saved(MISSING, T0)  # 無い id は何もしない
    # 削除したものは同じ内容で再登録できる
    p3 = await r.save_plan(u.id, c.id, sn.id, "案1", "h1")
    assert (await r.find_saved_by_hash(u.id, "h1")) == p3
    await r.add_event(u.id, c.id, "k", {"a": 1})
    await r.add_event(u.id, None, "k2", {})


async def duplicate_saved_hash_is_rejected(r: Repos) -> None:
    u = await r.create_user("a01", "A", "ja")
    other = await r.create_user("b01", "B", "ja")
    c = await r.create_conversation(u.id, "t")
    sn = await r.add_snapshot(c.id, {}, {}, None, "chat", None)
    p1 = await r.save_plan(u.id, c.id, sn.id, "案1", "h1")
    with pytest.raises(ValueError):
        await r.save_plan(u.id, c.id, sn.id, "案1また", "h1")
    # 失敗のあとも続けて使える。別のハッシュ・別の利用者の同じハッシュは登録できる
    p2 = await r.save_plan(u.id, c.id, sn.id, "案2", "h2")
    oc = await r.create_conversation(other.id, "t")
    osn = await r.add_snapshot(oc.id, {}, {}, None, "chat", None)
    await r.save_plan(other.id, oc.id, osn.id, "他人の案", "h1")
    assert [p.id for p in await r.list_saved(u.id)] == [p2.id, p1.id]
    # 削除したら同じハッシュで再登録できる
    await r.delete_saved(p1.id, T0)
    p3 = await r.save_plan(u.id, c.id, sn.id, "案1", "h1")
    assert (await r.find_saved_by_hash(u.id, "h1")) == p3


async def export_listing(r: Repos) -> None:
    a = await r.create_user("EXPA0001", "A", "ja")
    b = await r.create_user("EXPB0002", "B", "en")
    conv = await r.create_conversation(a.id, "t")
    s1 = await r.add_snapshot(conv.id, {"status": "need_date"}, {}, None, "chat", None)
    s2 = await r.add_snapshot(conv.id, {"status": "ok"}, {}, {"kind": "remove", "reason": "too_hard"}, "plan", None)
    await r.add_event(a.id, conv.id, "plan", {"snapshot_id": s1.id})
    await r.add_event(a.id, conv.id, "remove", {"snapshot_id": s2.id})
    await r.add_event(b.id, None, "route", {})
    saved = await r.save_plan(a.id, conv.id, s2.id, "title", "h1")
    await r.delete_saved(saved.id, dt.datetime.now(dt.UTC))

    users = await r.list_users(None, None, None)
    assert [u.login_id for u in users][-2:] == ["EXPA0001", "EXPB0002"]
    assert [u.login_id for u in await r.list_users(None, None, ["EXPB0002"])] == ["EXPB0002"]
    assert await r.list_users(b.created_at + dt.timedelta(seconds=1), None, None) == []
    ev = await r.list_events(a.id)
    assert [e.kind for e in ev] == ["plan", "remove"] and ev[0].id < ev[1].id and ev[0].data == {"snapshot_id": s1.id}
    assert [s.id for s in await r.list_user_snapshots(a.id)] == [s1.id, s2.id]
    (sv,) = await r.list_user_saved(a.id)
    assert sv.id == saved.id and sv.deleted_at is not None
    assert await r.list_user_saved(b.id) == []
    # 日時境界は作成日時で判定し、空のID指定は全件指定と区別する。
    assert await r.list_users(None, None, []) == []
    assert await r.list_users(a.created_at, None, [a.login_id]) == [a]
    assert await r.list_users(None, a.created_at, [a.login_id]) == []
    assert await r.list_users(a.created_at, a.created_at, None) == []
    assert await r.list_users(
        a.created_at, b.created_at + dt.timedelta(seconds=1), [b.login_id]
    ) == [b]
    assert [u.created_at for u in users] == sorted(u.created_at for u in users)
    assert a.created_at.utcoffset() == dt.timedelta(0)

    assert (ev[0].user_id, ev[0].conversation_id) == (a.id, conv.id)
    assert ev[0].created_at.utcoffset() == dt.timedelta(0)
    (route,) = await r.list_events(b.id)
    assert route.kind == "route" and route.conversation_id is None
    assert await r.list_events(MISSING) == []
    ev[0].data["snapshot_id"] = MISSING
    assert (await r.list_events(a.id))[0].data == {"snapshot_id": s1.id}
    data = {"nested": {"value": 1}}
    assert await r.add_event(a.id, None, "route", data) is None
    data["nested"]["value"] = 99
    events = await r.list_events(a.id)
    assert events[-1].data == {"nested": {"value": 1}}
    events[-1].data["nested"]["value"] = 98
    assert (await r.list_events(a.id))[-1].data == {"nested": {"value": 1}}

    # 別会話・別利用者を交互に挿入し、会話内の seq ではなく id 順を検証する。
    conv2 = await r.create_conversation(a.id, "t2")
    other_conv = await r.create_conversation(b.id, "other")
    other_snap = await r.add_snapshot(other_conv.id, {}, {}, None, "chat", None)
    s3 = await r.add_snapshot(conv2.id, {"p": 1}, {"s": 1}, {"a": 1}, "plan", None)
    s4 = await r.add_snapshot(conv.id, {}, {}, None, "chat", None)
    snaps = await r.list_user_snapshots(a.id)
    assert [s.id for s in snaps] == [s1.id, s2.id, s3.id, s4.id]
    assert [s.id for s in await r.list_user_snapshots(b.id)] == [other_snap.id]
    assert await r.list_user_snapshots(MISSING) == []
    snaps[2].payload["p"] = 99
    snaps[2].state["s"] = 99
    snaps[2].action["a"] = 99
    again = (await r.list_user_snapshots(a.id))[2]
    assert (again.payload, again.state, again.action) == ({"p": 1}, {"s": 1}, {"a": 1})
    active = await r.save_plan(a.id, conv2.id, s3.id, "active", "h2")
    other_saved = await r.save_plan(b.id, other_conv.id, other_snap.id, "other", "h1")
    assert [p.id for p in await r.list_user_saved(a.id)] == [saved.id, active.id]
    assert [p.id for p in await r.list_user_saved(b.id)] == [other_saved.id]
    assert await r.list_user_saved(MISSING) == []



async def client_turn_lookup_is_owned_and_cross_conversation(r: Repos) -> None:
    user = await r.create_user("client01", "A", "ja")
    other = await r.create_user("client02", "B", "ja")
    conv = await r.create_conversation(user.id, "First")
    second = await r.create_conversation(user.id, "Second")
    foreign = await r.create_conversation(other.id, "Foreign")
    client_id = "12345678-1234-1234-1234-123456789abc"
    await r.add_message(foreign.id, "user", "foreign", {"client_turn_id": client_id})
    await r.add_message(conv.id, "user", "unrelated", {})
    target = await r.add_message(second.id, "user", "target", {"client_turn_id": client_id})
    assert await r.find_message_by_client_turn_id(user.id, client_id) == target
    assert await r.find_message_by_client_turn_id(user.id, "unknown") is None
    assert await r.find_message_by_client_turn_id(MISSING, client_id) is None
    found = await r.find_message_by_client_turn_id(user.id, client_id)
    found.meta["changed"] = True
    assert await r.find_message_by_client_turn_id(user.id, client_id) == target
    assert await r.delete_unanswered_user_message(second.id, target.id)
    assert await r.find_message_by_client_turn_id(user.id, client_id) is None


async def admin_roles_settings_and_activity(r: Repos) -> None:
    a = await r.create_user("admin-a", "A", "ja")
    b = await r.create_user("admin-b", "B", "en")
    assert a.role == "member" and await r.count_admins() == 0
    assert await r.get_setting("llm_profile") is None
    await r.set_roles_for_login_ids([a.login_id, "missing"], "admin")
    assert (await r.get_user(a.id)).role == "admin"
    assert await r.count_admins() == 1
    await r.set_user_role(b.id, "admin")
    assert await r.count_admins() == 2
    await r.set_user_role(a.id, "member")
    with pytest.raises(KeyError):
        await r.set_user_role(MISSING, "admin")
    normal = await r.create_session("normal", a.id, T0)
    privileged = await r.create_session("privileged", b.id, T0, is_admin=True)
    assert not normal.is_admin and (await r.get_session(privileged.token)).is_admin
    conv = await r.create_conversation(a.id, "発話あり")
    await r.create_conversation(a.id, "空の会話")
    await r.add_message(conv.id, "user", "こんにちは", {})
    later = dt.datetime.now(dt.UTC) + dt.timedelta(days=1)
    await r.touch_conversation(conv.id, later)
    rows = await r.list_admin_users()
    assert [row.id for row in rows] == [b.id, a.id]
    assert rows[0].last_active_at == privileged.created_at and rows[0].conversation_count == 0
    assert rows[1].last_active_at == later and rows[1].conversation_count == 1
    unused = await r.create_user("unused", "未使用", "ja")
    row = next(row for row in await r.list_admin_users() if row.id == unused.id)
    assert row.last_active_at is None and row.conversation_count == 0
    await r.set_setting("llm_profile", {"active": "fast", "nested": {"a": 1}})
    got = await r.get_setting("llm_profile")
    got["nested"]["a"] = 2
    assert (await r.get_setting("llm_profile"))["nested"]["a"] == 1
    await r.set_setting("llm_profile", {"active": "detailed"})
    assert await r.get_setting("llm_profile") == {"active": "detailed"}


async def conversation_titles_and_deletion(r: Repos) -> None:
    user = await r.create_user('titles-contract', 'A', 'ja')
    first = await r.create_conversation(user.id, 'first')
    second = await r.create_conversation(user.id, 'second')
    for conv in (first, second):
        await r.add_message(conv.id, 'user', 'hello', {})
    await r.touch_conversation(second.id, T0)
    await r.update_conversation(second.id, pinned=True, title='manual', title_source='manual')
    await r.update_conversation(second.id, title='auto', title_source='answer', expected_source=('temporary',))
    assert (await r.get_conversation(second.id)).title == 'manual'
    assert [c.id for c in await r.list_conversation_items(user.id)] == [second.id, first.id]
    snap = await r.add_snapshot(second.id, {}, {}, None, 'chat', None)
    saved = await r.save_plan(user.id, second.id, snap.id, 'saved', 'title-hash')
    await r.rename_saved(saved.id, 'renamed')
    assert (await r.get_saved(saved.id)).title == 'renamed'
    deleted_snap = await r.add_snapshot(first.id, {}, {}, None, 'chat', None)
    await r.update_conversation(first.id, deleted_at=T0)
    assert [c.id for c in await r.list_conversation_items(user.id)] == [second.id]
    assert (await r.latest_conversation(user.id)).id == second.id
    assert len(await r.list_conversations(user.id)) == 2
    assert len(await r.list_messages(first.id)) == 1
    assert {s.id for s in await r.list_user_snapshots(user.id)} == {snap.id, deleted_snap.id}


async def duplicate_turn_is_rejected(r: Repos) -> None:
    u = await r.create_user("turn-contract", "A", "ja")
    c = await r.create_conversation(u.id, "turn")
    meta = {"client_turn_id": "same", "turn_scope": f"{u.id}:new"}
    await r.add_message(c.id, "user", "hello", meta)
    with pytest.raises(DuplicateTurn):
        await r.add_message(c.id, "user", "hello", meta)
    assert len(await r.list_messages(c.id)) == 1
    # 失敗のあとも続けて使える。turn_scope の無い発話、assistant の発話、別の client_turn_id は対象外
    await r.add_message(c.id, "user", "legacy", {"client_turn_id": "same"})
    await r.add_message(c.id, "user", "legacy", {"client_turn_id": "same"})
    await r.add_message(c.id, "assistant", "answer", meta)
    await r.add_message(c.id, "user", "other", {**meta, "client_turn_id": "other"})
    assert len(await r.list_messages(c.id)) == 5


async def sent_turn_lookup_matches_the_unique_index(r: Repos) -> None:
    """find_sent_turn は索引と同じ条件：user の発話で turn_scope・client_turn_id が両方一致するものだけ（旧い行は対象外）。"""
    u = await r.create_user("sent01", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    await r.add_message(c.id, "user", "old", {"client_turn_id": "t1"})
    await r.add_message(c.id, "assistant", "a", {"client_turn_id": "t1", "turn_scope": "s"})
    assert await r.find_sent_turn("s", "t1") is None
    sent = await r.add_message(c.id, "user", "new", {"client_turn_id": "t1", "turn_scope": "s"})
    assert await r.find_sent_turn("s", "t1") == sent
    assert await r.find_sent_turn("other", "t1") is None
    assert await r.find_sent_turn("s", "t2") is None
    assert (await r.find_message_by_client_turn_id(u.id, "t1")).content == "old"  # 取消の検索は旧い行も引く


async def missing_references_are_rejected(r: Repos) -> None:
    """参照先（利用者・会話・スナップショット）の無い id は、どの実装でも IntegrityError で失敗する。"""
    u = await r.create_user("fk01", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    snap = await r.add_snapshot(c.id, {}, {}, None, "chat", None)
    with pytest.raises(IntegrityError):
        await r.create_conversation(MISSING, "t")
    with pytest.raises(IntegrityError):
        await r.create_session("fk-tok", MISSING, T0)
    with pytest.raises(IntegrityError):
        await r.set_preferences(MISSING, {"x": 1})
    with pytest.raises(IntegrityError):
        await r.add_message(MISSING, "user", "x", {})
    with pytest.raises(IntegrityError):
        await r.add_snapshot(MISSING, {}, {}, None, "chat", None)
    with pytest.raises(IntegrityError):
        await r.add_snapshot(c.id, {}, {}, None, "undo", MISSING)
    with pytest.raises(IntegrityError):
        await r.save_plan(MISSING, c.id, snap.id, "t", "h")
    with pytest.raises(IntegrityError):
        await r.save_plan(u.id, MISSING, snap.id, "t", "h")
    with pytest.raises(IntegrityError):
        await r.save_plan(u.id, c.id, MISSING, "t", "h")
    with pytest.raises(IntegrityError):
        await r.add_event(MISSING, None, "x", {})
    with pytest.raises(IntegrityError):
        await r.add_event(u.id, MISSING, "x", {})
    await r.add_event(u.id, None, "x", {})  # 会話の無いイベントは許す
    # 失敗した書き込みは何も残さず、続けて使える
    assert await r.get_preferences(MISSING) is None
    assert await r.list_messages(c.id) == []
    assert [s.seq for s in await r.list_snapshots(c.id)] == [1]
    assert await r.list_user_saved(u.id) == []
    assert [e.kind for e in await r.list_events(u.id)] == ["x"]


async def duplicate_session_token_is_rejected(r: Repos) -> None:
    u = await r.create_user("tok01", "A", "ja")
    first = await r.create_session("same-token", u.id, T0)
    with pytest.raises(IntegrityError):
        await r.create_session("same-token", u.id, T0 + dt.timedelta(days=1), True)
    assert await r.get_session("same-token") == first  # 先の行は変わらない


async def update_conversation_of_missing_id_does_nothing(r: Repos) -> None:
    """無い会話・削除済みの会話・expected_source に合わない会話への update_conversation は、黙って何もしない。"""
    await r.update_conversation(MISSING, title="x")
    u = await r.create_user("upd01", "A", "ja")
    c = await r.create_conversation(u.id, "元の題")
    await r.update_conversation(c.id, title="新しい題", expected_source=("manual",))
    assert (await r.get_conversation(c.id)).title == "元の題"
    await r.update_conversation(c.id, title="新しい題", expected_source=("temporary",))
    assert (await r.get_conversation(c.id)).title == "新しい題"
    await r.update_conversation(c.id, deleted_at=T0)
    await r.update_conversation(c.id, title="削除後")
    assert (await r.get_conversation(c.id)).title == "新しい題"


async def client_turn_id_is_compared_as_text(r: Repos) -> None:
    """meta の client_turn_id は PostgreSQL の meta->>'client_turn_id' と同じく文字列で比べる（数値の 5 は "5"）。"""
    u = await r.create_user("txt01", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    m = await r.add_message(c.id, "user", "x", {"client_turn_id": 5})
    assert (await r.find_message_by_client_turn_id(u.id, "5")) == m
    assert await r.find_message_by_client_turn_id(u.id, "6") is None
    await r.add_message(c.id, "user", "y", {"client_turn_id": None})
    assert await r.find_message_by_client_turn_id(u.id, "None") is None
    assert await r.find_message_by_client_turn_id(u.id, "null") is None


async def transaction_commits_all_writes(r: Repos) -> None:
    u = await r.create_user("tx01", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    async with r.transaction() as tx:
        snap = await tx.add_snapshot(c.id, {"status": "ok"}, {}, None, "chat", None)
        await tx.set_preferences(u.id, {"x": 1})
        await tx.add_event(u.id, c.id, "plan", {"snapshot_id": snap.id})
        # ブロックの中では、自分の書き込みが tx から読める
        assert (await tx.latest_snapshot(c.id)) == snap
    assert [s.id for s in await r.list_snapshots(c.id)] == [snap.id]
    assert await r.get_preferences(u.id) == {"x": 1}
    assert [e.kind for e in await r.list_events(u.id)] == ["plan"]


async def transaction_rolls_back_all_writes_on_error(r: Repos) -> None:
    u = await r.create_user("tx02", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    await r.set_preferences(u.id, {"x": 0})
    with pytest.raises(RuntimeError, match="途中で失敗"):
        async with r.transaction() as tx:
            await tx.add_snapshot(c.id, {"status": "ok"}, {}, None, "chat", None)
            await tx.set_preferences(u.id, {"x": 1})
            await tx.add_message(c.id, "user", "x", {})
            await tx.add_event(u.id, c.id, "plan", {})
            raise RuntimeError("途中で失敗")
    # 中の書き込みは 1 つも残らない（履歴だけ入って嗜好が古い、という状態にならない）
    assert await r.list_snapshots(c.id) == []
    assert await r.get_preferences(u.id) == {"x": 0}
    assert await r.list_messages(c.id) == []
    assert await r.list_events(u.id) == []
    # 失敗のあとも続けて使える（seq は 1 から）
    assert (await r.add_snapshot(c.id, {}, {}, None, "chat", None)).seq == 1


async def transaction_joins_message_delete_and_event(r: Repos) -> None:
    """取り消し（発話の削除と turn_cancelled の記録）は 1 つのトランザクション：失敗すれば発話も戻る。"""
    u = await r.create_user("tx05", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    m = await r.add_message(c.id, "user", "x", {})
    with pytest.raises(RuntimeError, match="途中で失敗"):
        async with r.transaction() as tx:
            assert await tx.delete_unanswered_user_message(c.id, m.id)
            await tx.add_event(u.id, c.id, "turn_cancelled", {"deleted": True})
            raise RuntimeError("途中で失敗")
    assert [x.id for x in await r.list_messages(c.id)] == [m.id]
    assert await r.list_events(u.id) == []
    async with r.transaction() as tx:
        assert await tx.delete_unanswered_user_message(c.id, m.id)
        await tx.add_event(u.id, c.id, "turn_cancelled", {"deleted": True})
    assert await r.list_messages(c.id) == []
    assert [e.kind for e in await r.list_events(u.id)] == ["turn_cancelled"]


async def lock_preferences_is_harmless_inside_and_outside_a_transaction(r: Repos) -> None:
    u = await r.create_user("lock02", "A", "ja")
    await r.lock_preferences(u.id)
    await r.lock_preferences(MISSING)
    async with r.transaction() as tx:
        await tx.lock_preferences(u.id)
        await tx.set_preferences(u.id, {"learned": {"a": True}})
    assert await r.get_preferences(u.id) == {"learned": {"a": True}}


async def lock_conversation_is_harmless_inside_and_outside_a_transaction(r: Repos) -> None:
    u = await r.create_user("lock01", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    await r.lock_conversation(c.id)
    await r.lock_conversation(MISSING)
    async with r.transaction() as tx:
        await tx.lock_conversation(c.id)
        await tx.add_snapshot(c.id, {"status": "ok"}, {}, None, "chat", None)
    assert len(await r.list_snapshots(c.id)) == 1


async def transaction_survives_a_failed_quiet_write(r: Repos) -> None:
    """add_event_quietly が握った失敗は、その 1 回の書き込みだけが取り消され、トランザクションは続く。"""
    import logging

    u = await r.create_user("tx03", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    async with r.transaction() as tx:
        await tx.add_snapshot(c.id, {"status": "ok"}, {}, None, "chat", None)
        await add_event_quietly(tx, logging.getLogger(__name__), "握った: %s", MISSING, c.id, "bad", {})  # 外部キー違反
        await tx.set_preferences(u.id, {"x": 1})
        await add_event_quietly(tx, logging.getLogger(__name__), "握った: %s", u.id, c.id, "good", {})
    assert len(await r.list_snapshots(c.id)) == 1
    assert await r.get_preferences(u.id) == {"x": 1}
    assert [e.kind for e in await r.list_events(u.id)] == ["good"]


async def transaction_can_be_nested(r: Repos) -> None:
    u = await r.create_user("tx04", "A", "ja")
    async with r.transaction() as outer:
        await outer.set_preferences(u.id, {"x": 1})
        with pytest.raises(RuntimeError):
            async with outer.transaction() as inner:
                await inner.set_preferences(u.id, {"x": 2})
                raise RuntimeError("内側だけ失敗")
        assert await outer.get_preferences(u.id) == {"x": 1}  # 内側の分だけ戻る
    assert await r.get_preferences(u.id) == {"x": 1}


async def check_constraints_are_enforced(r: Repos) -> None:
    """models.py の CHECK 制約（users.role・messages.role・conversations.title_source・plan_snapshots.trigger/proposal_no）。"""
    u = await r.create_user("chk01", "A", "ja")
    c = await r.create_conversation(u.id, "t")
    with pytest.raises(IntegrityError, match="ck_users_role_valid"):
        await r.set_user_role(u.id, "guest")  # type: ignore[arg-type]
    with pytest.raises(IntegrityError, match="ck_messages_role_valid"):
        await r.add_message(c.id, "system", "x", {})
    with pytest.raises(IntegrityError, match="ck_conversations_title_source_valid"):
        await r.update_conversation(c.id, title_source="bogus")
    with pytest.raises(IntegrityError, match="ck_plan_snapshots_trigger_valid"):
        await r.add_snapshot(c.id, {}, {}, None, "bogus", None)
    with pytest.raises(IntegrityError, match="ck_plan_snapshots_proposal_no_positive"):
        await r.add_snapshot(c.id, {"proposal_no": 0}, {}, None, "chat", None)
    # 失敗のあとも続けて使える。違反した書き込みは何も残さない。条件に合わず更新されない行は検査されない
    assert (await r.get_user(u.id)).role == "member"
    assert await r.list_messages(c.id) == [] and await r.list_snapshots(c.id) == []
    assert (await r.get_conversation(c.id)).title_source == "temporary"
    await r.update_conversation(c.id, title_source="bogus", expected_source=("manual",))  # 当たらない更新
    await r.update_conversation(MISSING, title_source="bogus")  # 無い会話
    await r.set_user_role(u.id, "admin")
    await r.add_message(c.id, "assistant", "x", {})
    await r.add_snapshot(c.id, {"proposal_no": 2}, {}, None, "undo", None)


CONTRACT = [
    sent_turn_lookup_matches_the_unique_index,
    check_constraints_are_enforced,
    transaction_commits_all_writes,
    transaction_rolls_back_all_writes_on_error,
    transaction_survives_a_failed_quiet_write,
    transaction_can_be_nested,
    lock_conversation_is_harmless_inside_and_outside_a_transaction,
    lock_preferences_is_harmless_inside_and_outside_a_transaction,
    transaction_joins_message_delete_and_event,
    missing_references_are_rejected,
    duplicate_session_token_is_rejected,
    update_conversation_of_missing_id_does_nothing,
    client_turn_id_is_compared_as_text,
    duplicate_turn_is_rejected,
    conversation_titles_and_deletion,
    admin_roles_settings_and_activity,
    client_turn_lookup_is_owned_and_cross_conversation,
    users_and_sessions_roundtrip,
    duplicate_login_is_rejected,
    preferences_roundtrip,
    conversations_and_messages,
    update_conversation_title_keeps_times,
    list_conversation_items,
    snapshots_seq_and_latest,
    saved_plans_and_events,
    duplicate_saved_hash_is_rejected,
    export_listing,
]
