"""test_free_text_intake.py と、それを読む試験が共有する部品。"""

from datetime import date, datetime

from app.usecases.planning.core.dates import JST

DAY = date(2026, 10, 31)


NOW = datetime(2026, 10, 30, 8, tzinfo=JST)
