"""夏のプランの状態（fixtures/summer_state.json）を読む補助。"""


def _summer_state():
    import json
    from pathlib import Path

    from app.schemas.plan import PlanState

    return PlanState.model_validate(
        json.loads((Path(__file__).parents[1] / "fixtures" / "summer_state.json").read_text())
    )
