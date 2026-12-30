"""利用者向けの時刻説明は対象の条件と一致させる。"""

import pytest

from app.usecases.i18n import t


@pytest.mark.parametrize("lang, start, end", [("ja", "出発", "終了"), ("en", "starting", "ending")])
def test_time_help_describes_the_requested_boundary(lang, start, end):
    assert start in t("intake.help.start_time", lang)
    assert end in t("intake.help.end_time", lang)
    assert start not in t("intake.help.end_time", lang)
