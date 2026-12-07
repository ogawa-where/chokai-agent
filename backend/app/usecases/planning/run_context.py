"""plan_day の1ターン分の処理（_run_plan_day）の段が共有する文脈。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.catalog.activity_store import Activity, PlanningData
from app.core.settings import Settings
from app.schemas.plan import PlanPayload, PlanState
from app.schemas.weather import WeatherContext
from app.usecases.planning.edit_parse import EditSpec
from app.usecases.planning.name_match import _kana, _mention_fold, _mention_terms
from app.usecases.planning.preference_mentions import mask_place_names
from app.usecases.planning.turn_args import Applied, PlanDayArgs, PlanTurn


@dataclass
class RunContext:
    """_run_plan_day の各段（run_plan_day・shown_plan_stages・plan_build_stages）のあいだで受け渡す値。

    段が書く値は、あとの段が読む前に必ず書かれる（段の順序は run_plan_day の _STAGES）。
    """

    args: PlanDayArgs
    turn: PlanTurn
    settings: Settings | None
    s: Settings = field(init=False)
    now: datetime = field(init=False)
    data: PlanningData = field(init=False)
    prev: PlanState = field(init=False)
    lang: str = field(init=False)
    asking: bool = field(init=False)
    shown: PlanPayload | None = field(init=False)
    selected_areas: list[str] | None = field(init=False)
    spec: EditSpec | None = field(init=False)
    other_date: bool = field(init=False)
    shown_names: list[str] = field(init=False)
    time_proposal: bool = field(init=False)
    applied: Applied = field(init=False)
    lunch_answer: bool = field(init=False)
    rain_concern: bool = field(init=False)
    request_text: str = field(init=False)
    added_tags: list[str] = field(init=False)
    answering_values: bool = field(init=False)
    first: bool = field(init=False)
    normalized: str = field(init=False)
    decision_weather: WeatherContext | None = field(init=False)
    before: PlanPayload | None = field(init=False)
    payload: PlanPayload = field(init=False)
    stable: bool = field(init=False)
    weather: WeatherContext | None = field(init=False)
    outcome: str = field(init=False)
    requests: list[tuple[str, object]] = field(init=False)

    def mentioned(self, act: Activity) -> bool:
        """発話がこの体験（名前・場所名）を名指ししているか。"""
        titles, sites = _mention_terms(act, self.data)
        # 体験名の切れ端（「から鳥海山」）や地名だけの語は体験の名指しに数えない
        terms = [term for term in titles | sites if len(mask_place_names(term.casefold()).strip(" ・から")) >= 2]
        return any(_kana(_mention_fold(term)) in _kana(_mention_fold(self.normalized)) for term in terms)

