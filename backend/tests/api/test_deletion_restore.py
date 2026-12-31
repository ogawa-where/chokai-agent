"""論理削除の復元は本人だけ。ASGI経由で確認し、実DBやネットワークは使わない。"""

import json
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest

from app.core.startup import set_repos
from app.crud.repos_memory import MemoryRepos
from app.main import create_app
from app.routers._deps import current_user


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["conversation", "saved"])
async def test_restore_is_owner_only_and_preserves_data(kind):
    repos = MemoryRepos()
    set_repos(repos)
    owner = await repos.create_user("owner", "本人", "ja")
    other = await repos.create_user("other", "別の人", "ja")
    conv = await repos.create_conversation(owner.id, "相談")
    await repos.add_message(conv.id, "user", "相談の文", {})
    payload = json.loads((Path(__file__).resolve().parents[3] / "frontend/test/fixtures/plan_ok.json").read_text())
    snap = await repos.add_snapshot(conv.id, payload, {}, None, "chat", None)
    saved = await repos.save_plan(owner.id, conv.id, snap.id, "登録プラン", "hash")
    row = conv if kind == "conversation" else saved
    path = f"/conversations/{row.id}" if kind == "conversation" else f"/plans/saved/{row.id}"
    get_row = repos.get_conversation if kind == "conversation" else repos.get_saved
    app = create_app()
    caller = owner

    async def user():
        return caller

    app.dependency_overrides[current_user] = user
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.delete(path)).status_code == 204
            assert (await client.get(path)).status_code == 404
            assert (await client.patch(path, json={"title": "変更"})).status_code == 404
            caller = other
            assert (await client.patch(path, json={"restore": True})).status_code == 404
            assert (await get_row(row.id)).deleted_at is not None
            caller = owner
            assert (await client.patch(path, json={"restore": True})).status_code == 204
            assert asdict(await get_row(row.id)) == asdict(row)
            assert (await client.get(path)).status_code == 200
            assert (await client.patch(path, json={"restore": True})).status_code == 204
            if kind == "saved":
                assert (await client.delete(path)).status_code == 204
                replacement = await repos.save_plan(owner.id, conv.id, snap.id, "再登録", "hash")
                assert (await client.patch(path, json={"restore": True})).status_code == 409
                assert (await repos.get_saved(saved.id)).deleted_at is not None
                assert (await repos.get_saved(replacement.id)).deleted_at is None
    finally:
        set_repos(None)
