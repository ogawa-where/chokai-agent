"""テストの基準の日付と現在時刻。値が同じ定数をテストごとに定義しないため、ここに 1 回だけ置く。"""

from datetime import date, datetime

from app.usecases.planning.core.dates import JST

# 10/18 の日曜を訪問日にするテスト
DAY = date(2026, 10, 18)
OCT18 = DAY
T_DAY = DAY

# 現在時刻 10/30 8:00（翌 10/31 を訪問日にするテスト）
NOW = datetime(2026, 10, 30, 8, tzinfo=JST)

# 10/12 10:00（英語の注意書きのテスト）
OCT = datetime(2026, 10, 12, 10, 0, tzinfo=JST)

# 12/18（その日を今日として、先の日を訪問日にするテスト）
TODAY = date(2026, 12, 18)
