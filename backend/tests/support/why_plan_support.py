"""test_why_plan.py と、それを読む試験が共有する部品。"""

from app.schemas.plan import PlanPayload


def shown(en=False):
    return PlanPayload.model_validate(
        dict(
            status="ok",
            plan_state=dict(
                chosen_values=["learn"],
                conditions=dict(party_size=dict(value=3), start_time=dict(value=540), end_time=dict(value=1020)),
            ),
            slots=[
                dict(
                    slot="morning",
                    no=1,
                    span=1,
                    start="09:00",
                    end="10:00",
                    kind="activity",
                    title="Salmon viewing" if en else "サケの遡上・採捕見学",
                    activity_id="salmon",
                    value_tags=dict(learn=2),
                    experience="Watch salmon." if en else "サケを見学します。",
                    reason=dict(
                        code="season", text="At its seasonal peak." if en else "今が見ごろなので（サケの遡上）"
                    ),
                ),
                dict(
                    slot="afternoon",
                    no=2,
                    span=1,
                    start="13:00",
                    end="14:00",
                    kind="activity",
                    title="旧青山本邸の見学",
                    activity_id="house",
                ),
            ],
            decisions=[dict(key="placed", text="昼食は12:00に置きました。")],
        )
    )
