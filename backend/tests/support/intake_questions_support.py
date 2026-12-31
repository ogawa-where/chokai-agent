"""test_intake_questions.py と、それを読む試験が共有する部品。"""

from datetime import date

from tests.support.planning_fakes import state

DAY = date(2026, 10, 26)


def intake(day=DAY, **kwargs):
    st = state(day, **kwargs)
    st.intake = True
    st.asked = ["values"]  # 答え済みの値。これらのテストは条件の聞き取りだけを切り出す
    return st
