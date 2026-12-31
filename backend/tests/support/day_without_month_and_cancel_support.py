"""test_day_without_month_and_cancel.py と、それを読む試験が共有する部品。"""


def _summer_state():
    import json
    from pathlib import Path

    from app.schemas.plan import PlanState

    return PlanState.model_validate(
        json.loads((Path(__file__).parents[1] / "fixtures" / "summer_state.json").read_text())
    )
