"""gate_rules.json に無い、計画の仕組みから出る注意の定型文（形は同じ。LLM は言い換えない）

文は app/usecases/i18n.py の rule.<id>.* にあり、英語は text_en に入れる。
"""

from __future__ import annotations

from app.catalog.activity_store import Rule
from app.usecases.i18n import T as I18N
from app.usecases.i18n import t


def _r(id_: str, stage: int, level: str, link: str | None = None) -> Rule:
    why_key = f"rule.{id_}.why"
    why = t(why_key) if why_key in I18N else ""
    text_en = {
        "what": t(f"rule.{id_}.what", "en"),
        "do": t(f"rule.{id_}.do", "en"),
        "why": t(why_key, "en") if why else "",
    }
    return Rule(
        id=id_,
        family="PLAN",
        stage=stage,
        action="BLOCK" if level == "stop" else "WARN",
        level=level,
        evaluator=None,
        params={},
        months=None,
        what=t(f"rule.{id_}.what"),
        do=t(f"rule.{id_}.do"),
        why=why,
        check_link_id=link,
        text_en=text_en,
    )


T: dict[str, Rule] = {
    r.id: r
    for r in (
        # 候補の抽出
        _r("PLAN-STAY", 0, "stop"),
        _r("PLAN-EXPIRED", 0, "stop"),
        # 期間
        _r("PLAN-SEASON", 6, "stop"),
        _r("PLAN-SEASON-UNKNOWN", 6, "stop"),
        _r("PLAN-SEASON-EDGE", 6, "check"),
        _r("PLAN-SEASON-TYPICAL", 6, "check"),
        # 営業日・営業時間
        _r("PLAN-HOURS-CLOSED", 6, "stop"),
        _r("PLAN-HOURS-TIME", 6, "stop"),
        _r("PLAN-DAYLIGHT-START", 6, "stop"),
        _r("PLAN-HOURS-UNPARSED", 6, "check"),
        # 予約
        _r("PLAN-BOOKING", 7, "check"),
        # 参加者・体力・車なし
        _r("PLAN-EFFORT", 8, "stop"),
        _r("PLAN-STEEP", 8, "stop"),
        _r("PLAN-L5", 8, "stop"),
        _r("PLAN-PETS", 8, "stop"),
        _r("PLAN-WHEELCHAIR-UNKNOWN", 8, "stop"),
        _r("PLAN-WHEELCHAIR-PARTIAL", 8, "caution"),
        _r("PLAN-NOCAR", 8, "stop"),
        _r("PLAN-ACCESS", 8, "check"),
        _r("PLAN-ACCESS-DAYS", 8, "check"),
        _r("PLAN-TAXI", 8, "check"),
        # 航路（飛島）
        _r("PLAN-FERRY-UNCONFIRMED", 5, "stop", link="tobishima_ferry"),
        # 天気（雨の日）
        _r("PLAN-RAIN-MODE", 4, "stop"),
        _r("PLAN-RAIN", 4, "caution"),
        # 外部データの取得失敗（「不明」は安全側に倒すが、除外まではしない）
        _r("PLAN-VOL-UNKNOWN", 3, "check", link="jma_volcano_chokai"),
        _r("PLAN-WX-UNKNOWN", 4, "check", link="jma_warning"),
        _r("PLAN-BEAR-STALE", 4, "check", link="kumadas"),
        # 当日に確かめること
        _r("DAY-CHECK-BEAR", 4, "check", link="kumadas"),
        _r("DAY-CHECK-ROAD", 5, "check"),
        _r("DAY-CHECK-FERRY", 5, "check", link="tobishima_ferry"),
        _r("DAY-CHECK-FORECAST", 4, "check"),
    )
}

# 注記（日本語。英語は render が t(key, lang) で選ぶ）
NOTE_WINTER_ROAD = t("note.winter_road")
TOZAN_NOTE = t("note.tozan")
