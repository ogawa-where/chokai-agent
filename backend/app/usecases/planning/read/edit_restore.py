"""外した体験を「戻して」で戻す依頼を読む。文を読むだけで、プランは変えない。"""

from __future__ import annotations

import re
import unicodedata

from app.usecases.planning.read.edit_parse import mentioned_tags, mentions

# 「戻して」の言い方（体験を戻す意味）と、「やっぱり入れて」の言い直し（体験の名前か種類が文に出ているとき、または「それ」を入れるとき）
_RESTORE = (
    r"戻して|戻したい|戻そう|戻します|戻す|復活|入れ直して|"
    r"\b(?:put|bring|add|set)\b.*\bback\b|\brestore\b|\bundo\b.*\b(?:removal|removing)\b"
)
_RETHINK = r"やっぱり.*(?:入れて|入れたい|残して|行きたい)|\b(?:actually|on second thought),?\s+(?:keep|add|include|put)\b|\bchanged my mind\b"
_REFERENT = r"それ|さっきの|その体験|\b(?:it|that one|the last one|that)\b|^やっぱり(?:を)?(?:入れて|入れたい|残して)"
# 体験でない話（時間・人数・昼食）を戻す言い方。名前が出ていなければ、種類の語（昼食の「食」）で体験を戻さない
_NOT_AN_EXPERIENCE = (
    r"時間|時刻|出発|帰り|到着|人数|昼食|お昼|ランチ|\b(?:time|depart\w*|start|party|people|lunch|meal)\b"
)


def restore_request(text: str, shown, data) -> str | None:
    """外した体験を戻す依頼なら、その体験の ID（直前に外したものが優先）。名前・種類の語か「それ」で決まらなければ None。
    「元に戻して」だけの文や、時間・人数を戻す文は、体験を指していないので対象にしない。利用者が外したものだけを戻す（自動の除外は戻さない）。"""
    t = unicodedata.normalize("NFKC", text).casefold()
    if shown is None or not re.search(_RESTORE + "|" + _RETHINK, t):
        return None
    dismissed = [d.id for d in shown.plan_state.dismissed if d.id in data.activities and not d.automatic]
    if not dismissed:
        return None
    named = [a for a in mentions(t, data) if a in dismissed]
    if named:
        return named[0]
    if re.search(_NOT_AN_EXPERIENCE, t):
        return None
    tags = mentioned_tags(t)
    if tags:
        same = [a for a in dismissed if {data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(tags)]
        return same[-1] if same else None
    if re.search(_REFERENT, t) and "元に戻" not in t:
        return dismissed[-1]
    return None
