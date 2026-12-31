"""利用者が言った関心（滝）の体験が安全の規則で全部外れたとき、理由を言う（黙って別の体験にしない）"""

from datetime import date

import pytest

from app.schemas.plan import Interest
from app.usecases.planning.run.engine import plan
from tests.support.planning_fakes import NOW, fair, state

DAY = date(2026, 12, 19)


def _solo_state(said: bool):
    st = state(DAY, party_size=1)
    st.interests["water"] = Interest(mean=1.5, n=1, status="inferred", evidence="滝を見に行きたい")
    if said:
        st.said.append("滝を見に行きたい")
    return st


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_solo_winter_wish_is_explained(lang):
    p = plan(_solo_state(True), NOW, fair(DAY), lang=lang)
    text = " ".join(p.notes)
    assert ("滝は、この時期の屋外は1人で歩かず" if lang == "ja" else "I left out waterfalls") in text


def test_wish_from_another_conversation_is_not_claimed():
    """別の会話で言った関心（said に無い）は、今回の会話の希望として「入れていません」と言わない。"""
    p = plan(_solo_state(False), NOW, fair(DAY))
    assert not any("入れていません" in n and "滝" in n for n in p.notes)


def test_reason_does_not_presuppose_the_blocked_wish():
    p = plan(_solo_state(True), NOW, fair(DAY))
    assert p.slots and all("のほかに" not in (s.reason.text if s.reason else "") for s in p.slots)


def test_note_uses_the_users_word_and_only_for_the_blocked_wish():
    st = _solo_state(True)
    st.interests["onsen"] = Interest(mean=1.5, n=1, status="inferred", evidence="温泉に入りたい")
    st.said.append("温泉に入りたい")
    p = plan(st, NOW, fair(DAY))
    wish = [n for n in p.notes if "この時期の屋外は1人で" in n]
    assert len(wish) == 1 and wish[0].startswith("滝は") and "温泉" not in wish[0]


def test_two_people_get_no_note():
    st = state(DAY, party_size=2)
    st.interests["water"] = Interest(mean=1.5, n=1, status="inferred", evidence="滝を見に行きたい")
    st.said.append("滝を見に行きたい")
    p = plan(st, NOW, fair(DAY))
    assert not any("この時期の屋外は1人で" in n for n in p.notes)


def test_winter_road_wish_is_not_told_twice():
    st = state(DAY, party_size=2)
    st.interests["mountain"] = Interest(mean=1.5, n=1, status="inferred", evidence="山に登りたい")
    st.said.append("山に登りたい")
    p = plan(st, NOW, fair(DAY))
    assert sum("冬期閉鎖" in n or "ブルーライン" in n for n in p.notes) == 1


def test_said_stays_within_the_stored_limit():
    from app.schemas.plan import PlanState
    from app.usecases.planning.read.matching import note_said

    st = PlanState()
    for i in range(30):
        phrase = f"滝を見たい{i}"
        st.interests["water"] = Interest(mean=1, n=1, status="inferred", evidence=phrase)
        note_said(st, phrase)
    assert len(st.said) == 20 and st.said[-1] == "滝を見たい29"
    PlanState.model_validate(st.model_dump(mode="json"))  # 保存した状態として読み戻せる


def test_place_name_in_the_wish_is_not_taken_for_the_word():
    """「鳥海の滝」の「海」を言った語にしない（滝を言ったのに「海は…入れていません」と言わない）"""
    st = state(DAY, party_size=1)
    st.interests["water"] = Interest(mean=1.5, n=1, status="inferred", evidence="鳥海の滝を見に行きたいです")
    st.said.append("鳥海の滝を見に行きたいです")
    notes = [n for n in plan(st, NOW, fair(DAY)).notes if "この時期の屋外は1人で" in n]
    assert len(notes) == 1 and notes[0].startswith("滝は")


def test_said_belongs_to_the_conversation_not_the_user_preferences():
    """said は会話の状態（snapshot）に置く。嗜好（別の会話にも効く）に入れない。古い snapshot（said なし）も読める。"""
    from app.usecases.records.state_merge import merge_state, split_state

    st = _solo_state(True)
    prefs, conv = split_state(st)
    assert "said" not in prefs and conv["said"] == ["滝を見に行きたい"]
    assert merge_state(conv, prefs).said == ["滝を見に行きたい"]
    assert merge_state(conv, {**prefs, "interests": {}}).said == [
        "滝を見に行きたい"
    ]  # 嗜好を替えても会話の said は残る
    older = {k: v for k, v in conv.items() if k != "said"}
    assert merge_state(older, prefs).said == []
    other = merge_state(None, prefs)  # 別の会話（snapshot なし）には持ち越さない
    assert other.said == [] and other.interests["water"].evidence == "滝を見に行きたい"


def test_said_keeps_the_users_own_punctuation():
    """根拠が句読点を落とした形（"Id love"）でも、理由文が引くのは発話の字面（"I'd love"）。"""
    from app.schemas.plan import PlanState
    from app.usecases.planning.read.matching import note_said, raw_span

    text = "I'm going alone. I'd love to see waterfalls and hot springs."
    assert raw_span("Id love to see waterfalls and hot springs", text) == "I'd love to see waterfalls and hot springs"
    st = PlanState()
    st.interests["water"] = Interest(mean=1, n=1, status="inferred", evidence="Id love to see waterfalls")
    note_said(st, text)
    assert st.said == ["I'd love to see waterfalls"] and st.interests["water"].evidence == "I'd love to see waterfalls"
