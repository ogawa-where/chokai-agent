"""案の番号・履歴・任意の案の登録（ネットワーク・DB 不要）。"""

import asyncio
import json

from fastapi.testclient import TestClient

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.usecases.planning.write.plan_summary import summarize_payload
from app.usecases.records import conversations, snapshot_store, turn_prep
from tests.support.conversations_support import _payload, _user


def test_numbering_revisions_undo_and_branch():
    async def scenario():
        repos = MemoryRepos()
        user = await _user(repos)
        conv = await repos.create_conversation(user.id, "案")

        async def save(p, trigger="plan", undo_of=None):
            return await snapshot_store.save_snapshot(repos, user.id, conv.id, p, trigger, None, undo_of)

        first = _payload()
        a = await save(first)
        assert first.proposal_no == a.proposal_no == 1
        assert first.proposal_note == ""
        revised = first.model_copy(deep=True)
        revised.slots.reverse()  # 順序・時刻は集合を変えない
        revised.change_note = "出発を午後にしました"
        b = await save(revised)
        assert b.proposal_no == 1
        other = first.model_copy(deep=True)
        next(s for s in other.slots if s.activity_id).activity_id = "another"
        other.change_note = "車なし。別の体験にしました"
        c = await save(other)
        assert c.proposal_no == 2
        assert other.proposal_note == "車なし"
        restored = revised.model_copy(deep=True)
        d = await save(restored, "undo", c.id)
        assert d.proposal_no == 1
        assert restored.undo_proposal_no == 1  # 同じ案の改訂にも戻せる
        branch = other.model_copy(deep=True)
        e = await save(branch)
        assert e.proposal_no == 3  # undo 後も番号を再利用しない
        rows = await conversations.list_proposals(repos, user, conv.id)
        assert [(r["proposal_no"], r["snapshot_id"]) for r in rows] == [(1, d.id), (2, c.id), (3, e.id)]
        prep = await turn_prep.prepare_turn(repos, user, conv.id, "案1と2の違いは？", a.created_at)
        context = json.loads(summarize_payload(prep.plan_payload, limit=10000))
        assert context["proposal_no"] == 3
        assert [p["proposal_no"] for p in context["other_proposals"]] == [1, 2]
        assert all(p["activities"] for p in context["other_proposals"])
        upcoming = first.model_copy(deep=True)
        next(s for s in upcoming.slots if s.activity_id).activity_id = "new-choice"
        preview = json.loads(summarize_payload(upcoming, limit=10000, previous=prep.plan_payload))
        assert preview["proposal_no"] == 4
        assert [p["proposal_no"] for p in preview["other_proposals"]] == [1, 2, 3]
        assert "other_proposals" not in upcoming.model_dump()

    asyncio.run(scenario())


def test_revision_of_same_proposal_updates_note_but_keeps_number():
    async def scenario():
        repos = MemoryRepos()
        user = await _user(repos)
        conv = await repos.create_conversation(user.id, "案")

        async def save(p):
            return await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "plan", None, None)

        first = _payload()
        await save(first)
        other = first.model_copy(deep=True)
        next(s for s in other.slots if s.activity_id).activity_id = "another"
        other.change_note = "午後に別の体験を入れました。ほかは同じです"
        c = await save(other)
        assert c.proposal_no == 2 and other.proposal_note == "午後に別の体験を入れました"
        lunch_change = other.model_copy(deep=True)
        lunch_change.change_note = "お昼を道の駅にしました。体験は同じです"
        next(
            s for s in lunch_change.slots if s.activity_id
        ).start = "10:05"  # 行程は変わった（体験は同じで時刻だけ動く）。同じ行程の一巡は変えていない返答になる
        d = await save(lunch_change)
        assert d.proposal_no == 2  # 体験が同じなら案番号は引き継ぐ
        assert lunch_change.proposal_note == "お昼を道の駅にしました"  # 見出しは今回の変更
        resave = lunch_change.model_copy(deep=True)
        resave.change_note = None
        e = await save(resave)
        assert e.proposal_no == 2 and resave.proposal_note == "お昼を道の駅にしました"  # 変更の文が無ければ前の note

    asyncio.run(scenario())


def test_a_reply_that_changed_nothing_does_not_become_the_heading():
    """確認の質問や「変更なし」の文は、同じ案の見出し（今回の変更の先頭の文）にしない。"""

    async def scenario():
        repos = MemoryRepos()
        user = await _user(repos)
        conv = await repos.create_conversation(user.id, "案")

        async def save(p):
            return await snapshot_store.save_snapshot(repos, user.id, conv.id, p, "plan", None, None)

        first = _payload()
        await save(first)
        changed = first.model_copy(deep=True)
        changed.change_note = "お昼を道の駅にしました。体験は同じです"
        changed.edit_result = {"status": "applied", "changed": True}
        await save(changed)
        asked = changed.model_copy(deep=True)
        asked.change_note = "あぽん西浜を外しますか？"
        asked.edit_result = {"status": "unchanged", "changed": False}
        await save(asked)
        assert asked.proposal_note == "お昼を道の駅にしました"

    asyncio.run(scenario())


def test_proposals_api_and_save_earlier_snapshot():
    repos = MemoryRepos()
    set_repos(repos)
    try:
        client = TestClient(create_app())
        user = client.post("/auth/register", json={"display_name": "案の利用者"}).json()
        conv = client.post("/conversations").json()["conversation"]["id"]

        async def seed():
            first = _payload()
            a = await snapshot_store.save_snapshot(
                repos, (await repos.get_conversation(conv)).user_id, conv, first, "plan", None, None
            )
            other = first.model_copy(deep=True)
            next(s for s in other.slots if s.activity_id).activity_id = "another"
            b = await snapshot_store.save_snapshot(
                repos, (await repos.get_conversation(conv)).user_id, conv, other, "plan", None, None
            )
            return a, b

        a, b = asyncio.run(seed())
        response = client.get(f"/conversations/{conv}/proposals")
        assert response.status_code == 200
        rows = response.json()
        assert [r["proposal_no"] for r in rows] == [1, 2]
        assert rows[0]["activities"] and rows[0]["payload"]["snapshot_id"] == a.id
        response = client.post("/plans/saved", json={"conversation_id": conv, "snapshot_id": a.id})
        assert response.status_code == 201, response.text
        rows = client.get(f"/conversations/{conv}/proposals").json()
        assert rows[0]["saved"] is True and rows[1]["saved"] is False
        stranger = TestClient(create_app())
        stranger.post("/auth/register", json={"display_name": "別の利用者"})
        assert stranger.get(f"/conversations/{conv}/proposals").status_code == 404
        assert stranger.post("/plans/saved", json={"conversation_id": conv, "snapshot_id": b.id}).status_code == 404
    finally:
        set_repos(None)
