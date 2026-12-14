"""利用者が言った関心（滝）の体験が安全の規則で全部外れたとき、理由を言う（黙って別の体験にしない。実 LLM 確認 2026-12-14）。"""
from datetime import date

import pytest

from app.schemas.plan import Interest
from app.usecases.planning.run.engine import plan
from tests.planning_fakes import NOW, fair, state

DAY = date(2026, 12, 19)


def _solo_state(said: bool):
    st = state(DAY, party_size=1)
    st.interests['water'] = Interest(mean=1.5, n=1, status='inferred', evidence='滝を見に行きたい')
    if said:
        st.said.append('滝を見に行きたい')
    return st


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_solo_winter_wish_is_explained(lang):
    p = plan(_solo_state(True), NOW, fair(DAY), lang=lang)
    text = ' '.join(p.notes)
    assert ('滝・湧水・海は、この時期の屋外は1人で歩かず' if lang == 'ja' else 'I left out') in text


def test_wish_from_another_conversation_is_not_claimed():
    """別の会話で言った関心（said に無い）は、今回の会話の希望として「入れていません」と言わない。"""
    p = plan(_solo_state(False), NOW, fair(DAY))
    assert not any('入れていません' in n and '滝' in n for n in p.notes)


def test_reason_does_not_presuppose_the_blocked_wish():
    p = plan(_solo_state(True), NOW, fair(DAY))
    assert p.slots and all('のほかに' not in (s.reason.text if s.reason else '') for s in p.slots)
