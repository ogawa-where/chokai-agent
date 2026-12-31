"""照合の根拠（TurnSources）の組み立てと、問いの対象の場所（県・施設）の判定、場所の書かれていない問いの指示。"""

from __future__ import annotations

import asyncio
import logging
import unicodedata
from collections.abc import Sequence
from typing import Any

from app.catalog.activity_store import get_planning_data
from app.core.settings import Settings
from app.usecases.answer_check import (
    PREF_TOWNS,
    RegionScope,
    TurnSources,
    fact_name_groups,
)
from app.usecases.answers.facility_questions import (
    PlacelessHint,
    associated_place,
    placeless_hint,
    site_terms,
    topic_of,
)
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.text import nfkc

logger = logging.getLogger(__name__)


async def placeless_hint_for_turn(turn: PlanTurn, messages: Sequence[Any], settings: Settings) -> PlacelessHint | None:
    """場所の書かれていない設備・きまりの問いなら指示を作る（表示中のプランがあればその場所）。

    表示中のプランは保存済み snapshot の payload。組み直さないので気象も取りに行かない。
    """
    texts = [m["content"] if isinstance(m, dict) else m.content for m in messages]
    try:
        payload = turn.plan_payload if topic_of(turn.user_text) is not None else None
        return placeless_hint(turn.user_text, texts[:-1], payload=payload, settings=settings)
    except asyncio.CancelledError:
        raise
    except Exception:  # 指示が作れなくても会話は続ける
        logger.exception("placeless: 指示を作れなかった")
        return None


# 問いの対象の場所（地域の取り違えの照合・「無い」の裏取りの絞り込み）
# 県をまたぐ場所（山頂・ブルーライン）は県を決めない
_CROSS_PREF_ZONES = {"summit"}


_CROSS_PREF_NAMES = ("ブルーライン",)


_BARE_PREF_WORDS = {"秋田", "山形"}  # 「秋田駅」「山形新幹線」のように場所の県を表さないことが多い


def _site_term_map(data) -> list[tuple[Any, set[str]]]:
    groups = fact_name_groups(data)
    return [(site, site_terms(site.name, groups)) for site in data.sites.values()]


def subject_sites(user_text: str, data, settings: Settings | None = None) -> list[Any]:
    """発話が名指しした場所（data.sites）。名前が無ければ、ほぼ1か所の話にしか出ない語の場所（associated_place）。"""
    t = nfkc(user_text)
    found = [site for site, terms in _site_term_map(data) if any(term in t for term in terms)]
    if found:
        return found
    try:
        short = associated_place(user_text, data, settings=settings)
    except Exception:  # 見つからなければ場所なし
        logger.exception("subject_sites: associated_place に失敗した")
        short = None
    if not short:
        return []
    return [site for site in data.sites.values() if short in unicodedata.normalize("NFKC", site.name)][:1]


def region_scope(user_text: str, data, settings: Settings | None = None) -> RegionScope | None:
    """問いの対象の場所の県（1つに決まるときだけ）。山頂など県をまたぐ場所・2県にまたがる問いは None。"""
    t = nfkc(user_text)
    prefs: set[str] = {p for p in PREF_TOWNS if f"{p}側" in t}
    for pref, towns in PREF_TOWNS.items():
        if any(w in t for w in towns if w not in _BARE_PREF_WORDS):
            prefs.add(pref)
    for site in subject_sites(user_text, data, settings):
        if site.zone in _CROSS_PREF_ZONES or any(n in site.name for n in _CROSS_PREF_NAMES):
            return None
        prefs.add(site.prefecture)
    if len(prefs) != 1:
        return None
    (pref,) = prefs
    towns = {w for ws in PREF_TOWNS.values() for w in ws}
    others = sorted(
        {
            term
            for site, terms in _site_term_map(data)
            if site.prefecture != pref
            for term in terms
            if term not in towns and len(term) >= 2
        }
    )
    return RegionScope(prefecture=pref, other_places=tuple(others))


def foothill_stop_level(data) -> int | None:
    """山麓を含む全プログラムが中止になる噴火警戒レベル（gate_rules の GATE-VOL のうち zones=all）。"""
    levels = []
    for rule in getattr(data, "rules", {}).values():
        params = rule.params or {}
        if (
            rule.family == "GATE-VOL"
            and params.get("min_level")
            and (params.get("zones") == "all" or "foothill" in (params.get("zones") or []))
        ):
            levels.append(int(params["min_level"]))
    return min(levels) if levels else None


def _history_text(messages: Sequence[Any]) -> str:
    """最新の発話より前の会話（施設名の照合先。前のターンで根拠つきで出た名前を使ってよい）。"""
    texts = [m["content"] if isinstance(m, dict) else m.content for m in messages]
    return "\n".join(texts[:-1])


def turn_sources(tool_texts: list[str], user_text: str, messages: Sequence[Any], settings: Settings) -> TurnSources:
    data = get_planning_data(settings)
    try:
        region = region_scope(user_text, data, settings)
    except Exception:  # 県が決められなくても照合は続ける
        logger.exception("region_scope に失敗した")
        region = None
    return TurnSources(
        tool_texts=tool_texts,
        user_text=user_text,
        history_text=_history_text(messages),
        region=region,
        foothill_stop_level=foothill_stop_level(data),
    )
