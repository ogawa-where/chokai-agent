"""test_edit_ops.py と、それを読む試験が共有する部品。"""

from app.usecases.planning.core.turn_args import PlanTurn
from tests.support.planning_edit_engine_support import DAY, NOW, run, setup
from tests.support.planning_fakes import fair


def turn(shown=None, text="", lang="ja", previous=""):
    return PlanTurn(
        plan_payload=shown or run(setup(540)),
        user_text=text,
        lang=lang,
        now=NOW,
        weather=fair(DAY, now=NOW),
        prev_assistant=previous,
    )
