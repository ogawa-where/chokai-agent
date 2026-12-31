"""snapshot_store が履歴から作るイベントの並びが、set の反復順（PYTHONHASHSEED）に左右されないこと。"""

from __future__ import annotations

from app.schemas.plan import PlanPayload, PlanState
from app.usecases.records.snapshot_store import _intake_events


def test_start_time_past_events_follow_the_order_they_were_asked():
    asked = [f"start_past:{m}" for m in (900, 540, 720, 600, 480, 660, 1020, 780)]
    payload = PlanPayload(status="need_question", plan_state=PlanState(asked=asked))
    events = [e for e in _intake_events(payload, None, "chat", None, 0, None) if e[0] == "start_time_past_asked"]
    assert [e[1]["stated"] for e in events] == [900, 540, 720, 600, 480, 660, 1020, 780]
