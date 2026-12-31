"""test_previous_plan_reuse.py と、それを読む試験が共有する部品。"""

from datetime import date, datetime

from app.usecases.planning.core.dates import JST

NOW = datetime(2026, 10, 17, 8, tzinfo=JST)


DAY = date(2026, 10, 18)
