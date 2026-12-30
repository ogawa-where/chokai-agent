"""モデルの状態の入出力（schemas層）。利用者向け（GET /model）と管理者向け（/admin/model）で共有する。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

ProfileKey = Literal["detailed", "fast"]


class ModelOption(BaseModel):
    """入力欄に出すモデルの選択肢（くわしい・はやい）。"""

    id: ProfileKey
    display_name: str
    label_ja: str
    label_en: str
    description_ja: str
    description_en: str


class PublicModelState(BaseModel):
    """GET /model の応答。ログイン中の利用者に見せてよい項目だけ。"""

    active: ProfileKey
    switching: bool
    models: list[ModelOption]


class ModelProfile(BaseModel):
    key: ProfileKey
    model: str
    display_name: str


class AdminModelStatus(BaseModel):
    """GET /admin/model の応答。switcher は切替機の応答（未設定なら null、失敗なら {error}）。"""

    active: ProfileKey
    switching: bool
    target: ProfileKey | None
    last_switched_at: str | None
    last_error: str | None
    switch_enabled: bool
    profiles: list[ModelProfile]
    switcher: Any


class ModelSwitchResponse(BaseModel):
    """POST /admin/model の応答（切り替えを始めたら 202、もう同じなら 200）。"""

    active: ProfileKey
    switching: bool
    target: ProfileKey | None
