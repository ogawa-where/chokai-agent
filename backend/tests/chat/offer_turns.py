"""提案を受ける発話のテスト用の、提案のあとのターンを作る補助。"""

from app.usecases.planning.run.shown_plan_replies import proposal_reply
from tests.support.edit_engine_inputs import turn


def _offered(lang="ja"):
    t0 = turn(lang=lang)
    first = list(t0.plan_payload.slots)[0].title
    t = turn(
        text="代わりになにがいい？" if lang == "ja" else "What would be good instead?",
        lang=lang,
        previous=first + ("はいかがですか" if lang == "ja" else " is nice"),
    )
    return proposal_reply(t)
