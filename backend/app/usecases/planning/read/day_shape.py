"""一日の形（件数・お昼の位置・ペース）の言葉を操作に読む"""

from __future__ import annotations

import re
import unicodedata

from app.catalog.activity_store import PlanningData
from app.schemas.plan import PlanState
from app.usecases.answers.caveats import EN_PLACE_ALIASES
from app.usecases.planning.core.travel import travel_minutes
from app.usecases.planning.read.matching import mention_terms, place_aliases
from app.usecases.planning.read.preference_mentions import INTEREST_WORDS
from app.usecases.planning.read.request_kind import is_question


def day_shape_request(text: str) -> bool:
    return bool(day_shape_actions(text))


_DECLINED_CLAUSE = re.compile(r"たくな|たくあり|好きじゃ|好きでは|苦手|嫌い|嫌だ")


def day_shape_actions(
    text: str, data: PlanningData | None = None, state: PlanState | None = None, current_slots: dict | None = None
) -> list[tuple[str, str | int | bool | list[str] | None]]:
    """発話から一日の形の操作（種類, 値）を読む。質問や否定の発話は読まない。"""
    text = unicodedata.normalize("NFKC", text).lower()
    text = (
        "、".join(c for c in re.split(r"[、。]", text) if c and not _DECLINED_CLAUSE.search(c)) or text
    )  # 「午前中だけにして、温泉は入りたくない」：退けた節は「午前に温泉を1つ」と読まない
    if is_question(text) or re.search(
        r"しなくていい|なくていい|入れない|追加しない|増やさない|減らさない|don't|do not|\bnot\b", text
    ):
        return []
    actions = []
    period = (
        "morning" if re.search(r"午前|morning", text) else "afternoon" if re.search(r"午後|afternoon", text) else None
    )
    lunch = bool(re.search(r"お昼|昼食|lunch", text))
    # 昼の位置・近く・昼の場所の指定
    if lunch:
        if re.search(r"午前の(?:体験の)?近く|near.*morning", text):
            return [("lunch_position", "morning")]
        if re.search(r"午後の(?:体験の)?近く|near.*afternoon", text):
            return [("lunch_position", "afternoon")]
        if re.search(r"途中|中間|between|halfway|on the way", text):
            return [("lunch_position", "between")]
        if data is None:
            return [("lunch_near", None)] if re.search(r"近く|near|で|\bat\b", text) else []
        # 「〇〇の近くで」: 体験・昼の場所・場所の名前から、近くにする先を探す
        if re.search(r"近く|near", text):
            matches = []
            for alias, name in sorted(EN_PLACE_ALIASES.items(), key=lambda x: -len(x[0])):
                if re.search(r"\b" + re.escape(alias) + r"\b", text):
                    text = text.replace(alias, name)
            for a in data.activities.values():
                ja, en = mention_terms(a, data)
                en.add(a.name("en"))
                for term in ja | en:
                    if len(term) >= 2 and term.lower() in text:
                        matches.append((len(term), a.id))
            for spot in data.lunch_spots.values():
                for name in spot.name.values():
                    if name.lower() in text:
                        matches.append((len(name), spot.id))
            if matches:
                return [("lunch_near", max(matches)[1])]
            for sid, site in data.sites.items():
                if (
                    site.name.lower() in text
                    or site.display_name("en").lower() in text
                    or any(alias.lower() in text for alias in place_aliases().get(site.name, []))
                ):
                    return [("lunch_near", sid)]
        # 昼の場所の種類の語から、前後の体験に近い場所を選ぶ
        kinds = {
            "farm": r"牧場|farm",
            "michinoeki": r"道の駅|roadside station",
            "visitor_center": r"ビジターセンター|visitor cent(?:er|re)",
            "lodge": r"山荘|小屋|lodge|hut",
            "onsen": r"温泉|onsen|hot spring",
            "food_experience": r"そば|soba",
        }
        spots = [
            x
            for x in data.lunch_spots.values()
            if any(n.lower() in text for n in x.name.values()) or re.search(kinds.get(x.kind, r"(?!)"), text)
        ]
        if spots:
            rows = current_slots or {}
            before = [a for k, a in rows.items() if k.split("#")[0] == "morning" and a in data.activities]
            after = [a for k, a in rows.items() if k.split("#")[0] == "afternoon" and a in data.activities]
            sites = [data.activities[a].first_site for a in before[-1:] + after[:1]]
            named = [x for x in spots if any(n.lower() in text for n in x.name.values())]
            spots = named or spots
            spot = min(spots, key=lambda x: (sum(travel_minutes(data, x.site_id, site)[0] for site in sites), x.id))
            return [("lunch_spot", spot.id)]
        return []
    # 件数・ペースの指定
    if period and re.search(r"だけ|\bonly\b", text):
        for tag, patterns in INTEREST_WORDS.items():
            if any(re.search(p, text, re.I) for p in patterns):
                return [("period_tag", period + ":" + tag), ("count_" + period, 1)]
    if re.search(
        r"もう(?:1|一)つ|もっと入れ|詰め込|(?:add|one more|another).*?(?:stop|morning|afternoon)|one more", text
    ):
        actions.append(("count_" + (period or "total"), "+1"))
        if "詰め込" in text or "pack" in text:
            actions.append(("pace", "full"))
    elif re.search(r"もっと少なく|減らして|少なめ|fewer stops|less stops|remove.*stop", text):
        actions.append(("count_" + (period or "total"), "-1"))
        if re.search(r"ゆっくり|のんびり|relax|slow|easy", text):
            actions.append(("pace", "slow"))
    return actions
