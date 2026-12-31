from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from app.catalog.knowledge_store import Chunk, Section
from app.routers import knowledge
from app.routers._deps import current_user


@pytest.mark.asyncio
async def test_section_requires_auth_and_matches_only_known_chunks(monkeypatch):
    from app.crud.repos_memory import MemoryRepos
    from app.routers import _deps

    monkeypatch.setattr(_deps, "get_repos", lambda: MemoryRepos())
    app = FastAPI()
    app.include_router(knowledge.router)
    chunks = [Chunk("06_水環境.md", "湧水", "丸池様", "本文", section_idx=0)]
    monkeypatch.setattr(
        knowledge,
        "get_knowledge_store",
        lambda: SimpleNamespace(chunks=chunks, sections=[Section("06_水環境.md", "湧水", "丸池様", ["本文"])]),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/knowledge/section", params={"path": "06_水環境.md", "heading": "丸池様"})
        assert response.status_code == 401

        async def authenticated():
            return SimpleNamespace(id=1)

        app.dependency_overrides[current_user] = authenticated
        for path in ("06_水環境.md", "06編 水環境"):
            response = await client.get("/knowledge/section", params={"path": path, "heading": "丸池様"})
            assert response.status_code == 200
            assert response.json() == {"path": "06_水環境.md", "heading": "湧水 > 丸池様", "text": "本文"}
        for path, heading in [("../../etc/passwd", ""), ("06_水環境.md", "存在しない見出し")]:
            response = await client.get("/knowledge/section", params={"path": path, "heading": heading})
            assert response.status_code == 404
