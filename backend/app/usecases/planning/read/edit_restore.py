"""外した体験を「戻して」で戻す依頼を読む。文を読むだけで、プランは変えない。"""
from __future__ import annotations

import re
import unicodedata

from app.usecases.planning.read.edit_parse import mentioned_tags, mentions

_RESTORE = (r'戻して|戻したい|戻そう|戻します|戻す|復活|入れ直して|やっぱり.*(?:入れて|入れたい|残して|行く)|'
            r"\b(?:put|bring|add|set)\b.*\bback\b|\brestore\b|\b(?:actually|on second thought),?\s+(?:keep|add|include|put)\b|"
            r"\bchanged my mind\b|\bundo\b.*\b(?:removal|removing)\b")
_REFERENT = r'それ|さっきの|その体験|やっぱり|\b(?:it|that one|the last one|that|actually|never mind|changed my mind)\b'


def restore_request(text: str, shown, data) -> str | None:
    """外した体験を戻す依頼なら、その体験の ID（直前に外したものが優先）。名前・種類の語か「それ」で決まらなければ None。
    「元に戻して」だけの文は、体験を指していないので対象にしない。"""
    t = unicodedata.normalize('NFKC', text).casefold()
    if shown is None or not re.search(_RESTORE, t):
        return None
    dismissed = [d.id for d in shown.plan_state.dismissed if d.id in data.activities]
    if not dismissed:
        return None
    named = [a for a in mentions(t, data) if a in dismissed]
    if named:
        return named[0]
    tags = mentioned_tags(t)
    if tags:
        same = [a for a in dismissed if {data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(tags)]
        return same[-1] if same else None
    if re.search(_REFERENT, t) and '元に戻' not in t:
        return dismissed[-1]
    return None
