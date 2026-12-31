"""管理認証・権限・モデル状態の非 HTTP テスト。外部接続は行わない。"""

import asyncio
from datetime import UTC, datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.core.settings import Settings
from app.crud.repos_memory import MemoryRepos
from app.routers._errors import problem_of
from app.usecases.accounts import accounts, admin
from app.usecases.backends import llm_profile
from app.usecases.records import conversations, turn_prep
from app.usecases.records.experiment_export import TURN_COLUMNS, load_participant, turn_rows

NOW = datetime.now(UTC)


@pytest.fixture
def configured(monkeypatch):
    settings = Settings(
        admin_names=" ＨＡＲＵＫＡ , Second Admin ", admin_passphrase="秘密の合言葉", model_switcher_url="http://fake"
    )
    monkeypatch.setattr(accounts, "get_settings", lambda: settings)
    monkeypatch.setattr(llm_profile, "get_settings", lambda: settings)
    monkeypatch.setattr(accounts, "attempts", accounts.LoginAttempts())
    return settings


@pytest.mark.asyncio
async def test_admin_registration_promotion_and_session(configured, caplog):
    repos = MemoryRepos()
    user, token = await accounts.register(repos, "Haruka", "ja", NOW, configured.admin_passphrase)
    assert user.role == "admin"
    session = await repos.get_session(token)
    assert session.is_admin and accounts.session_is_admin(user, session)  # 合言葉を確かめて登録したので、最初から管理者
    other = await repos.create_user("second admin", "Second Admin", "en")
    await accounts.initialize_admins(repos)
    assert (await repos.get_user(other.id)).role == "admin"
    configured.admin_names = "nobody"
    configured.admin_passphrase = ""
    await accounts.initialize_admins(repos)
    assert (await repos.get_user(user.id)).role == "admin"
    assert "ADMIN_PASSPHRASE が未設定のため管理機能は無効" in caplog.text
    _, token = await accounts.login(repos, "haruka", NOW)
    assert not (await repos.get_session(token)).is_admin


@pytest.mark.asyncio
async def test_passwords_unicode_and_revoked_authority(configured):
    repos = MemoryRepos()
    user, _ = await accounts.register(repos, "haruka", "ja", NOW, configured.admin_passphrase)
    for password, code in [(None, "password_required"), ("", "password_required"), ("違う", "password_wrong")]:
        with pytest.raises(accounts.LoginFailure) as caught:
            await accounts.login(repos, "ＨＡＲＵＫＡ", NOW, password, "ip")
        assert problem_of(caught.value).status == 401 and caught.value.detail["code"] == code
    _, token = await accounts.login(repos, "haruka", NOW, configured.admin_passphrase, "ip")
    session = await repos.get_session(token)
    assert session.is_admin and accounts.session_is_admin(user, session)
    assert (await repos.list_events(user.id))[-1].data == {"ip": "ip"}
    await repos.set_user_role(user.id, "member")
    assert not accounts.session_is_admin(await repos.get_user(user.id), session)
    member, token = await accounts.login(repos, "haruka", NOW)
    assert not (await repos.get_session(token)).is_admin
    assert await accounts.login(repos, "unknown", NOW) is None


def test_limiter_ip_name_expiry_and_success():
    now = [0.0]
    limiter = accounts.LoginAttempts(lambda: now[0])
    for _ in range(5):
        assert not limiter.blocked("ip1", "name1")
        limiter.fail("ip1", "name1")
    # 同じ接続元は、別の名前でも止まる。別の接続元は、その名前を 5 回失敗しただけでは止められない
    assert limiter.blocked("ip1", "name2")
    assert not limiter.blocked("ip2", "name1")
    assert not limiter.blocked("ip2", "name2")
    now[0] = 900
    assert not limiter.blocked("ip1", "name1")


def test_limiter_name_wide_limit_needs_many_failures_and_success_clears_it():
    now = [0.0]
    limiter = accounts.LoginAttempts(lambda: now[0])
    for i in range(accounts.NAME_FAILURE_LIMIT):
        assert not limiter.blocked(f"ip{i}", "name1")
        limiter.fail(f"ip{i}", "name1")  # 接続元ごとには 1 回だけ
    assert limiter.blocked("other", "name1")  # 名前に対する失敗が多すぎる（接続元を散らした総当たり）
    assert not limiter.blocked("other", "name2")
    limiter.success("name1")
    assert not limiter.blocked("other", "name1")


@pytest.mark.asyncio
async def test_login_limited_on_sixth_attempt(configured):
    repos = MemoryRepos()
    await accounts.register(repos, "haruka", "ja", NOW, configured.admin_passphrase)
    for _ in range(5):
        with pytest.raises(accounts.LoginFailure) as caught:
            await accounts.login(repos, "haruka", NOW, "wrong", "one")
        assert problem_of(caught.value).status == 401
    with pytest.raises(accounts.LoginFailure) as caught:
        await accounts.login(repos, "haruka", NOW, configured.admin_passphrase, "one")
    assert problem_of(caught.value).status == 429
    # 別の接続元（本人）は、他人の 5 回の失敗に巻き込まれない
    assert await accounts.login(repos, "haruka", NOW, configured.admin_passphrase, "two") is not None


@pytest.mark.asyncio
async def test_role_changes_last_admin_noop_and_events(configured):
    repos = MemoryRepos()
    a, _ = await accounts.register(repos, "haruka", "ja", NOW, configured.admin_passphrase)
    b, _ = await accounts.register(repos, "member", "ja", NOW)
    with pytest.raises(admin.RoleError) as caught:
        await admin.change_role(repos, a.id, a.id, "member")
    assert problem_of(caught.value).status == 409
    assert (await admin.change_role(repos, a.id, a.id, "admin"))["role"] == "admin"
    assert await repos.list_events(a.id) == []
    await admin.change_role(repos, a.id, b.id, "admin")
    await admin.change_role(repos, a.id, a.id, "member")
    event = (await repos.list_events(a.id))[-1]
    assert event.kind == "role_changed" and event.data == {"target_user_id": a.id, "from": "admin", "to": "member"}
    with pytest.raises(admin.RoleError) as caught:
        await admin.change_role(repos, b.id, 99999, "admin")
    assert problem_of(caught.value).status == 404


class FakeSwitcher:
    def __init__(self, *, fail=False):
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.fail = fail
        self.timeouts = []

    def client(self, timeout):
        self.timeouts.append(timeout)
        owner = self

        class Client:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def post(self, url, json):
                assert url == "http://fake/switch" and json == {"target": "fast"}
                owner.entered.set()
                await owner.release.wait()
                return httpx.Response(
                    500 if owner.fail else 200, json={"ok": not owner.fail}, request=httpx.Request("POST", url)
                )

            async def get(self, url):
                return httpx.Response(
                    200, json={"active": "detailed" if owner.fail else "fast"}, request=httpx.Request("GET", url)
                )

        return Client()


@pytest.mark.asyncio
async def test_switch_success_restore_meta_and_export(configured, monkeypatch):
    repos = MemoryRepos()
    user = await repos.create_user("a", "A", "ja")
    fake = FakeSwitcher()
    state = llm_profile.ProfileState(fake.client)
    monkeypatch.setattr(llm_profile, "state", state)
    assert await state.start(repos, configured, user.id, "fast")
    await fake.entered.wait()
    assert state.switching and state.target == "fast"
    with pytest.raises(llm_profile.ProfileConflict):
        await state.start(repos, configured, user.id, "fast")
    fake.release.set()
    await state.task
    assert not state.switching and state.active == "fast" and state.last_error is None
    assert (await repos.get_setting("llm_profile"))["active"] == "fast"
    assert 1200 in fake.timeouts
    assert not await state.start(repos, configured, user.id, "fast")
    restored = llm_profile.ProfileState()
    await restored.initialize(repos)
    assert restored.active == "fast" and restored.last_switched_at == state.last_switched_at
    conv = await repos.create_conversation(user.id, "相談")
    await repos.add_message(conv.id, "user", "こんにちは", {})
    prep = SimpleNamespace(conversation=conv)
    await turn_prep.record_answer(repos, prep, "回答", {})
    message = (await repos.list_messages(conv.id))[-1]
    assert message.meta == {"llm_profile": "fast", "llm_model": configured.vllm_fast_model}
    row = turn_rows(await load_participant(repos, user))[0]
    assert tuple(row) == TURN_COLUMNS
    assert row["llm_profile"] == "fast" and row["llm_model"] == configured.vllm_fast_model
    events = await repos.list_events(user.id)
    assert [e.data["status"] for e in events] == ["started", "done"]


@pytest.mark.asyncio
async def test_switch_failure_and_disabled(configured):
    repos = MemoryRepos()
    user = await repos.create_user("a", "A", "ja")
    fake = FakeSwitcher(fail=True)
    fake.release.set()
    state = llm_profile.ProfileState(fake.client)
    await state.start(repos, configured, user.id, "fast")
    await state.task
    assert state.last_error and state.active == "detailed" and not state.switching
    assert (await repos.list_events(user.id))[-1].data["status"] == "failed"
    assert await repos.get_setting("llm_profile") is None
    configured.model_switcher_url = ""
    with pytest.raises(llm_profile.ProfileConflict):
        await state.start(repos, configured, user.id, "fast")
    assert not (await state.status(configured))["switch_enabled"]


@pytest.mark.asyncio
async def test_failed_switch_recovers_remote_active(configured):
    repos = MemoryRepos()
    user = await repos.create_user("a", "A", "ja")

    class RecoveringClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, *args, **kwargs):
            raise TimeoutError("応答がありません")

        async def get(self, url):
            return httpx.Response(200, json={"active": "fast"}, request=httpx.Request("GET", url))

    state = llm_profile.ProfileState(RecoveringClient)
    await state.start(repos, configured, user.id, "fast")
    await state.task
    assert state.active == "fast" and "TimeoutError" in state.last_error
    assert not state.switching and state.target is None


def test_all_llm_builders_use_active_profile(configured, monkeypatch):
    from app.usecases.backends.llm_pool import build_writer_llm
    from app.usecases.chat_turn import build_llm
    from app.usecases.chat_turn.llm_factory import build_rewrite_llm

    state = llm_profile.ProfileState()
    state.active = "fast"
    monkeypatch.setattr(llm_profile, "state", state)
    configured.vllm_fast_base_url = "http://fast/v1"
    configured.vllm_fast_model = "fast-model"
    for build in (build_llm, build_rewrite_llm, build_writer_llm):
        model = build(configured)
        assert model.model_name == "fast-model" and model.openai_api_base == "http://fast/v1"


@pytest.mark.asyncio
async def test_admin_name_needs_the_passphrase_to_register(configured):
    """先に登録しただけの人が管理者名を取れない。合言葉があれば登録でき、管理者になる"""
    repos = MemoryRepos()
    for password, code in [(None, "password_required"), ("", "password_required"), ("違う", "password_wrong")]:
        with pytest.raises(accounts.LoginFailure) as caught:
            await accounts.register(repos, "ＨＡＲＵＫＡ", "ja", NOW, password, "ip")
        assert problem_of(caught.value).status == 401 and caught.value.detail["code"] == code
    assert await repos.get_user_by_login("haruka") is None  # 何も作られていない
    for _ in range(4):
        with pytest.raises(accounts.LoginFailure):
            await accounts.register(repos, "second admin", "ja", NOW, "違う", "ip")
    with pytest.raises(accounts.LoginFailure) as caught:  # 5 回目の失敗のあと、同じ接続元は止まる
        await accounts.register(repos, "haruka", "ja", NOW, configured.admin_passphrase, "ip")
    assert problem_of(caught.value).status == 429
    user, _ = await accounts.register(repos, "haruka", "ja", NOW, configured.admin_passphrase, "other-ip")
    assert user.role == "admin"
    member, _ = await accounts.register(repos, "ふつうの人", "ja", NOW)  # 管理者名でなければ合言葉は要らない
    assert member.role == "member"


@pytest.mark.asyncio
async def test_admin_name_registers_without_passphrase_when_admin_is_disabled(configured):
    configured.admin_passphrase = ""
    user, _ = await accounts.register(MemoryRepos(), "haruka", "ja", NOW)
    assert user.role == "admin"


def test_failures_from_a_proxy_address_do_not_lock_the_admin_for_everyone():
    """接続元が内部のアドレス（プロキシ・docker の橋）にしか見えないとき、接続元の枠で止めない（全員が同じ値に見えるため）。
    総当たりは呼び名の枠（20 回）が止める。公開のアドレスは今までどおり 5 回で止まる。"""
    from app.usecases.accounts.accounts import NAME_FAILURE_LIMIT, LoginAttempts

    a = LoginAttempts(clock=lambda: 0.0)
    for _ in range(5):
        a.fail("172.18.0.1", "admin")
    assert not a.blocked("172.18.0.1", "admin") and not a.blocked("93.184.216.9", "admin")
    for _ in range(NAME_FAILURE_LIMIT - 5):
        a.fail("127.0.0.1", "admin")
    assert a.blocked("93.184.216.9", "admin")  # 呼び名の枠は、接続元に関わらず総当たりを止める
    b = LoginAttempts(clock=lambda: 0.0)
    for _ in range(5):
        b.fail("93.184.216.5", "admin")
    assert b.blocked("93.184.216.5", "admin") and not b.blocked("93.184.216.6", "admin")
