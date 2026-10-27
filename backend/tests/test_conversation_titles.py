"""題の更新・所有権・論理削除と背景処理の競合。"""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.startup import set_repos
from app.core.settings import get_settings
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.usecases import conversation_titles as titles, conversations


def run(task):
    return asyncio.run(task)


@pytest.fixture
def setup():
    repos = MemoryRepos()
    set_repos(repos)
    client = TestClient(create_app())
    registered = client.post('/auth/register', json={'display_name': 'Test'}).json()
    user = run(repos.get_user_by_login(registered['login_id']))
    yield repos, client, user
    set_repos(None)


def test_clean_and_fallback():
    assert titles.clean_title('「丸池様について」。\n', 'ja') == '丸池様について'
    assert titles.clean_title('山' * 30, 'ja') == ''
    assert titles.clean_title('A' * 60, 'en') == ''
    assert titles.clean_title('<think>abc', 'ja') == ''
    assert titles.fallback_title('こんにちは。丸池様について教えてください。', None, 'ja') == '丸池様'


def test_rename_pin_delete_and_export_data(setup):
    repos, client, user = setup
    assert user is not None
    conv = run(repos.create_conversation(user.id, '仮の題'))
    run(repos.add_message(conv.id, 'user', '丸池様について', {}))
    run(repos.add_message(conv.id, 'assistant', '湧水の池です', {}))
    path = f'/conversations/{conv.id}'
    assert client.patch(path, json={'title': '水辺の散策', 'pinned': True}).status_code == 204
    assert client.get('/conversations').json()[0]['pinned'] is True
    assert run(repos.get_conversation(conv.id)).title_source == 'manual'
    assert run(titles.retitle(repos, user, conv.id, get_settings(), force=True)) is None
    assert client.patch(path, json={'title': ' '}).status_code == 422
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404
    assert client.get('/conversations/latest').status_code == 404
    assert client.get('/conversations').json() == []
    assert len(run(repos.list_messages(conv.id))) == 2
    assert len(run(repos.list_conversations(user.id))) == 1
    events = run(repos.list_events(user.id))
    assert [e.kind for e in events][-2:] == ['conversation_renamed', 'conversation_deleted']
    assert all(e.data == {} for e in events[-2:])
    with pytest.raises(conversations.ConversationNotFound):
        run(conversations.prepare_turn(repos, user, conv.id, '続き', datetime.now(timezone.utc)))


def test_auto_stages_and_manual_race(setup, monkeypatch):
    repos, _, user = setup
    conv = run(repos.create_conversation(user.id, '仮'))
    run(repos.add_message(conv.id, 'user', '鳥海山の植生について教えて', {}))
    run(repos.add_message(conv.id, 'assistant', '高山植物があります', {}))
    class LLM:
        async def ainvoke(self, messages):
            return SimpleNamespace(content='「鳥海山の植生」。')
    monkeypatch.setattr(titles, 'build_title_llm', lambda settings: LLM())
    assert run(titles.retitle(repos, user, conv.id, get_settings(), dry_run=True)) == '鳥海山の植生'
    assert run(repos.get_conversation(conv.id)).title == '仮'
    run(titles.retitle(repos, user, conv.id, get_settings()))
    assert run(repos.get_conversation(conv.id)).title_source == 'answer'
    assert run(titles.retitle(repos, user, conv.id, get_settings())) is None
    run(repos.add_snapshot(conv.id, {'status': 'ok'}, {}, None, 'chat', None))
    run(titles.retitle(repos, user, conv.id, get_settings()))
    assert run(repos.get_conversation(conv.id)).title_source == 'plan'
    class RacingLLM:
        async def ainvoke(self, messages):
            await repos.update_conversation(conv.id, title='手動', title_source='manual')
            return SimpleNamespace(content='自動')
    monkeypatch.setattr(titles, 'build_title_llm', lambda settings: RacingLLM())
    run(titles.retitle(repos, user, conv.id, get_settings(), force=True))
    assert run(repos.get_conversation(conv.id)).title == '手動'


def test_other_user_and_saved_rename(setup):
    repos, client, user = setup
    other = run(repos.create_user('other-titles', 'Other', 'en'))
    conv = run(repos.create_conversation(other.id, 'other'))
    assert client.patch(f'/conversations/{conv.id}', json={'title': 'x'}).status_code == 404
    assert client.delete(f'/conversations/{conv.id}').status_code == 404
    own = run(repos.create_conversation(user.id, 'own'))
    snap = run(repos.add_snapshot(own.id, {}, {}, None, 'chat', None))
    saved = run(repos.save_plan(user.id, own.id, snap.id, 'old', 'hash'))
    # 空の古い payload でも名前変更は所有権だけで判定する。
    assert client.patch(f'/plans/saved/{saved.id}', json={'title': 'new'}).status_code == 204
    assert run(repos.get_saved(saved.id)).title == 'new'
    assert client.patch(f'/saved-plans/{saved.id}', json={'title': 'alias'}).status_code == 204
    assert run(repos.get_saved(saved.id)).title == 'alias'
    foreign = run(repos.save_plan(other.id, conv.id, snap.id, 'other', 'other-hash'))
    assert client.patch(f'/saved-plans/{foreign.id}', json={'title': 'x'}).status_code == 404


def test_failed_generation_uses_fallback_and_deleted_export(setup, monkeypatch):
    repos, _, user = setup
    conv = run(repos.create_conversation(user.id, '仮'))
    run(repos.add_message(conv.id, 'user', 'こんにちは。丸池様について教えてください。', {}))
    run(repos.add_message(conv.id, 'assistant', '湧水の池です。', {}))
    class FailedLLM:
        async def ainvoke(self, messages):
            raise TimeoutError()
    monkeypatch.setattr(titles, 'build_title_llm', lambda settings: FailedLLM())
    assert run(titles.retitle(repos, user, conv.id, get_settings())) == '丸池様'
    run(repos.update_conversation(conv.id, deleted_at=datetime.now(timezone.utc)))
    run(repos.add_snapshot(conv.id, {'status': 'no_plan'}, {}, None, 'chat', None))
    from app.usecases.experiment_export import load_participant, turn_rows, plan_rows
    data = run(load_participant(repos, user))
    assert turn_rows(data)[0]['deleted'] is True
    assert plan_rows(data)[0]['deleted'] is True


def test_title_client_has_small_budget_and_no_thinking(title_llm_offline, monkeypatch):
    import langchain_openai
    received = {}
    def fake_client(**kwargs):
        received.update(kwargs)
        return object()
    monkeypatch.setattr(langchain_openai, 'ChatOpenAI', fake_client)
    title_llm_offline(get_settings())
    assert received['max_tokens'] == 80
    assert received['timeout'] == 20.0 and received['max_retries'] == 0
    assert received['temperature'] == 0.1 and received['streaming'] is False
    assert received['extra_body']['chat_template_kwargs']['enable_thinking'] is False


@pytest.mark.parametrize('punctuation', ['．', '。', '、', '.', ',', '!', '?'])
def test_trailing_punctuation(punctuation):
    assert titles.clean_title('植生' + punctuation, 'ja') == '植生'
    assert titles.fallback_title('植生' + punctuation, None, 'ja') == '植生'


def test_readable_long_fallback():
    assert titles.fallback_title('来週の土曜、10時から、車で滝を見に行きたい', None, 'ja') == '車で滝を見に行きたい'
    assert titles.clean_title('Weekend Waterfall Road Trip with friends and family', 'en') == 'Weekend Waterfall Road Trip with friends'
    assert titles.fallback_title('ありがとう', None, 'ja') == titles.t('conv.new_title', 'ja')


@pytest.mark.parametrize('lang,language', [('ja', 'Japanese'), ('en', 'English')])
def test_force_updates_plan_and_prompt_language(setup, monkeypatch, lang, language):
    repos, _, user = setup
    from dataclasses import replace
    user = replace(user, lang=lang)
    conv = run(repos.create_conversation(user.id, 'old'))
    run(repos.update_conversation(conv.id, title_source='plan'))
    run(repos.add_message(conv.id, 'user', '丸池様', {}))
    run(repos.add_message(conv.id, 'assistant', '池です', {}))
    run(repos.add_snapshot(conv.id, {'status': 'ok'}, {}, None, 'chat', None))
    class LLM:
        async def ainvoke(self, messages):
            assert language in messages[0][1]
            assert '名詞句' in messages[0][1] or 'noun phrase' in messages[0][1]
            return SimpleNamespace(content='New title')
    monkeypatch.setattr(titles, 'build_title_llm', lambda settings: LLM())
    assert run(titles.retitle(repos, user, conv.id, get_settings())) is None
    run(titles.retitle(repos, user, conv.id, get_settings(), force=True))
    assert run(repos.get_conversation(conv.id)).title == 'New title'


def test_first_message_preserves_concurrent_manual_title(setup, monkeypatch):
    repos, _, user = setup
    conv = run(repos.create_conversation(user.id, '仮'))
    original = repos.list_messages
    async def racing_list(conversation_id):
        await repos.update_conversation(conversation_id, title='手動名', title_source='manual')
        return await original(conversation_id)
    monkeypatch.setattr(repos, 'list_messages', racing_list)
    run(conversations.prepare_turn(repos, user, conv.id, '新しい発話', datetime.now(timezone.utc)))
    assert run(repos.get_conversation(conv.id)).title == '手動名'


def test_cancel_deleted_conversation_keeps_messages(setup):
    repos, client, user = setup
    conv = run(repos.create_conversation(user.id, '仮'))
    turn_id = '01234567-0123-4123-8123-0123456789ab'
    msg = run(repos.add_message(conv.id, 'user', '残す発話', {'client_turn_id': turn_id}))
    assert client.delete(f'/conversations/{conv.id}').status_code == 204
    for _ in range(2):
        response = client.post('/conversations/cancel', json={'client_turn_id': turn_id})
        assert response.status_code == 200
        assert response.json() == {'deleted': False, 'pending': False}
    assert run(repos.list_messages(conv.id)) == [msg]
