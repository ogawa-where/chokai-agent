def test_database_url_default_and_env(monkeypatch):
    from app.core.settings import Settings
    assert Settings().database_url.startswith("postgresql+asyncpg://")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@h:1/d")
    assert Settings().database_url == "postgresql+asyncpg://u:p@h:1/d"
