"""入力の上限・形式の共通定数（schemas 層。app.* を import しない）。"""

from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator

INT64_MAX = 2**63 - 1  # DB の bigint の上限。id の le に使う
UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"


def ensure_utf8(value: str) -> str:
    """UTF-8 にできない文字（サロゲート単体）と NUL（U+0000。PostgreSQL の text が持てない）を拒否する。DB・応答に載せるときに落ちるため、入口で 422 にする。"""
    if "\x00" in value:
        raise ValueError("NUL is not allowed")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("lone surrogate is not allowed") from exc
    return value


Utf8Str = Annotated[str, AfterValidator(ensure_utf8)]
"""UTF-8 にできる文字列（サロゲート単体を含まない）。リクエストの自由な文字列の型に使う。"""
