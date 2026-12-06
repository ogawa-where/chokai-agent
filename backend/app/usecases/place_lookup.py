"""出発点・行き先の場所検索（GET /route/places）。圏外の地名ならその旨を、それ以外は候補を返す。"""
from __future__ import annotations

from app.usecases.places import search_places
from app.usecases.planning.out_of_area import known_place


def lookup_places(q: str, limit: int, lang: str) -> dict | list:
    """known_place に当たれば {'out_of_area': ...}、なければ search_places の候補を返す。"""
    outside = known_place(q)
    if outside:
        return {'out_of_area': outside}
    return search_places(q, limit, lang)
