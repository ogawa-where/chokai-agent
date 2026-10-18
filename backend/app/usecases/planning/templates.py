"""コードが持つ定型文（gate_rules.json に無い、計画の仕組みから出る文）。

gate_rules.json は12編3章・11編6章の規則の表。ここにあるのは、期間の境目・営業日・車なし・
体力・外部データの取得失敗など、計画エンジンの判定そのものの説明で、規則の表には無いもの。
形は gate_rules.json と同じ（what・do・why・確認先）。LLM は言い換えない（21編 §4.2）。
文は ja/en の辞書（app/usecases/i18n.py の rule.<id>.*）にあり、英語は text_en（render.rule_text が選ぶ）。
"""
from __future__ import annotations

from app.crud.activity_store import Rule
from app.usecases.i18n import T as I18N
from app.usecases.i18n import t


def _r(id_: str, stage: int, level: str, link: str | None = None) -> Rule:
    why_key = f"rule.{id_}.why"
    why = t(why_key) if why_key in I18N else ""
    text_en = {"what": t(f"rule.{id_}.what", "en"), "do": t(f"rule.{id_}.do", "en"),
               "why": t(why_key, "en") if why else ""}
    return Rule(
        id=id_, family="PLAN", stage=stage, action="BLOCK" if level == "stop" else "WARN", level=level,
        evaluator=None, params={}, months=None, what=t(f"rule.{id_}.what"), do=t(f"rule.{id_}.do"), why=why,
        check_link_id=link, text_en=text_en,
    )


T: dict[str, Rule] = {r.id: r for r in (
    # --- 候補の抽出（§3.2 #3） ---
    _r("PLAN-STAY", 0, "stop"),
    _r("PLAN-EXPIRED", 0, "stop"),
    # --- ⑥ 期間（§4.4） ---
    _r("PLAN-SEASON", 6, "stop"),
    _r("PLAN-SEASON-UNKNOWN", 6, "stop"),
    _r("PLAN-SEASON-EDGE", 6, "check"),
    _r("PLAN-SEASON-TYPICAL", 6, "check"),
    # --- ⑥ 営業日・営業時間（P7） ---
    _r("PLAN-HOURS-CLOSED", 6, "stop"),
    _r("PLAN-HOURS-TIME", 6, "stop"),
    _r("PLAN-HOURS-UNPARSED", 6, "check"),
    # --- ⑦ 予約 ---
    _r("PLAN-BOOKING", 7, "check"),
    # --- ⑧ 参加者・体力・車なし ---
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
    # --- ⑤ 航路（飛島。ライブ試験後の修正 §13.5） ---
    _r("PLAN-FERRY-UNCONFIRMED", 5, "stop", link="tobishima_ferry"),
    # --- ④ 天気（雨の日版：§5.3） ---
    _r("PLAN-RAIN-MODE", 4, "stop"),
    _r("PLAN-RAIN", 4, "caution"),
    # --- 外部データの取得失敗（§4.3「不明」は安全側に。除外まではしない） ---
    _r("PLAN-VOL-UNKNOWN", 3, "check", link="jma_volcano_chokai"),
    _r("PLAN-WX-UNKNOWN", 4, "check", link="jma_warning"),
    _r("PLAN-BEAR-STALE", 4, "check", link="kumadas"),
    # --- 当日に確かめること（day_checks） ---
    _r("DAY-CHECK-BEAR", 4, "check", link="kumadas"),
    _r("DAY-CHECK-ROAD", 5, "check"),
    _r("DAY-CHECK-FERRY", 5, "check", link="tobishima_ferry"),
    _r("DAY-CHECK-FORECAST", 4, "check"),
)}

# 注記（日本語。英語は render が t(key, lang) で選ぶ）
NOTE_NO_TRAVEL = t("note.no_travel")
NOTE_MAP = t("note.map")
NOTE_WINTER_ROAD = t("note.winter_road")
TOZAN_NOTE = t("note.tozan")
