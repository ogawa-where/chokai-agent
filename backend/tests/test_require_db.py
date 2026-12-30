import pytest

from tests import conftest


@pytest.mark.parametrize("reason", ["DATABASE_URL_TEST が未設定", "接続できない"])
@pytest.mark.parametrize("required", [False, True])
def test_db_collection_mode(monkeypatch, reason, required):
    monkeypatch.setenv("REQUIRE_DB", "1" if required else "0")
    monkeypatch.setattr(conftest, "_db_skip_reason", lambda: reason)

    class Item:
        markers = []

        def get_closest_marker(self, name):
            return True

        def add_marker(self, marker):
            self.markers.append(marker)

    item = Item()
    if required:
        with pytest.raises(pytest.UsageError, match=reason):
            conftest.pytest_collection_modifyitems(None, [item])
    else:
        conftest.pytest_collection_modifyitems(None, [item])
        assert item.markers
