"""節が既存の読み取りに使われるかを調べる環境（read/unread.py の節を、apply・read の読み取りに当てる）。"""

from __future__ import annotations

import copy
import re
from datetime import date as Date

from app.usecases.planning.core.dates import (
    ambiguous_date_choices,
    find_date_phrases,
    find_period,
    parse_time_text,
    sun_times,
)
from app.usecases.planning.read.unread import EDIT_REQUEST, nfkc_strip

# 人数の言い方（「4人です」「大人5人」「3 adults」）。人数は LLM の引数と、聞き取りの途中の規則が読む
_PARTY_COUNT = re.compile(
    r"(?:\d+|[一二三四五六七八九十])\s*(?:人|名|にん)|大人\s*\d+|\b\d+\s*(?:people|adults?|persons?)\b", re.I
)


# 雨でも外を歩く、という言い方（雨の日の前提・屋外の体験の読み取りが受ける。「雨でもいいよ、外歩きたい」）
_OUTDOOR = re.compile(
    r"外(?:を|も)?歩|屋外(?:で|を|も)?(?:いい|大丈夫|歩|が)|外(?:で|でも)(?:いい|大丈夫)|\b(?:walk(?:ing)? outside|outdoors? is fine)\b",
    re.I,
)


class Reader:
    """節が既存の読み取りに使われるかを調べる環境（日付・データ・言語・表示中のプラン）。"""

    def __init__(self, data, lang: str, today: Date, shown=None, turn=None, evidence: list[str] | None = None) -> None:
        self.data, self.lang, self.today, self.shown, self.turn = data, lang, today, shown, turn
        self.evidence = [nfkc_strip(e).casefold() for e in (evidence or []) if e and nfkc_strip(e)]

    def claimed(self, clause: str) -> bool:
        """節のどこかを、既存の読み取りのどれかが読めるか。"""
        from app.usecases.planning.apply.condition_phrases import phrase_matches, read_conditions
        from app.usecases.planning.apply.intake_answer import remarks, topic
        from app.usecases.planning.apply.stay import parse_stay
        from app.usecases.planning.core.origin import explicit_origin, resolve_place, stated_origin
        from app.usecases.planning.read.area_mentions import area_mentions
        from app.usecases.planning.read.condition_mentions import car_mention, companion_statement, safety_mentions
        from app.usecases.planning.read.day_shape import day_shape_actions
        from app.usecases.planning.read.edit_parse import mentioned_activities
        from app.usecases.planning.read.party_roster import friends_count, roster_total
        from app.usecases.planning.read.preference_mentions import (
            explicit_interest_mentions,
            named_effort,
            wish_interest_mentions,
        )
        from app.usecases.planning.read.request_kind import lunch_request
        from app.usecases.planning.read.value_mentions import value_mentions

        c = nfkc_strip(clause)
        folded = c.casefold()
        data, lang, today = self.data, self.lang, self.today
        if any(e in folded or (len(folded) >= 4 and folded in e) for e in self.evidence):
            return True
        # 表示中のプランがあるとき、関心・地域などの語は直しの文にも出る。
        # 読まれたかは直しの読み取りと、結果の差（run/unread_check.py）で見る
        named = self.shown is not None
        checks = [
            lambda: phrase_matches(c),
            lambda: read_conditions(c, today),
            lambda: find_date_phrases(c, today),
            lambda: ambiguous_date_choices(c, today),
            lambda: find_period(c, today),
            lambda: parse_time_text(folded, sun_times(today)),
            lambda: stated_origin(c, data, lang),
            lambda: explicit_origin(c, data, lang),
            lambda: safety_mentions(folded),
            lambda: car_mention(folded),
            lambda: companion_statement(c),
            lambda: roster_total(c),
            lambda: _PARTY_COUNT.search(folded),
            lambda: friends_count(c),
            lambda: named_effort(folded),
            lambda: lunch_request(c),
            lambda: parse_stay(c, lang),
            lambda: resolve_place(c, data, lang),
            lambda: _OUTDOOR.search(folded),
            lambda: mentioned_activities(c, data) if (not self.shown and EDIT_REQUEST.search(c)) else None,
        ]
        if not named:
            checks += [
                lambda: explicit_interest_mentions(c, lang),
                lambda: wish_interest_mentions(c, lang),
                lambda: any(value_mentions(c, lang)),
                lambda: topic(c),
                lambda: day_shape_actions(c, data, None, None),
                lambda: area_mentions(c, data),
                lambda: remarks(c),
            ]
        for check in checks:
            try:
                if check():
                    return True
            except Exception:  # noqa: BLE001 - 読み取りの失敗は「読めた」とは数えない（言わない側に倒す）
                continue
        return self._edit_claims(c)

    def edit_ops(self, c: str) -> list:
        """表示中のプランへの直しとして、その節から読める操作（読めなければ空）。"""
        if self.shown is None or self.turn is None:
            return []
        from app.usecases.planning.read.edit_request import ops_from_text

        probe = copy.copy(self.turn)
        probe.payloads = []
        probe.plan_payload = self.shown
        probe.user_text = c
        try:
            return list(ops_from_text(c, probe))
        except Exception:  # noqa: BLE001 - 直しの読み取りの失敗は「読めなかった」
            return []

    def _edit_claims(self, c: str) -> bool:
        """表示中のプランがあるとき、直しの読み取り（操作・お昼）が読めるか。"""
        if self.shown is None or self.turn is None:
            return False
        from app.usecases.planning.read.edit_request import lunch_phrase_ops, ops_from_text

        probe = copy.copy(self.turn)
        probe.payloads = []
        probe.plan_payload = self.shown
        probe.user_text = c
        try:
            return bool(ops_from_text(c, probe) or lunch_phrase_ops(c.casefold(), self.shown, self.data))
        except Exception:  # noqa: BLE001 - 直しの読み取りの失敗は「読めた」とは数えない
            return False
