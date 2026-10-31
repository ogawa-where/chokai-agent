"""気象庁の予報・警報・火山の取得結果（docs/21_stage2_design.md §5.3）。

依存の終点。全層から参照可、この層は何も import しない（R11）。
"""
from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

WarningLevel = Literal["special", "warning", "advisory"]


class DayForecast(BaseModel):
    """1日分の予報。3日予報（区域別）があればそれを優先し、無い日は週間予報（県単位）。"""

    date: Date
    weather_code: str = Field(description="気象庁の天気コード（例: 100 晴れ、203 くもり時々雨）")
    weather_text: str
    pop: int | None = Field(default=None, description="降水確率%（3日予報の日は6時間ごとの最大）")
    pop_periods: dict[str, int] = Field(default_factory=dict, description="JSTの6時間帯 → 降水確率%")
    temp_min: float | None = None
    temp_max: float | None = None
    source_area: str = Field(description="値の出どころの区域コード（050010 など）か県コード（050000）")


class WarningItem(BaseModel):
    """市町村に出ている警報・注意報の1件（解除・発表なしは含めない）。"""

    municipality: str
    kind: str = Field(description="現象名（大雨・暴風・波浪・土砂災害 など）")
    level: WarningLevel
    name: str = Field(description="気象庁の発表名そのまま（例: レベル4土砂災害危険警報）")
    issued_at: datetime | None = None


class VolcanoStatus(BaseModel):
    """鳥海山の状況。平常時は何も配信されないので、配信が無ければレベル1とみなす。"""

    level: int | None = Field(default=1, description="噴火警戒レベル。警報中で数字が読めなければ None")
    has_warning: bool = False
    headline: str | None = None
    issued_at: datetime | None = None


class WeatherContext(BaseModel):
    """計画エンジンに渡す気象の材料一式。各部分は独立に失敗しうる（*_ok=False は「不明」）。"""

    forecasts: dict[str, list[DayForecast]] = Field(
        default_factory=dict, description="県コード（050000 / 060000）→ 日付順の予報"
    )
    forecast_issued: dict[str, datetime] = Field(
        default_factory=dict, description="県コード → 予報の発表時刻（表示用）"
    )
    warnings: list[WarningItem] = Field(default_factory=list)
    volcano: VolcanoStatus = Field(default_factory=VolcanoStatus)
    fetched_at: datetime
    errors: list[str] = Field(default_factory=list)
    forecast_ok: bool = False
    warnings_ok: bool = False
    volcano_ok: bool = False
