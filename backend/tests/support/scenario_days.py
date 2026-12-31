"""前回と同じ日・自由記述の聞き取りのテストで使う日付（DAY・NOW は clock.py の値とは別の日）。"""

from datetime import date, datetime

from app.usecases.planning.core.dates import JST

# 自由記述の聞き取りで、10/30 に翌日を訪問日として話す
DAY = date(2026, 10, 31)

# 前回と同じプランを使う日の 1 日前の朝（訪問日は clock.DAY）
NOW = datetime(2026, 10, 17, 8, tzinfo=JST)
