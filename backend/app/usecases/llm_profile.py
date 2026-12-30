"""プロセス内のモデル状態と切り替え。HTTP クライアントは差し替え可能。"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime

import httpx

from app.core.errors import ChokaiError
from app.core.settings import get_settings

logger = logging.getLogger(__name__)

# 切替機の状態取得の待ち時間（秒）
STATUS_TIMEOUT_S = 3
# 切替の完了待ち（秒）。switcher 側の上限（準備待ち 840 秒＋停止・ロールバック）より長くする
SWITCH_TIMEOUT_S = 1200


class ProfileState:
    def __init__(self, client_factory=httpx.AsyncClient):
        self.active = "detailed"
        self.switching = False
        self.target = None
        self.last_switched_at = None
        self.last_error = None
        self.client_factory = client_factory
        self.task: asyncio.Task | None = None

    async def initialize(self, repos):
        saved = await repos.get_setting("llm_profile") or {}
        self.active = saved.get("active") if saved.get("active") in ("detailed", "fast") else "detailed"
        self.last_switched_at = saved.get("switched_at")
        self.switching = False
        self.target = None
        self.last_error = None
        # DB の記録より、実際に動いているコンテナを優先する（全体の compose up -d で 27B が起きた場合など）
        remote = await self.switcher_status(get_settings())
        if isinstance(remote, dict) and remote.get("active") in ("detailed", "fast"):
            self.active = remote["active"]

    async def switcher_status(self, settings):
        if not settings.model_switcher_url:
            return None
        try:
            async with self.client_factory(timeout=STATUS_TIMEOUT_S) as client:
                response = await client.get(settings.model_switcher_url.rstrip("/") + "/status")
                response.raise_for_status()
                return response.json()
        except Exception as exc:  # noqa: BLE001 - 切替機の状態取得に失敗したらエラー内容を返す
            return {"error": f"{type(exc).__name__}: {exc}"}

    async def status(self, settings):
        return {
            "active": self.active,
            "switching": self.switching,
            "target": self.target,
            "last_switched_at": self.last_switched_at,
            "last_error": self.last_error,
            "switch_enabled": bool(settings.model_switcher_url),
            "profiles": [
                {
                    "key": "detailed",
                    "model": settings.vllm_model,
                    "display_name": settings.model_display_name(settings.vllm_model),
                },
                {
                    "key": "fast",
                    "model": settings.vllm_fast_model,
                    "display_name": settings.model_display_name(settings.vllm_fast_model),
                },
            ],
            "switcher": await self.switcher_status(settings),
        }

    async def start(self, repos, settings, user_id: int, target: str) -> bool:
        if not settings.model_switcher_url:
            raise ProfileConflict("モデル切り替えが設定されていません")
        if self.switching:
            raise ProfileConflict("モデルを切り替え中です")
        if self.active == target:
            return False
        # await の前に予約し、同時の要求を拒否する。
        self.switching, self.target = True, target
        original = self.active
        try:
            await repos.add_event(user_id, None, "model_changed", {"from": original, "to": target, "status": "started"})
        # 記録の失敗でも取り消しでも「切り替え中」の予約を戻すため、広く捕まえて再送出する
        except BaseException:
            self.switching, self.target = False, None
            raise
        self.task = asyncio.create_task(self._switch(repos, settings, user_id, original, target))
        return True

    async def _switch(self, repos, settings, user_id, original, target):
        started = time.monotonic()
        status, error = "failed", None
        try:
            async with self.client_factory(timeout=SWITCH_TIMEOUT_S) as client:
                response = await client.post(
                    settings.model_switcher_url.rstrip("/") + "/switch", json={"target": target}
                )
                if response.status_code != 200 or response.json().get("ok") is not True:
                    raise RuntimeError(f"切り替えに失敗しました (HTTP {response.status_code})")
            self.active = target
            switched_at = datetime.now(UTC).isoformat()
            await repos.set_setting("llm_profile", {"active": target, "switched_at": switched_at})
            self.last_switched_at, self.last_error = switched_at, None
            status = "done"
        except Exception as exc:  # noqa: BLE001 - 切替の失敗は元のモデルへ戻してエラーを記録する
            self.active = original
            error = f"{type(exc).__name__}: {exc}"[:500]
            self.last_error = error
            remote = await self.switcher_status(settings)
            if isinstance(remote, dict) and remote.get("active") in ("fast", "detailed"):
                self.active = remote["active"]
        finally:
            self.switching, self.target = False, None
            try:
                await repos.add_event(
                    user_id,
                    None,
                    "model_changed",
                    {
                        "from": original,
                        "to": target,
                        "status": status,
                        "elapsed_s": time.monotonic() - started,
                        "error": error,
                    },
                )
            except Exception:
                logger.exception("モデル切り替えの完了イベントを保存できませんでした")


class ProfileConflict(ChokaiError):
    pass


state = ProfileState()


def active_profile(settings=None) -> tuple[str, str, str]:
    settings = settings or get_settings()
    if state.active == "fast":
        return "fast", settings.vllm_fast_base_url, settings.vllm_fast_model
    return "detailed", settings.vllm_base_url, settings.vllm_model


def message_meta() -> dict:
    key, _, model = active_profile()
    return {"llm_profile": key, "llm_model": model}


def model_options(settings=None) -> list[dict]:
    """composer に出すモデルの選択肢（くわしい・はやい）。表示名は設定のモデル名から引く。"""
    settings = settings or get_settings()
    return [
        {
            "id": "detailed",
            "display_name": settings.model_display_name(settings.vllm_model),
            "label_ja": "くわしい",
            "label_en": "Detailed",
            "description_ja": "説明がていねいで正確。返事は少しゆっくり",
            "description_en": "thorough and accurate, slower replies",
        },
        {
            "id": "fast",
            "display_name": settings.model_display_name(settings.vllm_fast_model),
            "label_ja": "はやい",
            "label_en": "Fast",
            "description_ja": "返事が速い軽いモデル",
            "description_en": "lightweight, quick replies",
        },
    ]
