"""出発点・行き先の場所検索（GET /route/places）。圏外の地名ならその旨を、それ以外は候補を返す。

routers は app.crud を直接 import しない決まり（tests/architecture/test_layering.py）なので、places（位置データを引く）と
planning の判定をここで 1 つにまとめて routers へ渡す。
"""

from __future__ import annotations

from typing import Any

from app.usecases.geo.places import search_places
from app.usecases.planning.core.out_of_area import known_place


def lookup_places(q: str, limit: int, lang: str) -> dict[str, str] | list[dict[str, Any]]:
    """known_place に当たれば {'out_of_area': ...}、なければ search_places の候補を返す。"""
    outside = known_place(q)
    if outside:
        return {"out_of_area": outside}
    return search_places(q, limit, lang)
