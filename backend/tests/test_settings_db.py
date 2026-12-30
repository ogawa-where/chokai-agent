def test_database_url_default_and_env(monkeypatch):
    from app.core.settings import Settings

    assert Settings().database_url.startswith("postgresql+asyncpg://")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@h:1/d")
    assert Settings().database_url == "postgresql+asyncpg://u:p@h:1/d"


def test_osrm_settings_default_and_env(monkeypatch):
    from app.core.settings import Settings

    for k in ("OSRM_BASE_URL", "OSRM_TIMEOUT_S", "OSRM_ENABLED"):
        monkeypatch.delenv(k, raising=False)
    s = Settings()
    assert s.osrm_base_url == "http://localhost:5000"
    assert s.osrm_timeout_s == 5.0
    assert s.osrm_enabled is True
    monkeypatch.setenv("OSRM_BASE_URL", "http://osrm:5000")
    monkeypatch.setenv("OSRM_TIMEOUT_S", "2.5")
    monkeypatch.setenv("OSRM_ENABLED", "false")
    s = Settings()
    assert s.osrm_base_url == "http://osrm:5000"
    assert s.osrm_timeout_s == 2.5
    assert s.osrm_enabled is False
