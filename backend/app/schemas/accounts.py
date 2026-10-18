"""登録・ログインの入出力（schemas層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。

個人情報は集めない：入力はユーザー名（重複可）とログイン ID だけ。
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class RegisterRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=40)

    @field_validator("display_name", mode="before")
    @classmethod
    def clean_name(cls, value):
        """空白を除き、保存できない文字は入口で拒否する。"""
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("NUL is not allowed")
            return value.strip()
        return value


class RegisterResponse(BaseModel):
    login_id: str
    display_name: str


class LoginRequest(BaseModel):
    login_id: str

    @field_validator("login_id", mode="before")
    @classmethod
    def clean_login_id(cls, value):
        """手入力の空白・小文字を正規化する。"""
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("NUL is not allowed")
            return value.strip().upper()
        return value


class MeResponse(BaseModel):
    login_id: str
    display_name: str
    lang: str


class LangRequest(BaseModel):
    """PUT /auth/lang の本文。コードが書く文（プラン・注記・見出し）の言語（設計書 2026-10-17 §7）。"""

    lang: Literal["ja", "en"]
