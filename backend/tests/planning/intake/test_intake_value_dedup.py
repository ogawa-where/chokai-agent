from datetime import datetime

from app.catalog.activity_store import get_planning_data
from app.schemas.plan import PlanPayload, PlanState, Question
from app.usecases.planning.core.dates import JST
from app.usecases.planning.write.intake_cards import utterance


def test_experience_question_keeps_values_ack_once(monkeypatch):
    ack = "のんびりを大事にしますね。"
    monkeypatch.setattr("app.usecases.planning.write.intake_cards.values_ack", lambda *a, **kw: ack)
    st = PlanState()
    st.chosen_values = ["rest"]
    payload = PlanPayload(
        status="need_experience",
        plan_state=st,
        question=Question(kind="experience", key="experience", options=[], text=ack + "どれが気になりますか？"),
    )
    utterance(
        payload,
        PlanState(),
        datetime(2026, 11, 8, 12, tzinfo=JST),
        None,
        get_planning_data(),
        question_text=payload.question.text,
    )
    assert payload.question.text.count(ack) == 1
    assert "どれが気になりますか？" in payload.question.text
