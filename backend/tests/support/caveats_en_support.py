"""test_caveats_en.py と、それを読む試験が共有する部品。"""

from __future__ import annotations

from datetime import datetime

from app.usecases.planning.core.dates import JST

OCT = datetime(2026, 10, 12, 10, 0, tzinfo=JST)


S044 = "I'd like to walk around Shishigahana Wetland alone early in the morning."


E02 = (
    "I want to go to Kuwanokidai Wetland. When does the shuttle bus run and how do I book it? "
    "How long does the walk take, and how much is a guide?"
)


E04 = "I want to do a day trip to Tobishima. How many ferries are there per day and what is the fare?"


E06 = (
    "I want to visit the Agariko-daiō at Shishigahana Wetland. Are there rules about entry times? "
    "Can I get there by public transport?"
)
