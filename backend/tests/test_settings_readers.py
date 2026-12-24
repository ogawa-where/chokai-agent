"""Settings.extra_base_urls・model_display_name が、呼び出し側に直書きされている解析と同じ結果になることを固定する。"""
from __future__ import annotations

import pytest

from app.core.settings import Settings


def _legacy_pool_urls(raw: str) -> list[str]:
    """llm_pool.EndpointPool.urls の extras 部分（detailed のとき）。"""
    extras = raw.split(",")
    return [u.strip().rstrip("/") for u in extras if u.strip()]


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "http://qilin/v1",
        "http://qilin/v1/",
        " http://qilin/v1 , http://other:8000/v1/ ",
        "http://a/v1,,http://b/v1",
    ],
)
def test_extra_base_urls_matches_existing_parsing(raw: str) -> None:
    s = Settings(vllm_extra_base_urls=raw)
    assert s.extra_base_urls == _legacy_pool_urls(raw)
    # main.py・llm_pool の「extra があるか」の判定（.strip() の真偽）と一致する（"," だけの値は除く）
    assert bool(s.extra_base_urls) == bool(raw.strip())


def test_extra_base_urls_values() -> None:
    s = Settings(vllm_extra_base_urls=" http://a/v1/ ,http://b/v1")
    assert s.extra_base_urls == ["http://a/v1", "http://b/v1"]


def test_model_display_name_matches_dict_get() -> None:
    s = Settings(model_display_names={"m1": "Model One"})
    assert s.model_display_name("m1") == s.model_display_names.get("m1", "m1") == "Model One"
    assert s.model_display_name("unknown") == s.model_display_names.get("unknown", "unknown") == "unknown"
