import logging

from app.core.settings import Settings


def test_known_example_disables_admin(caplog):
    with caplog.at_level(logging.WARNING):
        settings = Settings(_env_file=None, admin_passphrase="change-me-to-a-long-random-string")
    assert not settings.admin_passphrase
    assert len(caplog.records) == 1
    assert "change-me-to-a-long-random-string" not in caplog.text


def test_custom_and_empty_passphrases_unchanged(caplog):
    for value in ("", None, "a-private-long-passphrase"):
        assert Settings(_env_file=None, admin_passphrase=value).admin_passphrase == value
    assert not caplog.records


def test_cached_settings_warn_once(monkeypatch, caplog):
    from app.core.settings import KNOWN_EXAMPLE_ADMIN_PASSPHRASE, get_settings

    monkeypatch.setenv("ADMIN_PASSPHRASE", KNOWN_EXAMPLE_ADMIN_PASSPHRASE)
    get_settings.cache_clear()
    with caplog.at_level(logging.WARNING):
        assert not get_settings().admin_passphrase
        assert not get_settings().admin_passphrase
    assert len(caplog.records) == 1
