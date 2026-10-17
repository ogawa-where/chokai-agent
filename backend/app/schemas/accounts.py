"""登録・ログインの入出力（schemas層。docs/superpowers/specs/2026-10-17-field-experiment-design.md §3.1）。

個人情報は集めない：入力はユーザー名（重複可）とログイン ID だけ。
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=40)


class RegisterResponse(BaseModel):
    login_id: str
    display_name: str


class LoginRequest(BaseModel):
    login_id: str


class MeResponse(BaseModel):
    login_id: str
    display_name: str
    lang: str
