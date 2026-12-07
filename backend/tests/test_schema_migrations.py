"""models.py と移行（alembic/versions）の食い違いを DB なしで見つける。

PostgreSQL に流す検査は tests/test_repos_pg.py（DATABASE_URL_TEST があるとき）。ここは
`alembic upgrade head --sql` のオフライン出力と、モデルの制約の名前・条件の照合だけを行う。
"""
from __future__ import annotations

import importlib.util
import re
import typing
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint

from app.crud.models import Base
from app.crud.repos import Role

BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "alembic" / "versions"


def _migration(name: str):
    spec = importlib.util.spec_from_file_location(name, VERSIONS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _model_checks() -> dict[str, tuple[str, str]]:
    found = {}
    for table in Base.metadata.sorted_tables:
        for c in table.constraints:
            if isinstance(c, CheckConstraint):
                assert c.name is not None
                found[str(c.name)] = (table.name, str(c.sqltext))
    return found


def test_migration_history_is_linear_and_numbered():
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    assert len(script.get_heads()) == 1
    revisions = [r.revision for r in script.walk_revisions()][::-1]
    assert revisions == [f"{i:04d}" for i in range(1, len(revisions) + 1)]


def test_model_check_constraints_match_migration_0005():
    expected = {name: (table, cond) for table, name, cond in _migration("0005_check_constraints").CHECKS}
    assert _model_checks() == expected


def test_validate_migration_covers_the_same_checks_as_0005():
    added = {(t, n, c) for t, n, c in _migration("0005_check_constraints").CHECKS}
    validated = {(t, n, c) for t, n, c in _migration("0006_validate_checks").VALIDATED}
    assert validated == added


def test_users_role_check_matches_role_type():
    values = set(typing.get_args(Role))
    table, cond = _model_checks()["ck_users_role_valid"]
    assert table == "users"
    assert set(re.findall(r"'([^']+)'", cond)) == values


def test_every_constraint_and_index_in_models_has_a_name():
    for table in Base.metadata.sorted_tables:
        for c in table.constraints:
            assert c.name is not None, (table.name, c)
        for i in table.indexes:
            assert i.name is not None, (table.name, i)


def test_client_turn_indexes_in_models_match_migration_0007():
    text = (VERSIONS / "0007_client_turn_indexes.py").read_text(encoding="utf-8")
    names = {i.name for t in Base.metadata.sorted_tables for i in t.indexes}
    for name in ("uq_messages_client_turn", "ix_messages_client_turn"):
        assert name in names
        assert f'"{name}"' in text
