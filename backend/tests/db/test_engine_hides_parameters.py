"""SQL エラーの文字列に、バインドした値（発話の本文など）が入らない"""

import logging

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.crud.db import make_engine

SECRET = "秘密の発話ABC123"


def test_engine_hides_parameters():
    engine = make_engine("postgresql+asyncpg://u:p@127.0.0.1:1/x")
    assert engine.sync_engine.hide_parameters is True


@pytest.mark.db
@pytest.mark.asyncio
async def test_sql_error_text_and_log_do_not_contain_bound_values(db_url, caplog):
    engine = make_engine(db_url)
    try:
        async with engine.connect() as conn:
            with pytest.raises(DBAPIError) as caught:
                # users.role の CHECK に違反させる（値は束縛パラメータで渡す）
                await conn.execute(
                    text("insert into users (login_id, display_name, lang, role) values (:a, :b, 'ja', :c)"),
                    {"a": SECRET, "b": SECRET, "c": SECRET},
                )
        message = str(caught.value)
        assert SECRET not in message
        logging.getLogger("t").error("失敗: %s", caught.value)
        assert SECRET not in caplog.text
    finally:
        await engine.dispose()
