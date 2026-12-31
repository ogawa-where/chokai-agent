"""test_offer_acceptance_phrases.py と、それを読む試験が共有する部品。"""

from app.usecases.planning.run.shown_plan_replies import proposal_reply
from tests.support.edit_ops_support import turn


def _offered(lang="ja"):
    t0 = turn(lang=lang)
    first = list(t0.plan_payload.slots)[0].title
    t = turn(
        text="代わりになにがいい？" if lang == "ja" else "What would be good instead?",
        lang=lang,
        previous=first + ("はいかがですか" if lang == "ja" else " is nice"),
    )
    return proposal_reply(t)
