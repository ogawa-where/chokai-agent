from app.schemas.chat import AnswerReplaceEvent


def test_answer_replace_accepts_place_name_and_internal_id():
    event = AnswerReplaceEvent(text="x", reasons=["place_name", "internal_id"])

    assert event.reasons == ["place_name", "internal_id"]
