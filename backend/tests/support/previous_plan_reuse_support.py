"""test_previous_plan_reuse.py と、それを読む試験が共有する部品。"""

from datetime import datetime

from app.usecases.planning.core.dates import JST
from tests.support.clock import DAY

NOW = datetime(2026, 10, 17, 8, tzinfo=JST)
