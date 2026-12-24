"""「元に戻す」をサーバの記録（snapshot）で動かす（docs/superpowers/specs/2026-10-17-field-experiment-design.md §4.3）。

undo は PlanAction.kind="undo"。会話の snapshot 列の「1つ前」の state から組み直し、新しい snapshot
（trigger="undo", undo_of=戻す前の最新）を書く。trigger="undo" の行は「1つ前」の数え上げで飛ばす
（2回押すと2つ前）。DB は使わない（MemoryRepos）。build_plan は固定の現在時刻で、気象だけ差し替えられる
本物の plan() に置き換える（入力の state をそのまま反映する）。
"""
from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.catalog.activity_store import get_planning_data
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers import chat as chat_router
from app.schemas.plan import PlanAction, PlanPayload
from app.usecases import conversations, plan_action, saved_plans, snapshot_store
from app.usecases.planning.apply.preferences import ActionError, apply_action
from app.usecases.planning.apply.restore import attach_dismissed
from app.usecases.planning.run.engine import plan
from tests.planning_fakes import NOW, fair, rain, state

DAY = date(2026, 10, 18)
UNDO = {"kind": "undo"}
WATER = {"kind": "chip", "chip_id": "more:water"}
EASIER = {"kind": "chip", "chip_id": "easier"}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def repos():
    r = MemoryRepos()
    set_repos(r)
    yield r
    set_repos(None)


@pytest.fixture
def client(repos):
    return TestClient(create_app())


@pytest.fixture
def weather(monkeypatch):
    """build_plan を、固定の現在時刻・差し替えられる気象（既定は晴れ）で組む本物の plan() にする。"""
    data = get_planning_data()
    box = {"w": fair(DAY)}

    async def fake_build_plan(st, action=None, *, now=None, settings=None, lang="ja"):
        return attach_dismissed(plan(st, NOW, box["w"], action, data=data), data)

    monkeypatch.setattr(plan_action, "build_plan", fake_build_plan)
    return box


@pytest.fixture
def chat_plan(monkeypatch, client, weather):
    """ログインして、/chat のプランのターンを1回通した会話の id を返す（snapshot 1つ目、trigger="chat"）。"""
    data = get_planning_data()

    async def fake_stream(messages, **kwargs):
        payload = attach_dismissed(plan(state(DAY), NOW, weather["w"], data=data), data)
        yield {"event": "plan", "data": payload.model_dump(mode="json")}
        yield {"event": "token", "data": {"text": "はい"}}
        yield {"event": "done", "data": {"finish_reason": "stop", "citations": [], "tool_calls": 1,
                                         "context_chars_used": 0}}

    monkeypatch.setattr(chat_router, "stream_chat_turn", fake_stream)
    assert client.post("/auth/register", json={"display_name": "はるか"}).status_code == 201
    res = client.post("/chat", json={"message": "10月18日に"})
    assert res.status_code == 200
    return int(res.headers["x-conversation-id"])


def _post(client, conv_id, action):
    return client.post("/plan", json={"conversation_id": conv_id, "action": action})


def _ok(client, conv_id, action) -> dict:
    res = _post(client, conv_id, action)
    assert res.status_code == 200, res.text
    return res.json()


def _snaps(repos, conv_id):
    return run(repos.list_snapshots(conv_id))


# --- chip → undo ------------------------------------------------------------------


def test_undo_after_chip_restores_the_state_before_the_chip(client, repos, chat_plan):
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    chip = _ok(client, conv_id, WATER)
    assert chip["plan"]["plan_state"]["interests"] != first.payload["plan_state"]["interests"]

    body = _ok(client, conv_id, UNDO)
    s1, s2, s3 = _snaps(repos, conv_id)
    assert s3.id == body["snapshot_id"]
    assert s3.trigger == "undo"
    assert s3.undo_of == chip["snapshot_id"] == s2.id
    assert s3.action["kind"] == "undo"
    # 会話の state も嗜好（interests）も chip の前に戻る
    asked = list(dict.fromkeys([*s2.payload["plan_state"]["asked"], *s1.payload["plan_state"]["asked"]]))
    assert s3.state == {**s1.state, "asked": asked}
    assert body["plan"]["plan_state"] == {**s1.payload["plan_state"], "asked": asked}
    assert body["plan"]["question"] is None
    assert body["plan"]["slots"] == s1.payload["slots"]
    assert body["plan"]["change_note"] == "案1に戻しました"
    notes = [m.content for m in run(repos.list_messages(conv_id)) if m.meta.get("kind") == "plan_note"]
    assert notes[-1] == "（プランを更新しました：案1に戻しました）"
    undo = [e for e in repos._events if e.kind != "activity_count"][-1]  # 計画33: ok ごとに activity_count
    assert undo.kind == "undo"
    assert undo.data["undo_of"] == s2.id


def test_chip_after_undo_applies_to_the_undone_state(client, repos, chat_plan):
    """Review Focus 1：undo の後の chip は undo 後の状態に当たる（undo 前の state に戻らない）。"""
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0].payload["plan_state"]
    water = _ok(client, conv_id, WATER)["plan"]["plan_state"]
    _ok(client, conv_id, UNDO)
    after = _ok(client, conv_id, EASIER)["plan"]["plan_state"]
    # 水辺のチップは消えたまま、新しいチップだけが効く
    assert after["interests"] == first["interests"]
    assert after["interests"] != water["interests"]
    assert after["conditions"]["effort"] != first["conditions"]["effort"]
    # この chip の1つ前は undo 後（＝最初）の状態
    back = _ok(client, conv_id, UNDO)["plan"]["plan_state"]
    assert back["interests"] == first["interests"]
    assert back["conditions"] == first["conditions"]


def test_undo_twice_goes_two_steps_back(client, repos, chat_plan):
    conv_id = chat_plan
    _ok(client, conv_id, WATER)
    _ok(client, conv_id, EASIER)
    s1, s2, s3 = _snaps(repos, conv_id)
    u1 = _ok(client, conv_id, UNDO)
    assert u1["plan"]["plan_state"] == s2.payload["plan_state"]
    u2 = _ok(client, conv_id, UNDO)
    # §21.16: undo restores the plan but retains asked questions to never re-ask.
    expected = {**s1.payload["plan_state"], "asked": ["party", "has_car"]}
    assert u2["plan"]["plan_state"] == expected
    rows = _snaps(repos, conv_id)
    assert rows[-1].undo_of == u1["snapshot_id"]
    # 保存される状態も同じ：asked だけは和集合（§21.16）
    assert {**rows[-1].state, "asked": None} == {**s1.state, "asked": None}
    assert rows[-1].state["asked"] == ["party", "has_car"]
    # 最初より前には戻れない
    assert _post(client, conv_id, UNDO).status_code == 422
    assert len(_snaps(repos, conv_id)) == 5


# --- 戻せないとき（Review Focus 2） ----------------------------------------------------


def test_undo_on_the_first_snapshot_is_422_and_changes_nothing(client, repos, chat_plan):
    conv_id = chat_plan
    before = run(repos.latest_snapshot(conv_id))
    msgs = len(run(repos.list_messages(conv_id)))
    events = len(repos._events)
    res = _post(client, conv_id, UNDO)
    assert res.status_code == 422
    assert res.json()["detail"] == "戻せるプランがありません"
    assert run(repos.latest_snapshot(conv_id)) == before
    assert len(_snaps(repos, conv_id)) == 1
    assert len(run(repos.list_messages(conv_id))) == msgs
    assert len(repos._events) == events


def test_undo_without_any_snapshot_is_422(client, repos, weather):
    assert client.post("/auth/register", json={"display_name": "はるか"}).status_code == 201
    conv_id = client.post("/conversations").json()["conversation"]["id"]
    assert _post(client, conv_id, UNDO).status_code == 422
    assert _snaps(repos, conv_id) == []


def test_apply_action_rejects_undo():
    """undo は usecase（plan_action.apply_plan_action）で先に捌く。apply_action まで来たら不正。"""
    with pytest.raises(ActionError):
        apply_action(state(DAY), PlanAction(kind="undo"), today=DAY, data=get_planning_data(),
                     current_area=None, current_slots={})


# --- can_undo ----------------------------------------------------------------------


def test_can_undo_follows_the_history(client, repos, chat_plan):
    conv_id = chat_plan
    assert _snaps(repos, conv_id)[0].payload["can_undo"] is False
    chip = _ok(client, conv_id, WATER)
    assert chip["plan"]["can_undo"] is True
    assert _snaps(repos, conv_id)[-1].payload["can_undo"] is True
    back = _ok(client, conv_id, UNDO)
    assert back["plan"]["can_undo"] is False
    assert _snaps(repos, conv_id)[-1].payload["can_undo"] is False
    # 2つ積んで1つ戻すと、まだ戻せる
    _ok(client, conv_id, WATER)
    _ok(client, conv_id, EASIER)
    assert _ok(client, conv_id, UNDO)["plan"]["can_undo"] is True


def test_chat_plan_event_carries_can_undo(client, repos, chat_plan, monkeypatch, weather):
    """/chat のプランも can_undo を付けて流す（2つ目のプランなら戻せる）。"""
    conv_id = chat_plan
    data = get_planning_data()

    async def later_plan(messages, **kwargs):  # 2つ目は出発を10時にした別のプラン（同じプランの一巡は取り消しの1手にならない。fix11）
        payload = attach_dismissed(plan(state(DAY, start_time=600), NOW, weather["w"], data=data), data)
        yield {"event": "plan", "data": payload.model_dump(mode="json")}
        yield {"event": "token", "data": {"text": "はい"}}
        yield {"event": "done", "data": {"finish_reason": "stop", "citations": [], "tool_calls": 1, "context_chars_used": 0}}

    monkeypatch.setattr(chat_router, "stream_chat_turn", later_plan)
    res = client.post("/chat", json={"conversation_id": conv_id, "message": "もう一度"})
    assert res.status_code == 200
    block = next(b for b in res.text.split("\n\n") if b.startswith("event: plan"))
    assert '"can_undo": true' in block or '"can_undo":true' in block
    assert _snaps(repos, conv_id)[-1].payload["can_undo"] is True


# --- 天気 ---------------------------------------------------------------------------


def test_undo_notes_a_weather_update(client, repos, chat_plan, weather):
    conv_id = chat_plan
    _ok(client, conv_id, WATER)
    weather["w"] = rain(DAY)
    body = _ok(client, conv_id, UNDO)
    assert body["plan"]["change_note"] == "案1に戻しました。天気の情報が更新されました"


def test_previous_state_skips_undo_rows(repos):
    """previous_state は (state, snapshot_id)。undo の行は undo_of の1つ前と同じものとして数える。"""
    async def go():
        user = await repos.create_user("prev-state", "A", "ja")
        conv = await repos.create_conversation(user.id, "t")
        # 行ごとに違うプラン（日付が違う）。同じプランの行は「変えていない一巡」として数えない（fix11）
        da, db, dc = (PlanPayload(status="ok", plan_state=state(DAY + timedelta(days=n))).model_dump(mode="json") for n in range(3))
        a = await repos.add_snapshot(conv.id, da, {"tag": "a"}, None, "chat", None)
        assert await snapshot_store.previous_state(repos, conv.id) is None
        b = await repos.add_snapshot(conv.id, db, {"tag": "b"}, None, "plan", None)
        got = await snapshot_store.previous_state(repos, conv.id)
        assert got is not None and got[1] == a.id
        u = await repos.add_snapshot(conv.id, da, {"tag": "a"}, None, "undo", b.id)
        assert await snapshot_store.previous_state(repos, conv.id) is None
        c = await repos.add_snapshot(conv.id, dc, {"tag": "c"}, None, "plan", None)
        got = await snapshot_store.previous_state(repos, conv.id)
        assert got is not None and got[1] == a.id  # u は a と同じもの（b を戻した）
        assert c.seq == 4
    run(go())


# === 登録 API（§5.1 C、§4.3 二重登録） =================================================



def _save(client, conv_id, snapshot_id):
    return client.post("/plans/saved", json={"conversation_id": conv_id, "snapshot_id": snapshot_id})


def _first_payload(repos, conv_id) -> PlanPayload:
    return PlanPayload.model_validate(_snaps(repos, conv_id)[0].payload)


def _swapped(p: PlanPayload) -> PlanPayload:
    """午前の体験と午後の1件目を入れ替えた payload（同じ体験の集合・別の順）。"""
    q = p.model_copy(deep=True)
    m = next(s for s in q.slots if s.slot == "morning" and s.kind == "activity")
    a = next(s for s in q.slots if s.slot == "afternoon" and s.kind == "activity" and s.order_in_slot == 1)
    m.activity_id, a.activity_id = a.activity_id, m.activity_id
    m.title, a.title = a.title, m.title
    return q


def test_content_hash_is_stable_through_a_json_round_trip(repos, chat_plan):
    p = _first_payload(repos, chat_plan)
    again = PlanPayload.model_validate(p.model_dump(mode="json"))
    assert saved_plans.content_hash(p) == saved_plans.content_hash(again)
    # 表示だけの項目（change_note・can_undo）は内容に入らない
    again.change_note = "別の文"
    again.can_undo = not again.can_undo
    assert saved_plans.content_hash(p) == saved_plans.content_hash(again)


def test_content_hash_depends_on_the_slot_order(repos, chat_plan):
    p = _first_payload(repos, chat_plan)
    assert saved_plans.content_hash(p) != saved_plans.content_hash(_swapped(p))
    # 行の並びが入れ替わっても、slot・order_in_slot の順で数える
    shuffled = p.model_copy(deep=True)
    shuffled.slots = list(reversed(shuffled.slots))
    assert saved_plans.content_hash(p) == saved_plans.content_hash(shuffled)


def _shifted(p: PlanPayload, minutes: int = 60) -> PlanPayload:
    """体験は同じで、どの枠の時刻も minutes 分だけ後ろにずらした payload（出発時刻を変えた想定）。"""
    def later(hhmm: str) -> str:
        h, m = map(int, hhmm.split(":"))
        t = h * 60 + m + minutes
        return f"{t // 60:02d}:{t % 60:02d}"

    q = p.model_copy(deep=True)
    for s in q.slots:
        s.start, s.end = later(s.start), later(s.end)
    return q


def test_content_hash_depends_on_the_activity_times(repos, chat_plan):
    """計画3 I2（計画4 のリベースで対応）：同じ体験・同じ順でも、枠の時刻が違えば別の内容。"""
    p = _first_payload(repos, chat_plan)
    assert saved_plans.content_hash(p) != saved_plans.content_hash(_shifted(p))
    # 終了だけが違っても別の内容
    q = p.model_copy(deep=True)
    act = next(s for s in q.slots if s.kind == "activity")
    act.end = _shifted(p).slots[q.slots.index(act)].end
    assert saved_plans.content_hash(p) != saved_plans.content_hash(q)


def test_save_then_same_snapshot_again_is_duplicate(client, repos, chat_plan):
    conv_id = chat_plan
    snap = _snaps(repos, conv_id)[0]
    res = _save(client, conv_id, snap.id)
    assert res.status_code == 201, res.text
    saved_id = res.json()["id"]
    assert res.json() == {"id": saved_id}
    again = _save(client, conv_id, snap.id)
    assert again.status_code == 200
    assert again.json() == {"id": saved_id, "duplicate": True}
    assert len(run(repos.list_saved(run(repos.get_conversation(conv_id)).user_id))) == 1


def test_undo_back_to_same_content_is_duplicate(client, repos, chat_plan):
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    saved_id = _save(client, conv_id, first.id).json()["id"]
    _ok(client, conv_id, WATER)
    back = _ok(client, conv_id, UNDO)
    assert back["snapshot_id"] != first.id
    res = _save(client, conv_id, back["snapshot_id"])
    assert res.status_code == 200
    assert res.json() == {"id": saved_id, "duplicate": True}


def test_same_activities_in_another_order_is_a_different_plan(client, repos, chat_plan):
    """Review Focus 5：同じ体験を別の順で並べたプランは別の内容（201）。"""
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    assert _save(client, conv_id, first.id).status_code == 201
    swapped = _swapped(PlanPayload.model_validate(first.payload))
    other = run(repos.add_snapshot(conv_id, swapped.model_dump(mode="json"), first.state, None, "plan", None))
    res = _save(client, conv_id, other.id)
    assert res.status_code == 201, res.text


def test_same_activities_at_other_times_is_a_different_plan(client, repos, chat_plan):
    """出発時刻を変えて枠の時刻だけが動いたプランは「登録済み」にならない（201）。"""
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    assert _save(client, conv_id, first.id).status_code == 201
    shifted = _shifted(PlanPayload.model_validate(first.payload))
    other = run(repos.add_snapshot(conv_id, shifted.model_dump(mode="json"), first.state, None, "plan", None))
    res = _save(client, conv_id, other.id)
    assert res.status_code == 201, res.text


def test_saved_payload_does_not_change_after_editing_the_plan(client, repos, chat_plan):
    """Review Focus 3：登録後に chip で直しても、登録済みの内容は登録時のまま。"""
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    saved_id = _save(client, conv_id, first.id).json()["id"]
    edited = _ok(client, conv_id, EASIER)
    assert edited["plan"]["slots"] != first.payload["slots"] or \
        edited["plan"]["plan_state"] != first.payload["plan_state"]
    res = client.get(f"/plans/saved/{saved_id}")
    assert res.status_code == 200
    body = res.json()
    assert body["id"] == saved_id
    assert body["title"].startswith("10/18（日） ")
    assert body["title"] == saved_plans.title_of(PlanPayload.model_validate(first.payload))
    # 計画5 Task 4：マイプランから POST /route を呼ぶための2つ（§6.3 読み取り専用でも使える）
    assert body["conversation_id"] == conv_id
    assert body["snapshot_id"] == first.id
    assert body["payload"]["slots"] == first.payload["slots"]
    assert body["payload"]["plan_state"] == first.payload["plan_state"]
    assert body["saved_at"]


def test_list_shows_title_date_area_and_slots_summary(client, repos, chat_plan):
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    saved_id = _save(client, conv_id, first.id).json()["id"]
    res = client.get("/plans/saved")
    assert res.status_code == 200
    [item] = res.json()
    assert item["id"] == saved_id
    assert item["title"].startswith("10/18（日） ")
    assert item["date"] == "2026-10-18"
    assert item["area"] == {"id": "yuza", "name": "遊佐（吹浦・丸池様）"}
    titles = {s["slot"]: [] for s in first.payload["slots"]}
    for s in first.payload["slots"]:
        if s["kind"] == "activity":
            titles[s["slot"]].append(s["title"])
    expected = [f"{label} {'、'.join(titles[k])}" for k, label in
                (("morning", "午前"), ("lunch", "昼"), ("afternoon", "午後")) if titles.get(k)]
    assert item["slots_summary"] == expected
    assert 1 <= len(item["slots_summary"]) <= 3
    assert item["slots_summary"][0].startswith("午前 ")


def test_delete_hides_from_list_and_allows_saving_again(client, repos, chat_plan):
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    saved_id = _save(client, conv_id, first.id).json()["id"]
    assert client.delete(f"/plans/saved/{saved_id}").status_code == 204
    assert client.get("/plans/saved").json() == []
    assert client.get(f"/plans/saved/{saved_id}").status_code == 404
    assert client.delete(f"/plans/saved/{saved_id}").status_code == 204  # 2回目も同じ（冪等）
    res = _save(client, conv_id, first.id)
    assert res.status_code == 201
    assert res.json()["id"] != saved_id


def test_save_and_delete_write_one_event_each(client, repos, chat_plan):
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    n = len(repos._events)
    saved_id = _save(client, conv_id, first.id).json()["id"]
    # 計画32：登録は体験価値の観測（value_observed, source save）も書く。登録の行は1件だけ
    values = [e for e in repos._events[n:] if e.kind == "value_observed"]
    assert all(e.data["source"] == "save" for e in values)
    kinds = [e.kind for e in repos._events[n:] if e.kind != "value_observed"]
    assert kinds == ["save"]
    save_event = next(e for e in repos._events[n:] if e.kind == "save")
    assert save_event.data == {"saved_id": saved_id, "snapshot_id": first.id}
    assert save_event.conversation_id == conv_id
    client.delete(f"/plans/saved/{saved_id}")
    assert [e.kind for e in repos._events[n:] if e.kind != "value_observed"] == ["save", "unsave"]
    assert repos._events[-1].data == {"saved_id": saved_id, "snapshot_id": first.id}


def test_event_failure_does_not_fail_the_save(client, repos, chat_plan, monkeypatch):
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]

    async def boom(*a, **k):
        raise RuntimeError("events down")

    monkeypatch.setattr(repos, "add_event", boom)
    res = _save(client, conv_id, first.id)
    assert res.status_code == 201
    assert client.delete(f"/plans/saved/{res.json()['id']}").status_code == 204


def test_need_date_snapshot_cannot_be_saved(client, repos, chat_plan):
    conv_id = chat_plan
    p = PlanPayload(status="need_date", plan_state=_first_payload(repos, conv_id).plan_state)
    snap = run(repos.add_snapshot(conv_id, p.model_dump(mode="json"), {}, None, "plan", None))
    res = _save(client, conv_id, snap.id)
    assert res.status_code == 422
    assert run(repos.list_saved(run(repos.get_conversation(conv_id)).user_id)) == []


def test_other_users_plans_and_snapshots_are_404(client, repos, chat_plan):
    conv_id = chat_plan
    first = _snaps(repos, conv_id)[0]
    saved_id = _save(client, conv_id, first.id).json()["id"]
    # 別の利用者に切り替える
    client.cookies.clear()
    assert client.post("/auth/register", json={"display_name": "別の人"}).status_code == 201
    assert client.get(f"/plans/saved/{saved_id}").status_code == 404
    assert client.delete(f"/plans/saved/{saved_id}").status_code == 404
    assert client.get("/plans/saved").json() == []
    assert _save(client, conv_id, first.id).status_code == 404
    # 自分の会話でも、別の会話の snapshot は 404
    own = client.post("/conversations").json()["conversation"]["id"]
    assert _save(client, own, first.id).status_code == 404
    assert _save(client, own, 999_999).status_code == 404
    # 元の利用者からは消えていない
    assert run(repos.get_saved(saved_id)).deleted_at is None


def test_saved_plans_require_login(client, repos):
    assert client.get("/plans/saved").status_code == 401
    assert _save(client, 1, 1).status_code == 401


def test_written_payloads_carry_their_snapshot_id(client, repos, chat_plan):
    conv_id = chat_plan
    body = _ok(client, conv_id, WATER)
    assert body["plan"]["snapshot_id"] == body["snapshot_id"]


def test_previous_state_skips_need_date_between_ok_rows(repos):
    async def go():
        user = await repos.create_user("prev-state", "A", "ja")
        conv = await repos.create_conversation(user.id, "t")
        ok = PlanPayload(status="ok", plan_state=state(DAY)).model_dump(mode="json")
        pending = PlanPayload(status="need_date", plan_state=state(None)).model_dump(mode="json")
        first = await repos.add_snapshot(conv.id, ok, {"tag": "first"}, None, "chat", None)
        await repos.add_snapshot(conv.id, pending, {"tag": "question"}, None, "chat", None)
        second = PlanPayload(status="ok", plan_state=state(DAY + timedelta(days=1))).model_dump(mode="json")
        await repos.add_snapshot(conv.id, second, {"tag": "second"}, None, "plan", None)
        assert await snapshot_store.previous_state(repos, conv.id) == (ok["plan_state"], first.id)
    run(go())


@pytest.mark.asyncio
async def test_saved_view_repairs_legacy_lunch_numbers():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.usecases.saved_plans import _view
    payload = plan(state(DAY), NOW, fair(DAY), data=get_planning_data()).model_dump(mode="json")
    activity = next(s for s in payload["slots"] if s["kind"] == "activity")
    payload["slots"] = [
        {**activity, "start": "14:00", "no": 2},
        {**activity, "start": "12:00", "kind": "lunch", "no": 3},
        {**activity, "start": "10:00", "no": 1},
    ]
    repo = SimpleNamespace(get_snapshot=AsyncMock(return_value=SimpleNamespace(payload=payload)))
    view = await _view(repo, SimpleNamespace(snapshot_id=42))
    assert [(s["start"], s["no"]) for s in view.payload["slots"]] == [("10:00", 1), ("12:00", 2), ("14:00", 3)]
    assert view.payload["snapshot_id"] == 42
    assert payload["slots"][0]["no"] == 2  # Stored snapshot is unchanged.
