"""プランを作る会話 1 ターンのテスト用の材料（発話・plan_day の呼び出し・表示中のプラン・SSE の読み取り）。"""

from __future__ import annotations

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanPayload
from app.usecases.planning.core.turn_args import PlanTurn
from app.usecases.planning.run.engine import plan
from tests.support.clock import DAY
from tests.support.planning_fakes import NOW, fair, state

MSG = "10月18日に車なしで、神社やお寺が好き"


PLAN_STEP = {
    "tool_calls": [
        {
            "name": "plan_day",
            "id": "call_p",
            "args": {
                "date_text": "10月18日",
                "has_car": {"value": False, "evidence": "車なしで"},
                "interest_changes": [
                    {"tag": "faith_history", "direction": "like", "strength": "strong", "evidence": "神社やお寺が好き"}
                ],
            },
        }
    ]
}


def turn(**kw) -> PlanTurn:
    return PlanTurn(now=NOW, weather=fair(DAY), **kw)


def shown(st) -> PlanPayload:
    """画面に表示中のプラン（保存済み snapshot の payload に当たる）"""
    return plan(st, NOW, fair(DAY), data=get_planning_data())


def _shown_turn():
    st = state(DAY)
    return st, shown(st)


def _sse(body: str) -> list[tuple[str, dict]]:
    import json

    out = []
    for block in body.strip().split("\n\n"):
        lines = block.splitlines()
        out.append((lines[0].removeprefix("event: "), json.loads(lines[1].removeprefix("data: "))))
    return out
