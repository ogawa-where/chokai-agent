"""登録・ログインの入出力（schemas層）。

入力は呼び名。旧クライアントの login_id も受け付ける。
"""
from __future__ import annotations

import unicodedata
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from app.schemas.limits import Utf8Str, ensure_utf8
from app.schemas.plan import InterestTag


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str = Field(min_length=1, max_length=40)
    password: Utf8Str | None = None  # 管理者の呼び名のときだけ要る合言葉（login と同じ扱い）

    @field_validator("display_name", mode="before")
    @classmethod
    def clean_name(cls, value: object) -> object:
        """空白を除き、保存できない文字は入口で拒否する。"""
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("NUL is not allowed")
            ensure_utf8(value)
            value = value.strip()
            key = " ".join(unicodedata.normalize("NFKC", value).split()).casefold()
            if not key or len(key) > 64:
                raise ValueError("Name key must contain 1–64 characters")
            return value
        return value


class RegisterResponse(BaseModel):
    role: Literal["admin", "member"] = "member"
    is_admin: bool = False
    login_id: str
    display_name: str


class LoginRequest(BaseModel):
    password: Utf8Str | None = None
    name: Utf8Str = Field(validation_alias=AliasChoices("name", "login_id"), min_length=1)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        if "\x00" in value or not value.strip():
            raise ValueError("A nonempty name without NUL is required")
        return value


class MeResponse(BaseModel):
    role: Literal["admin", "member"] = "member"
    is_admin: bool = False
    login_id: str
    display_name: str
    lang: str


class LangRequest(BaseModel):
    """PUT /auth/lang の本文。コードが書く文（プラン・注記・見出し）の言語。"""

    model_config = ConfigDict(extra="forbid")

    lang: Literal["ja", "en"]


class InterestsRequest(BaseModel):
    """PUT /auth/interests の本文。知らないタグは 422。"""

    tags: list[InterestTag]
