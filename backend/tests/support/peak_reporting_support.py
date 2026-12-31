"""test_peak_reporting.py と、それを読む試験が共有する部品。"""

from datetime import date

from tests.support.planning_fakes import state

DAY = date(2026, 10, 30)


def ready(peak=True):
    st = state(DAY, start_time=540, party_size=1, youngest="none", has_car=True, effort="normal")
    st.chosen_values = ["move", "unique"]
    st.peak_first = peak
    return st
