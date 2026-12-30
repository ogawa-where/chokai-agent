"""apply_args の各段が共有する文脈（ApplyContext）とロガー。"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date as Date
from typing import Any

from app.catalog.activity_store import PlanningData
from app.schemas.plan import PlanAction, PlanState
from app.usecases.planning.apply.preferences import ActionError, apply_action
from app.usecases.planning.core.plan_context import tag_label
from app.usecases.planning.core.turn_args import Applied, PlanDayArgs

logger = logging.getLogger("app.usecases.plan_day")


@dataclass
class ApplyContext:
    """apply_args の段のあいだで受け渡す値。args・state は段ごとに作り替える。"""

    args: PlanDayArgs
    state: PlanState
    user_text: str
    today: Date
    data: PlanningData
    now_minutes: int | None
    date_from_text: bool
    time_from_text: bool
    lang: str
    shown_status: str | None
    shown_activity_names: tuple[str, ...]
    explicit_values: bool
    current_slots: dict | None
    values_card: bool
    origin_answer: bool
    out: Applied = field(init=False)
    preference_text: str = field(init=False)
    d: Date | None = field(init=False)
    choices: list = field(init=False)
    time_resolved: bool = field(init=False)
    applied_tags: list[str] = field(init=False)

    def lab(self, tag: str) -> str:
        return tag_label(self.data, tag, self.lang)

    def act(self, key: str, value: Any) -> bool:
        """条件を1つ当てる。拒まれた値（ActionError）は dropped に入れて False を返す。"""
        before = self.out.state.model_copy(deep=True)
        try:
            res = apply_action(
                self.out.state,
                PlanAction(kind="set_condition", key=key, value=value),
                today=self.today,
                data=self.data,
                current_area=None,
                current_slots={},
                lang=self.lang,
            )
        except ActionError as e:
            self.out.dropped.append(f"{key}:{e}")
            return False
        old = getattr(before.conditions, key).value
        self.out.state = res.state
        if str(old) != str(value) and res.change_note:
            self.out.notes.append(res.change_note)
        return True
