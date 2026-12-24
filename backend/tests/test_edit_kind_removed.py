"""種類で外したあと、空いた時間に同じ種類の別の体験を自動で足さない（プランの編集に残っていた粗 1）。"""
from datetime import date

import pytest
from edit5_support import acts, run, shown_plan

from app.usecases.planning.run import plan_edit

# --- 1. 種類で外したあと、同じ種類を自動で足さない -----------------------------------------------

def test_removing_a_kind_does_not_let_the_rebuild_add_another_of_that_kind(monkeypatch):
    seen = []
    real = plan_edit.engine.plan

    def spy(st, *a, **k):
        seen.append({d.id for d in st.dismissed})
        return real(st, *a, **k)
    monkeypatch.setattr(plan_edit.engine, 'plan', spy)
    _, result, _ = run('温泉を外して鮭に関するものを入れて', 'ja')
    assert {'ACT-1001', 'ACT-1002', 'ACT-1013'} <= seen[0]  # 組み直しでは、同じ種類の別の体験を除く
    assert [d.id for d in result.plan_state.dismissed] == ['ACT-1001']  # 「外した体験」には外した1件だけ


@pytest.mark.parametrize('text,lang', [('温泉を外して鮭に関するものを入れて', 'ja'), ('温泉を外して水に関するものを入れて', 'ja'),
                                       ('温泉を外してもう1つ入れて', 'ja'), ('remove the hot spring and add something about salmon', 'en')])
def test_free_time_after_removing_a_kind_is_not_filled_with_the_same_kind(text, lang):
    """10時発の日に、あぽん西浜（午前）を外して入れると、組み直しが眺海の湯（別の温泉）を足していた（ランダム探索 2026-12-17）。"""
    shown, weather = shown_plan(lang, include={'ACT-1001': 'morning'}, day=date(2026, 11, 7), start=600)
    _, result, _ = run(text, lang, shown, weather)
    assert not {'ACT-1001', 'ACT-1002', 'ACT-1013'} & set(acts(result))


def test_a_kind_named_in_the_wish_is_not_excluded(monkeypatch):
    seen = []
    real = plan_edit.engine.plan
    monkeypatch.setattr(plan_edit.engine, 'plan', lambda st, *a, **k: (seen.append({d.id for d in st.dismissed}), real(st, *a, **k))[1])
    run('温泉を外して別の温泉を入れて', 'ja')
    assert seen and 'ACT-1002' not in seen[0]
    seen.clear()
    run('温泉を外して', 'ja')
    assert 'ACT-1002' not in seen[0]
