"""40a の HTTP 契約（TestClient を使うため、制約のある環境では実行しない）。"""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers._deps import current_user
from app.routers import chat as chat_router
from app.schemas.plan import Chip, PlanAction, Suggestion
from app.usecases import conversations
from app.usecases.planning.engine import plan
from app.usecases.planning.edit_parse import EditSpec
from planning_fakes import fair
from test_planning_edit_engine import D, DAY, NOW, setup, run


@pytest.fixture
def api(monkeypatch):
    repos = MemoryRepos()
    user = asyncio.run(repos.create_user('test40', '試験', 'ja'))
    conv = asyncio.run(repos.create_conversation(user.id, '試験'))
    set_repos(repos)
    app = create_app()
    app.dependency_overrides[current_user] = lambda: user

    async def weather(**kwargs):
        return fair(DAY, now=NOW)

    async def build(st, action=None, **kwargs):
        return plan(st, NOW, fair(DAY, now=NOW), action, data=D, lang=kwargs.get('lang', 'ja'))

    monkeypatch.setattr('app.crud.jma_client.fetch_weather_context', weather)
    monkeypatch.setattr(conversations, 'build_plan', build)
    monkeypatch.setattr(chat_router, 'utcnow', lambda: NOW)
    monkeypatch.setattr('app.routers.plan.utcnow', lambda: NOW)
    yield TestClient(app), repos, user, conv
    set_repos(None)


def test_event_auth():
    set_repos(MemoryRepos())
    try:
        response = TestClient(create_app()).post('/events', json={'kind': 'timeline_tap', 'data': {'kind': 'pin', 'no': 1}})
        assert response.status_code == 401
    finally:
        set_repos(None)


def test_events_ownership_and_storage(api):
    client, repos, user, conv = api
    request = {'conversation_id': conv.id, 'kind': 'timeline_tap', 'data': {'kind': 'leg', 'from_no': 0, 'to_no': 50}}
    assert client.post('/events', json=request).status_code == 204
    event = repos._events[-1]
    assert event.user_id == user.id and event.conversation_id == conv.id
    assert event.kind == 'timeline_tap'
    assert event.data == {**request['data'], 'no': None}
    other = asyncio.run(repos.create_user('other40', '別の人', 'ja'))
    foreign = asyncio.run(repos.create_conversation(other.id, '別の会話'))
    count = len(repos._events)
    assert client.post('/events', json={**request, 'conversation_id': foreign.id}).status_code == 404
    assert len(repos._events) == count
    assert client.post('/events', json={**request, 'conversation_id': None}).status_code == 204


@pytest.mark.parametrize('data', [
    {'kind': 'pin', 'no': -1}, {'kind': 'pin', 'no': 51}, {'kind': 'leg', 'from_no': 51},
    {'kind': 'leg', 'to_no': -1}, {'kind': 'pin', 'no': True}, {'kind': 'other'},
    {'kind': 'pin', 'extra': 1}, {'kind': 'activity', 'no': 1.5},
])
def test_event_rejects_invalid_data(api, data):
    client, repos, _, _ = api
    assert client.post('/events', json={'kind': 'timeline_tap', 'data': data}).status_code == 422
    assert not repos._events


def test_event_rejects_extra_top_level(api):
    client, _, _, _ = api
    assert client.post('/events', json={'kind': 'timeline_tap', 'data': {'kind': 'pin'}, 'extra': 1}).status_code == 422


@pytest.mark.parametrize('kind', ['edit', 'chip'])
def test_suggestion_via_preserves_label_and_reply(api, kind):
    client, repos, user, conv = api
    payload = run(setup())
    action = PlanAction(kind='edit', value=EditSpec(op='extend', until=1140).dumps()) if kind == 'edit' else PlanAction(kind='chip', chip_id='other_area')
    label = 'もう少し長く楽しみたい' if kind == 'edit' else '別の地域も見たい'
    suggestion = Suggestion(kind='add_one' if kind == 'edit' else 'other_area', label=label, action=action)
    payload.suggestions = [suggestion]
    asyncio.run(conversations._save_snapshot(repos, user.id, conv.id, payload, 'chat', None, None))
    response = client.post('/plan', json={'conversation_id': conv.id, 'action': action.model_dump(), 'answer': label, 'via': 'suggestion'})
    assert response.status_code == 200, response.text
    body = response.json()
    rows = asyncio.run(repos.list_messages(conv.id))
    assert next(x for x in rows if x.role == 'user').content == label
    assert rows[-1].role == 'assistant' and rows[-1].meta['kind'] == 'plan_reply'
    assert rows[-1].content == body['reply_message'] == body['plan']['change_note']
    assert rows[-1].meta['thought'] == body['thought']
    assert rows[-1].meta['elapsed_ms'] == body['elapsed_ms'] >= 0
    chosen = [e for e in repos._events if e.kind == 'suggestion_chosen']
    assert len(chosen) == 1 and chosen[0].data == {'kind': suggestion.kind, 'label': label}
    if kind == 'edit':
        assert any(e.kind == 'option_chosen' for e in repos._events)
    assert asyncio.run(repos.latest_snapshot(conv.id)).payload['suggestions'] == body['plan']['suggestions']


def test_done_contains_thought_before_persistence(api, monkeypatch):
    client, repos, _, conv = api

    async def stream(*args, **kwargs):
        yield {'event': 'tool_start', 'data': {'id': 's', 'tool': 'search_knowledge', 'queries': ['丸池様 営業時間']}}
        yield {'event': 'tool_end', 'data': {'id': 's', 'tool': 'search_knowledge', 'hit_count': 1}}
        yield {'event': 'token', 'data': {'text': '資料を確認しました。'}}
        yield {'event': 'done', 'data': {'finish_reason': 'stop', 'tool_calls': 1}}

    monkeypatch.setattr(chat_router, 'stream_chat_turn', stream)
    response = client.post('/chat', json={'conversation_id': conv.id, 'message': '営業時間は？'})
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
    done = events[-1]
    assert done['thought'] and done['elapsed_ms'] >= 0
    rows = asyncio.run(repos.list_messages(conv.id))
    assert rows[-1].meta['thought'] == done['thought']
    assert rows[-1].meta['elapsed_ms'] == done['elapsed_ms']


def test_chat_suggestions_are_saved(api, monkeypatch):
    client, repos, _, conv = api
    p = run(setup(540))

    async def stream(*args, **kwargs):
        yield {'event': 'tool_start', 'data': {'id': 'p', 'tool': 'plan_day'}}
        yield {'event': 'plan', 'data': p.model_dump(mode='json')}
        yield {'event': 'tool_end', 'data': {'id': 'p', 'tool': 'plan_day', 'hit_count': 1}}
        yield {'event': 'token', 'data': {'text': '組みました。'}}
        yield {'event': 'done', 'data': {}}

    monkeypatch.setattr(chat_router, 'stream_chat_turn', stream)
    response = client.post('/chat', json={'conversation_id': conv.id, 'message': '組んでください'})
    blocks = response.text.strip().split('\n\n')
    sent = next(json.loads(b.split('\ndata: ')[1]) for b in blocks if b.startswith('event: plan\n'))
    snap = asyncio.run(repos.latest_snapshot(conv.id))
    assert sent['suggestions'] == snap.payload['suggestions']
    assert len(sent['suggestions']) <= 2
    assert asyncio.run(repos.list_messages(conv.id))[-1].meta['thought']
