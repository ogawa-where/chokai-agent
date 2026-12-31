"""PgRepos の往復テスト。

tests/db/repo_contract.py の同じ関数を PostgreSQL で流す。DATABASE_URL_TEST が無いか接続できなければ skip
（tests/conftest.py）。各テストは1トランザクションで巻き戻す。
"""

from __future__ import annotations

import asyncio

import pytest

from app.crud.repos_pg import PgRepos
from tests.db.repo_contract import CONTRACT

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.mark.parametrize("case", CONTRACT, ids=lambda f: f.__name__)
async def test_contract(pg_repos: PgRepos, case):
    await case(pg_repos)


async def test_add_snapshot_concurrent_seq_has_no_gaps_or_duplicates(pg_repos_committing: PgRepos):
    r = pg_repos_committing
    u = await r.create_user("c01", "C", "ja")
    c = await r.create_conversation(u.id, "t")
    rows = await asyncio.gather(*(r.add_snapshot(c.id, {"i": i}, {}, None, "chat", None) for i in range(10)))
    assert sorted(s.seq for s in rows) == list(range(1, 11))
    assert [s.seq for s in await r.list_snapshots(c.id)] == list(range(1, 11))


async def test_outer_repos_inside_transaction_is_outside_the_transaction(pg_repos_committing: PgRepos):
    """transaction のブロックの中で外側の repos に書くと、ブロックが失敗しても残る（MemoryRepos は検出して失敗させる）。"""
    r = pg_repos_committing
    u = await r.create_user("o01", "O", "ja")
    with pytest.raises(RuntimeError):
        async with r.transaction() as tx:
            await tx.set_preferences(u.id, {"x": 1})
            await r.set_user_lang(u.id, "en")  # 誤用: 外側
            raise RuntimeError("失敗")
    assert await r.get_preferences(u.id) is None
    assert (await r.get_user(u.id)).lang == "en"


async def test_prepare_turn_concurrent_same_client_turn_id_keeps_one_turn(pg_repos_committing: PgRepos):
    """同じ client_turn_id の prepare_turn を同時に 2 本（新しい会話）：1 本だけ通り、もう 1 本は TurnAlreadySent で何も残さない。"""
    from datetime import UTC, datetime

    from app.usecases.records import conversations, turn_prep

    r = pg_repos_committing
    u = await r.create_user("dup01", "D", "ja")
    turn_id = "12345678-1234-1234-1234-123456789abc"
    results = await asyncio.gather(
        *(turn_prep.prepare_turn(r, u, None, "hello", datetime.now(UTC), client_turn_id=turn_id) for _ in range(2)),
        return_exceptions=True,
    )
    assert sorted(type(x).__name__ for x in results) == ["TurnAlreadySent", "TurnPrep"], results
    assert isinstance(next(x for x in results if isinstance(x, Exception)), conversations.TurnAlreadySent)
    assert len(await r.list_conversations(u.id)) == 1


async def test_concurrent_saves_from_different_conversations_keep_every_preference(pg_repos_committing: PgRepos):
    """同じ利用者の別々の会話の保存を同時に流しても、各ターンが足した嗜好（learned の項目）が全部残る（読み直して当てる間、利用者の行で順番に通す）。"""
    from app.schemas.plan import PlanPayload
    from app.usecases.records.snapshot_store import save_snapshot
    from app.usecases.records.state_merge import split_state
    from tests.support.conversations_support import _payload

    r = pg_repos_committing
    u = await r.create_user("pref01", "P", "ja")
    convs = [await r.create_conversation(u.id, str(i)) for i in range(12)]
    base = split_state(_payload().plan_state)[0]

    async def one(i: int):
        payload: PlanPayload = _payload()
        payload.plan_state.learned[f"k{i}"] = True
        await save_snapshot(r, u.id, convs[i].id, payload, "chat", None, None, base_preferences=base)

    await asyncio.gather(*(one(i) for i in range(12)))
    assert set((await r.get_preferences(u.id))["learned"]) == {f"k{i}" for i in range(12)}


async def test_every_preference_writer_mixed_concurrently_loses_nothing(pg_repos_committing: PgRepos):
    """同じ利用者で、/chat の保存・/plan・登録・興味の設定を同時に流しても、各自が変えた嗜好が 1 つも消えない。"""
    from datetime import UTC, datetime

    from app.core.settings import Settings
    from app.schemas.plan import PlanAction
    from app.usecases.records import plan_action, saved_plans, user_preferences
    from app.usecases.records.snapshot_store import save_snapshot
    from app.usecases.records.state_merge import split_state
    from tests.support.conversations_support import _payload

    r = pg_repos_committing
    u = await r.create_user("mix01", "M", "ja")
    n = 10
    convs = [await r.create_conversation(u.id, str(i)) for i in range(n * 2)]
    ok = await save_snapshot(
        r, u.id, convs[0].id, _payload(), "chat", None, None
    )  # 登録する snapshot（登録は価値の嗜好を足す）
    base = split_state(_payload().plan_state)[0]
    tags = ["water", "food", "snow", "onsen"]

    async def chat(i: int):
        payload = _payload()
        payload.plan_state.learned[f"c{i}"] = True
        await save_snapshot(r, u.id, convs[i].id, payload, "chat", None, None, base_preferences=base)

    async def plan(i: int):
        action = PlanAction(kind="chip", chip_id=f"more:{tags[i % len(tags)]}")
        await plan_action.apply_plan_action(
            r, u, convs[n + i].id, action, datetime.now(UTC), settings=Settings(intake_questions=False)
        )

    jobs = [chat(i) for i in range(n)] + [plan(i) for i in range(n)]
    jobs += [
        saved_plans.save(r, u, convs[0].id, ok.id, datetime.now(UTC)),
        user_preferences.set_onboarding_interests(r, u.id, ["mountain", "faith_history"]),
    ]
    results = await asyncio.gather(*jobs, return_exceptions=True)
    assert not [x for x in results if isinstance(x, Exception)], results
    prefs = await r.get_preferences(u.id)
    assert {f"c{i}" for i in range(n)} <= set(prefs["learned"])
    assert set(tags) | {"mountain", "faith_history"} <= set(prefs["interests"])
    assert prefs["values"], "登録（保存プラン）が足した価値の嗜好が消えた"


async def test_concurrent_observations_of_the_same_interest_all_count(pg_repos_committing: PgRepos):
    """同じ嗜好（同じ土台）から別々の会話が同じ関心（水辺）を同時に観測して保存しても、観測が全部数えられる（n が回数になる）。"""
    from app.usecases.planning.apply.preferences import W_CHIP, observe
    from app.usecases.records.snapshot_store import save_snapshot
    from app.usecases.records.state_merge import split_state
    from tests.support.conversations_support import _payload

    r = pg_repos_committing
    u = await r.create_user("same01", "S", "ja")
    n = 8
    convs = [await r.create_conversation(u.id, str(i)) for i in range(n)]
    base = split_state(_payload().plan_state)[0]  # 全員が同じ土台を読んだ

    async def one(i: int):
        payload = _payload()
        observe(payload.plan_state, "water", 2.0, W_CHIP, status="confirmed")
        await save_snapshot(r, u.id, convs[i].id, payload, "chat", None, None, base_preferences=base)

    await asyncio.gather(*(one(i) for i in range(n)))
    water = (await r.get_preferences(u.id))["interests"]["water"]
    assert water["n"] == pytest.approx(n), water
    assert water["mean"] == pytest.approx(2.0)


async def test_plan_is_refused_while_chat_generates_in_the_same_conversation(pg_repos_committing: PgRepos):
    """同じ会話の /chat が生成中（読んだ前提のまま保存する）の間は、/plan は何も保存せず ChatBusy で断る。別の会話なら通る。"""
    from datetime import UTC, datetime

    from app.core.settings import Settings
    from app.schemas.plan import PlanAction
    from app.usecases.backends.chat_limit import ChatBusy, ChatLimiter, get_chat_limiter
    from app.usecases.records import plan_action

    r = pg_repos_committing
    u = await r.create_user("busy01", "B", "ja")
    conv, other = await r.create_conversation(u.id, "A"), await r.create_conversation(u.id, "B")
    settings = Settings(intake_questions=False)
    chip = PlanAction(kind="chip", chip_id="more:water")
    limiter: ChatLimiter = get_chat_limiter(0)
    limiter.capacity = 4
    lease = limiter.reserve(u.id)  # /chat の生成枠（この会話を生成中）
    try:
        lease.conversation_id = conv.id
        with pytest.raises(ChatBusy):
            await plan_action.apply_plan_action(r, u, conv.id, chip, datetime.now(UTC), settings=settings)
        assert await r.list_snapshots(conv.id) == []
        await plan_action.apply_plan_action(r, u, other.id, chip, datetime.now(UTC), settings=settings)
    finally:
        lease.release()


async def test_concurrent_plans_in_one_conversation_keep_both_changes(pg_repos_committing: PgRepos):
    """同じ会話へ /plan が同時に 2 つ入っても、あとの snapshot が先の変更を引き継ぐ（利用者ごとの順番待ちで通る）。"""
    from datetime import UTC, datetime

    from app.core.settings import Settings
    from app.schemas.plan import PlanAction
    from app.usecases.records import plan_action

    r = pg_repos_committing
    u = await r.create_user("seq01", "Q", "ja")
    conv = await r.create_conversation(u.id, "A")
    settings = Settings(intake_questions=False)
    await asyncio.gather(
        *(
            plan_action.apply_plan_action(
                r, u, conv.id, PlanAction(kind="chip", chip_id=f"more:{tag}"), datetime.now(UTC), settings=settings
            )
            for tag in ("water", "food", "snow")
        )
    )
    interests = (await r.latest_snapshot(conv.id)).payload["plan_state"]["interests"]
    assert {"water", "food", "snow"} <= set(interests)


async def test_chat_prepare_waits_for_a_plan_already_past_the_busy_check(pg_repos_committing: PgRepos, monkeypatch):
    """/plan が生成中の確認を通ったあと（保存の前）に /chat が始まっても、/chat は /plan の保存のあとの状態を前提に読む。"""
    from datetime import UTC, datetime

    from app.core.settings import Settings
    from app.routers import chat as chat_router
    from app.schemas.chat import ChatRequest
    from app.schemas.plan import PlanAction
    from app.usecases.backends.chat_limit import get_chat_limiter
    from app.usecases.records import plan_action, turn_prep

    r = pg_repos_committing
    u = await r.create_user("gap01", "G", "ja")
    conv = await r.create_conversation(u.id, "A")
    reached, go = asyncio.Event(), asyncio.Event()
    original = plan_action._build_new_plan

    async def slow_build(*args, **kwargs):
        reached.set()  # 生成中の確認は通過済み。保存はまだ
        await go.wait()
        return await original(*args, **kwargs)

    seen: list = []
    real_prepare = turn_prep.prepare_turn

    async def spy_prepare(*args, **kwargs):
        prep = await real_prepare(*args, **kwargs)
        seen.append(prep)
        return prep

    monkeypatch.setattr(plan_action, "_build_new_plan", slow_build)
    monkeypatch.setattr(turn_prep, "prepare_turn", spy_prepare)
    monkeypatch.setattr(chat_router, "get_repos", lambda: r)
    limiter = get_chat_limiter(0)
    limiter.capacity = 4
    plan = asyncio.create_task(
        plan_action.apply_plan_action(
            r,
            u,
            conv.id,
            PlanAction(kind="chip", chip_id="more:water"),
            datetime.now(UTC),
            settings=Settings(intake_questions=False),
        )
    )
    await asyncio.wait_for(reached.wait(), 5)
    chat = asyncio.create_task(chat_router.chat(ChatRequest(conversation_id=conv.id, message="こんにちは"), u))
    await asyncio.sleep(0.3)  # 直す前は、この間に /chat が古い状態を読み終える
    go.set()
    await asyncio.wait_for(plan, 10)
    response = await asyncio.wait_for(chat, 10)
    response.lease.release()
    assert "water" in seen[0].plan_state.interests
