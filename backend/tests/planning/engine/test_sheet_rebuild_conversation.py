"""シートの組み直しを会話にも残す。"""

import asyncio
import json
import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.settings import get_settings
from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.usecases.i18n import t
from app.usecases.records.state_merge import split_state
from tests.support.planning_fakes import NOW, fair, state

DAY = date(2026, 10, 18)


@pytest.fixture
def api(monkeypatch):
    import app.routers.plan as router
    import app.usecases.planning.run.engine as engine

    settings = get_settings()
    monkeypatch.setattr(settings, "intake_questions", False)
    monkeypatch.setattr(settings, "question_writer", False)

    async def weather(settings=None):
        return fair(DAY)

    import app.usecases.records.conversation_titles as titles

    async def no_title(*args, **kwargs):
        pass

    monkeypatch.setattr(titles, "retitle", no_title)
    monkeypatch.setattr(engine, "fetch_weather_context", weather)
    monkeypatch.setattr(router, "utcnow", lambda: NOW)
    repos = MemoryRepos()
    set_repos(repos)
    client = TestClient(create_app())
    client.post("/auth/register", json={"display_name": "t"})
    cid = client.post("/conversations").json()["conversation"]["id"]
    yield client, repos, cid
    set_repos(None)


def initial(api, lang="ja"):
    client, repos, cid = api
    if lang == "en":
        # 登録済み利用者の言語を固定する。
        user = next(iter(repos._users.values()))
        asyncio.run(repos.set_user_lang(user.id, lang))
    asyncio.run(repos.add_snapshot(cid, {}, split_state(state(DAY))[1], None, "chat", None))
    response = client.post("/plan", json={"conversation_id": cid})
    assert response.status_code == 200
    assert response.json()["plan"]["status"] == "ok"
    return response.json()


@pytest.mark.parametrize(
    "items,expected,lang",
    [
        ([("effort", "hard")], "体力を「しっかり」にして組み直して", "ja"),
        ([("effort", "easy")], "体力を「らく」にして組み直して", "ja"),
        ([("party_size", 3)], "人数を3人にして組み直して", "ja"),
        ([("youngest", "preschool")], "同行者を「未就学」にして組み直して", "ja"),
        ([("has_car", False)], "車を「なし」にして組み直して", "ja"),
        ([("has_75plus", True)], "75歳以上の方を「あり」にして組み直して", "ja"),
        ([("wheelchair", True)], "車椅子を「あり」にして組み直して", "ja"),
        ([("pets", True)], "ペットを「あり」にして組み直して", "ja"),
        ([("start_time", 600)], "出発を10:00にして組み直して", "ja"),
        ([("end_time", 900)], "終わりを15:00にして組み直して", "ja"),
        ([("end_time", "sunset")], "終わりを日の入りまでにして組み直して", "ja"),
        ([("visit_date", "2026-11-01")], "日にちを11月1日（日）にして組み直して", "ja"),
        ([("interest", "onsen")], "関心に「温泉・ひと休み」を加えて組み直して", "ja"),
        ([("interest", "onsen:neutral")], "関心から「温泉・ひと休み」を外して組み直して", "ja"),
        ([("effort", "hard"), ("party_size", 3)], "体力を「しっかり」、人数を3人にして組み直して", "ja"),
        ([("effort", "hard")], 'Rebuild with activity level set to "Active".', "en"),
        (
            [("effort", "hard"), ("party_size", 3)],
            'Rebuild with activity level set to "Active" and party size set to 3.',
            "en",
        ),
    ],
)
def test_rebuild(api, items, expected, lang):
    client, repos, cid = api
    before = initial(api, lang)
    n = len(asyncio.run(repos.list_snapshots(cid)))
    response = client.post(
        "/plan",
        json={
            "conversation_id": cid,
            "action": {"kind": "set_conditions", "items": [{"key": k, "value": v} for k, v in items]},
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["request_message"] == expected
    assert result["reply_message"]
    assert result["plan"]["status"] == "ok"
    messages = asyncio.run(repos.list_messages(cid))
    user, assistant = messages[-2:]
    assert (user.role, user.content, user.meta) == (
        "user",
        expected,
        {"kind": "plan_note", "answer": expected, "request": True},
    )
    assert assistant.role == "assistant" and assistant.meta["kind"] == "plan_reply"
    assert len(asyncio.run(repos.list_snapshots(cid))) == n + 1
    for key, value in items:
        st = result["plan"]["plan_state"]
        if key == "interest":
            assert st["interests"]["onsen"]["status"] == "confirmed"
        else:
            assert st["conditions"][key]["value"] == (None if value == "sunset" else value)
    if items == [("party_size", 3)]:
        assert ("定員や参加の条件" if lang == "ja" else "capacity and participation rules") in result["reply_message"]
    if items == [("effort", "hard")] and lang == "ja":
        assert "替えました" in result["reply_message"]


def test_frontend_labels_match():
    root = Path(__file__).resolve().parents[4]
    source = (root / "frontend/src/app/lib/i18n.ts").read_text()
    for key, ja, en in re.findall(r'"conditions\.([^"\n]+)": \{ ja: "([^"\n]*)", en: "([^"\n]*)"', source):
        for lang, value in [("ja", ja), ("en", en)]:
            from app.usecases.i18n import T

            if "req." + key not in T:
                continue
            assert t("req." + key, lang) == json.loads('"' + value + '"')
    source = (root / "frontend/src/app/lib/plan.ts").read_text()
    for key, ja, en in re.findall(r'id: "(\w+)", label: "([^"]+)", label_en: "([^"]+)"', source):
        assert t("req.tag." + key, "ja") == ja
        assert t("req.tag." + key, "en") == en


def test_intake_then_rebuild(api, monkeypatch):
    client, repos, cid = api
    monkeypatch.setattr(get_settings(), "intake_questions", True)
    result = client.post(
        "/plan",
        json={
            "conversation_id": cid,
            "action": {
                "kind": "set_conditions",
                "items": [{"key": "visit_date", "value": DAY.isoformat()}, {"key": "start_time", "value": 540}],
            },
        },
    ).json()
    for _ in range(25):
        payload = result["plan"]
        if payload["status"] == "ok":
            break
        q = payload["question"]
        assert q, payload
        options = q["options"]
        option = next((o for o in options if o["skip"]), options[0])
        result = client.post(
            "/plan",
            json={"conversation_id": cid, "action": option["action"], "answer": option["answer"] or option["label"]},
        ).json()
    assert result["plan"]["status"] == "ok"
    result = client.post(
        "/plan", json={"conversation_id": cid, "action": {"kind": "set_condition", "key": "effort", "value": "hard"}}
    ).json()
    assert result["request_message"] == "体力を「しっかり」にして組み直して"
    assert result["reply_message"]
    rows = asyncio.run(repos.list_messages(cid))
    assert [m.role for m in rows[-2:]] == ["user", "assistant"]


@pytest.mark.parametrize(
    "text,lang", [("決めずに進めてください", "ja"), ("決めずに進める", "ja"), ("Skip this for now.", "en")]
)
def test_skip_reading_and_tap(api, text, lang):
    from app.schemas.plan import PlanAction, PlanPayload, Question, QuestionOption
    from app.usecases.dialogue.plan_day_routing import pending_answer
    from app.usecases.planning.core.turn_args import PlanTurn
    from app.usecases.planning.run.pending_answers import pending_intake_action
    from app.usecases.planning.run.run_plan_day import answer_pending_intake
    from app.usecases.planning.write.intake_cards import skip_requested
    from app.usecases.records import conversations, plan_action, snapshot_store

    client, repos, cid = api
    initial(api, lang)
    shown = PlanPayload(
        status="need_question",
        plan_state=state(DAY),
        question=Question(
            key="effort",
            text="歩くのはどのくらい？",
            options=[
                QuestionOption(
                    label=t("intake.skip", lang),
                    answer=t("answer.skip", lang),
                    skip=True,
                    action=PlanAction(kind="skip_question", key="effort"),
                )
            ],
        ),
    )
    assert skip_requested(text)
    assert pending_answer(shown, text, lang)
    action = pending_intake_action(shown, text, lang)
    assert action.kind == "skip_question" and action.key == "effort"
    turn = PlanTurn(plan_payload=shown, user_text=text, lang=lang, now=NOW, weather=fair(DAY))
    advanced = asyncio.run(answer_pending_intake(turn, get_settings()))
    assert advanced is not None and "effort" in advanced.plan_state.asked
    user = next(iter(repos._users.values()))
    asyncio.run(snapshot_store.save_snapshot(repos, user.id, cid, shown, "chat", None, None))
    answer = t("answer.skip", lang)
    result = client.post("/plan", json={"conversation_id": cid, "action": action.model_dump(), "answer": answer})
    assert result.status_code == 200
    rows = asyncio.run(repos.list_messages(cid))
    row = next(m for m in reversed(rows) if m.role == "user")
    assert row.meta["answer"] == answer
    assert row.content == t("note.answer_text", lang, answer=answer)
    assert result.json()["request_message"] is None


@pytest.mark.parametrize("status", ["need_question", "need_date", "need_time", "no_plan"])
def test_rebuild_non_ok(api, monkeypatch, status):
    from app.schemas.plan import PlanPayload, Question
    from app.usecases.records import conversations, plan_action, snapshot_store

    client, repos, cid = api
    before = PlanPayload.model_validate(initial(api)["plan"])
    payload = before.model_copy(deep=True)
    payload.status = status
    payload.notes = ["条件に合う体験がありません。"]
    payload.question = (
        Question(key="effort", text="どのくらい歩きますか？", options=[]) if status == "need_question" else None
    )

    async def build(*args, **kwargs):
        return payload

    monkeypatch.setattr(plan_action, "build_plan", build)
    result = client.post(
        "/plan", json={"conversation_id": cid, "action": {"kind": "set_condition", "key": "effort", "value": "hard"}}
    )
    assert result.status_code == 200
    rows = asyncio.run(repos.list_messages(cid))
    assert [r.role for r in rows[-2:]] == ["user", "assistant"]
    assert rows[-2].content == result.json()["request_message"]
    assert rows[-1].meta["kind"] == ("plan_reply" if status == "no_plan" else "plan_question")


@pytest.mark.parametrize("note", [None, "", "体力を変えました（この日の地域の候補では、プランは変わりませんでした）"])
def test_empty_or_unchanged_reply(note):
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.write.condition_text import condition_reply_text

    before = PlanPayload(status="ok", plan_state=state(DAY))
    after = before.model_copy(deep=True)
    after.change_note = note
    assert t("req.kept", "ja") in condition_reply_text(after, before)


def test_change_reply_preserves_title_parentheses():
    from app.schemas.plan import PlanPayload
    from app.usecases.planning.run.engine import plan
    from app.usecases.planning.write.condition_text import condition_reply_text

    before = plan(state(DAY), NOW, fair(DAY))
    after = before.model_copy(deep=True)
    after.slots[0].activity_id = "changed"
    after.change_note = "体力を変えました（午前を「体験（短いコース）」に替えました）"
    assert condition_reply_text(after, before) == "体力を変えました。午前を「体験（短いコース）」に替えました。"


def test_origin_and_return(api):
    client, repos, cid = api
    initial(api)
    for key, value, expected in [
        ("origin", "ORG-0002", "出発地を「道の駅鳥海」にして組み直して"),
        ("return_trip", False, "到着地は決めずに組み直して"),
    ]:
        n = len(asyncio.run(repos.list_snapshots(cid)))
        # 条件シートからは set_conditions で届く
        result = client.post(
            "/plan",
            json={
                "conversation_id": cid,
                "action": {"kind": "set_conditions", "items": [{"key": key, "value": value}]},
            },
        )
        assert result.status_code == 200
        body = result.json()
        assert body["request_message"] == expected and body["reply_message"]
        origin = body["plan"]["plan_state"]["origin"]
        assert origin["ref"] == "ORG-0002"
        if key == "return_trip":
            assert origin["return_trip"] is False
        assert len(asyncio.run(repos.list_snapshots(cid))) == n + 1
        assert [m.role for m in asyncio.run(repos.list_messages(cid))[-2:]] == ["user", "assistant"]


def test_single_origin_action_records_request(api):
    """地図・現在地からの出発地の変更も会話に残す。"""
    client, repos, cid = api
    initial(api)
    before = len(asyncio.run(repos.list_messages(cid)))
    result = client.post(
        "/plan",
        json={"conversation_id": cid, "action": {"kind": "set_condition", "key": "origin", "value": "ORG-0002"}},
    )
    assert result.status_code == 200 and result.json()["request_message"] == "出発地を「道の駅鳥海」にして組み直して"
    assert any(m.meta.get("request") for m in asyncio.run(repos.list_messages(cid))[before:])


def test_effort_hard_then_easy(api):
    client, repos, cid = api
    initial(api)
    for effort in ("hard", "easy"):
        result = client.post(
            "/plan",
            json={"conversation_id": cid, "action": {"kind": "set_condition", "key": "effort", "value": effort}},
        )
        assert result.status_code == 200
        assert result.json()["plan"]["plan_state"]["conditions"]["effort"]["value"] == effort
        assert result.json()["reply_message"]
    assert result.json()["request_message"] == "体力を「らく」にして組み直して"


def test_three_conditions_and_mixed_interest():
    from app.catalog.activity_store import get_planning_data
    from app.schemas.plan import ConditionItem
    from app.usecases.planning.write.condition_text import condition_request_text

    items = [
        ConditionItem(key=k, value=v) for k, v in [("effort", "hard"), ("party_size", 3), ("interest", "onsen:neutral")]
    ]
    assert (
        condition_request_text(items, state(DAY), get_planning_data())
        == "体力を「しっかり」、人数を3人にして、関心から「温泉・ひと休み」を外して組み直して"
    )
    assert (
        condition_request_text(items, state(DAY), get_planning_data(), "en")
        == 'Rebuild with activity level set to "Active", party size set to 3 and "Hot springs & rest" removed from interests.'
    )


@pytest.mark.parametrize(
    "text,expected",
    [
        ("体力をしっかりにして組み直して", "hard"),
        ("体力を「らく」にして", "easy"),
        ("体力はふつうでお願いします", "normal"),
        ("Change the activity level to Active and rebuild the plan.", "hard"),
        ("Set fitness to easy please", "easy"),
        ("Activity level: Normal", "normal"),
    ],
)
def test_named_effort_in_text_sets_effort(text, expected):
    """画面の体力の値を名指しした文は、LLM が体力を渡さなくても当てる。"""
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import PlanDayArgs

    st = state(DAY, effort="normal" if expected != "normal" else "hard")
    out = apply_args(PlanDayArgs(), st, text, NOW.date(), get_planning_data())
    assert out.state.conditions.effort.value == expected and out.changed


@pytest.mark.parametrize("text", ["体力に自信がありません", "How active is the hike?", "体力はどのくらい要りますか？"])
def test_no_named_effort(text):
    from app.catalog.activity_store import get_planning_data
    from app.usecases.planning.apply.apply_args import apply_args
    from app.usecases.planning.core.turn_args import PlanDayArgs

    st = state(DAY, effort="normal")
    out = apply_args(PlanDayArgs(), st, text, NOW.date(), get_planning_data())
    assert out.state.conditions.effort.value == "normal"


@pytest.mark.parametrize(
    "lang,note,text,expected",
    [
        (
            "ja",
            "体力の目安を「しっかり」にしました（この日の地域の候補では、プランは変わりませんでした）",
            "体力の目安を「しっかり」にしました",
            "体力の目安を「しっかり」にしました。新しい条件でも、この日の候補では今の体験がいちばん合っていたので、プランはそのままにしました。",
        ),
        (
            "en",
            'Activity level set to "Active" (The plan did not change)',
            'Activity level set to "Active"',
            'Activity level set to "Active". With the new conditions, the current experiences were still the best fit for that day, so I kept the plan.',
        ),
        (
            "ja",
            "体力の目安を「しっかり」にしました（午前を「A」に替えました）",
            "体力の目安を「しっかり」にしました。午前を「A」に替えました。",
            "体力の目安を「しっかり」にしました。午前を「A」に替えました。",
        ),
        (
            "ja",
            "温泉・ひと休みを多めにしました（プランは変わりませんでした）",
            "好みとして覚えました。",
            "好みとして覚えました。",
        ),
    ],
)
def test_typed_condition_change_says_why_kept(lang, note, text, expected):
    """文で条件を変えて体験が同じだったときも、そのままにした理由を言う。"""
    from types import SimpleNamespace

    from app.schemas.plan import PlanPayload
    from app.usecases.planning.write.answer_text import kept_reason

    p = SimpleNamespace(change_note=note)
    assert kept_reason(text, p, lang) == expected
