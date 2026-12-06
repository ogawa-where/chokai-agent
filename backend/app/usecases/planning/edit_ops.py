"""計画52：表示中の行程をコードで検証して直す共通の入口。"""
from __future__ import annotations

import logging
import re
import unicodedata
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from app.schemas.plan import PlanAction, PlanPayload, PlanState, Question, QuestionOption
from app.usecases.planning.edit_parse import (
    EditContext,
    EditSpec,
    _mentions,
    _tags,
    is_plan_question,
    is_plan_reflection,
    parse_edit,
    resolve_reference,
)
from app.usecases.planning.edits import (
    EditOutcome,
    _Named,
    _prepare,
    _satisfied,
    activities,
    clock,
    describe_change,
    push_edit,
    run_edit,
    title,
)

if TYPE_CHECKING:
    from app.core.settings import Settings
    from app.usecases.plan_day import PlanTurn

OpName = Literal['add', 'remove', 'replace', 'move', 'set_start', 'set_end', 'extend_evening', 'more', 'fewer', 'set_lunch', 'keep_only']


class PlanEditOp(BaseModel):
    op: OpName
    target: str | None = None
    with_: str | None = Field(None, alias='with')
    kind: str | None = None
    when: Literal['morning', 'afternoon', 'evening'] | None = None
    time: str | None = None
    count: int | None = Field(None, ge=1, le=3)
    proposal: SkipJsonSchema[EditSpec | None] = None
    model_config = ConfigDict(populate_by_name=True)


class PlanEditResult(BaseModel):
    status: Literal['applied', 'partial', 'offered', 'refused', 'unchanged']
    applied: list[str] = Field(default_factory=list)
    not_applied: list[dict] = Field(default_factory=list)
    reply: str
    changed: bool


def unchanged_time_reply(before, after, ops, lang='ja'):
    """行程が既に時刻の条件を満たす場合は、好みや変更不能として返さない。"""
    from app.usecases.planning.dates import parse_time_text, sun_times
    if (not before or before.status != 'ok' or after.status != 'ok'
            or before.date != after.date or before.slots != after.slots
            or not ops or any(o.op not in ('set_start', 'set_end') for o in ops)):
        return None
    notes = []
    for op in ops:
        parsed = parse_time_text(op.time or '', sun_times(after.date))
        if not parsed:
            return None
        value = parsed[0] if op.op == 'set_start' else parsed[1] if parsed[1] is not None else parsed[0]
        leg = after.departure if op.op == 'set_start' else after.return_leg
        if value is None or leg is None:
            return None
        h, m = map(int, leg.time.split(':'))
        actual = h * 60 + m
        if op.op == 'set_start':
            if actual != value:
                return None
            notes.append(f'The current departure is already {leg.time}.' if lang == 'en' else f'出発はすでに{leg.time}です。')
        else:
            if actual > value:
                return None
            notes.append(f'The current return is {leg.time}, so you can be back by {clock(value)}.' if lang == 'en'
                         else f'今の帰着は{leg.time}なので、{clock(value)}までに戻れます。')
    return (' ' if lang == 'en' else '').join(notes) + (' The itinerary stays as it is.' if lang == 'en' else '行程はそのままです。')


def compact_edit_reply(reply, lang):
    """変更の文だけを結び、理由や部分成立の文は独立させる。"""
    if lang == 'ja':
        reply = re.sub(r'^(帰りを[0-9:]+ごろまで)延ばしました。(?=[^。]+を入れました。)', r'\1延ばして、', reply)
    else:
        reply = re.sub(r'^(Extended your return to around [0-9:]+)\. Added ', r'\1 and added ', reply)
    sentences = [s.strip() for s in re.split(r'(?<=[。？])|(?<=[.!?])\s+', reply.strip()) if s.strip()]
    questions = [s for s in sentences if s.endswith(('?', '？'))]
    statements = [s for s in sentences if not s.endswith(('?', '？'))][:3 - bool(questions)]
    return (' ' if lang == 'en' else '').join(statements + questions[-1:])


def _context(shown, turn):
    from app.usecases.planning.edits import period
    return EditContext(shown_ids=list(activities(shown)), shown_titles={a: s.title for a, s in activities(shown).items()}, prev_assistant=turn.prev_assistant, prev_user=turn.prev_user,
                       periods={a: period(s, 'en') for a, s in activities(shown).items()})


_BOUNDARY = r'最後|最初|帰りに|帰りは|帰り道|帰りがけ|\b(?:last|first|at the end|on the way (?:back|home)|before (?:heading |going )?(?:back|home))\b'
_BOUNDARY_INTENT = r'して|したい|にしたい|寄りたい|よりたい|入りたい|行きたい|入れて|\b(?:put|make|move|end|finish|stop|visit|go|want|like to|would like|d like|have|fit|add|save|keep)\b'
_PERIOD_WORDS = r'午前|午後|夕|朝|\b(?:morning|afternoon|evening)\b'
_REMOVE_WORDS = r'外して|なしで|やめて|抜いて|いらない|要らない|\b(?:remove|drop|skip|without|no more)\b'


def boundary_request(text, data):
    """「温泉は最後にして」「帰りに温泉よりたい」「put hot springs last」：種類を最後（最初）に置く依頼。
    (種類のタグ, 最初か) を返す。場所の名指し・時間帯・外す依頼・問いは含めない。"""
    t = unicodedata.normalize('NFKC', text).casefold()
    m = re.search(_BOUNDARY, t, re.I)
    if (not m or not re.search(_BOUNDARY_INTENT, t, re.I) or re.search(_PERIOD_WORDS, t, re.I)
            or re.search(_REMOVE_WORDS, t, re.I) or re.search(r'[?？]|何|どう|\b(?:what|how|which|should)\b', t)):
        return None
    tags = _tags(re.sub(r'hot[ -]?springs?', 'onsen', t))  # "spring" を水の語に数えない
    if not tags or _mentions(t, data):
        return None
    return tags, bool(re.search(r'最初|first', m.group(), re.I))


def absent_kind_removal(text, shown, data):
    """「温泉なしで」：外す対象の種類が、もうプランに入っていないとき、その種類のタグ。"""
    t = unicodedata.normalize('NFKC', text).casefold()
    if not shown or not re.search(_REMOVE_WORDS, t, re.I) or re.search(r'[?？]|何|どう', t):
        return None
    tags = _tags(re.sub(r'hot[ -]?springs?', 'onsen', t))  # "spring" を水の語に数えない
    if not tags or _mentions(t, data):
        return None
    if any({data.activities[r.activity_id].primary_tag, data.activities[r.activity_id].secondary_tag} & set(tags)
           for r in activities(shown).values() if r.activity_id in data.activities):
        return None
    return tags


def _starts(row):
    return int(row.start.replace(':', ''))


def _reply_key(text):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', text).casefold())


def distinct_edit_reply(text, previous, lang='ja'):
    """最終表示文で比較する。句読点や空白だけが違う返答も反復とみなす。"""
    if previous and _reply_key(text) == _reply_key(previous):
        return ('Changing the departure time or choosing another area may help; the current plan stays while you choose.' if lang == 'en' else '出発時刻や地域を変える方法があります。選び直す間は今のプランを残します。')
    return text


def _consent(text):
    return bool(re.search(r'(?:帰る?|帰り[がは]?)?遅くなって(?:も)?(?:良い|いい|大丈夫|構わない)|暗くなっても(?:平気|大丈夫|いい)|夜まで|遅くなっても|延ばして|伸ばして|(?:stay )?out late|don.t mind (?:being|getting back) late|late is fine|(?:getting |get )back (?:late|later) is (?:okay|ok|fine)|(?:fine|okay|ok) if we get back later|extend', text, re.I))


def near_sea(activity, data) -> bool:
    """海の近くの場所：海沿いの区分、海沿いの場所のすぐそば（0.6km 以内：あぽん西浜）、または 2km 以内で
    データの説明が海に触れる場所（日本海を望むねむの丘）。距離だけだと内陸の事務所の体験まで入る。"""
    from app.usecases.planning.travel import _km
    site = data.site_of(activity)
    if site.zone == 'coast':
        return True
    distance = min((_km(site.lat, site.lon, other.lat, other.lon) for other in data.sites.values() if other.zone == 'coast'), default=99.0)
    text = activity.title + str(activity.raw.get('summary') or '')
    return distance <= 0.6 or (distance <= 2.0 and bool(re.search(r'日本海|海岸|海辺|海沿い|\b(?:sea|coast)\b', text, re.I)))


def _failure_text(failures, shown, data, now, weather, lang):
    """変えられなかった理由を一節で（計画52：理由の無い「この直しを入れられません」を出さない）。"""
    from app.usecases.planning.context import PlanContext
    reasons = [f.get('reason') for f in failures]
    en = lang == 'en'
    if 'missing_pair' in reasons:
        return ('There is no activity in both periods to switch; you could move the existing stop instead.' if en else '午前と午後の両方に体験がないため入れ替えられませんが、今ある体験を別の時間帯へ移す案があります。')
    if 'pinned' in reasons:
        return ('Every remaining stop is one you chose, so I did not remove any.' if en
                else '残っているのはどれも選んでいただいた体験なので、外していません。')
    if 'single_stop' in reasons:
        return ('There is only one stop now, so there is nothing more to remove.' if en else '今は1か所だけなので、これ以上は減らせません。')
    if 'missing_period' in reasons:
        return ('Which part of the day should it move to: morning, afternoon or evening?' if en
                else 'いつ（午前・午後・夕方）に移すかを教えてください。')
    if any(r and r.startswith('unresolved') and r != 'unresolved_or_unchanged_time' for r in reasons):
        return ('I could not tell which place you meant; tell me its number or name in the plan.' if en
                else 'どの場所のことか読み取れませんでした。プランの番号か名前で教えてください。')
    if 'unresolved_or_unchanged_time' in reasons:
        return ('I could not read a new time, or it is the same as now.' if en else '新しい時刻が読み取れないか、今と同じ時刻でした。')
    if 'no_shorter' in reasons:
        return ('No experience shorter than the current one fits this time window.' if en else '今の体験より短く済む体験で、今の時間に入るものは見つかりませんでした。')
    if 'no_matching_place' in reasons:
        target = next((f.get('target') for f in failures if f.get('reason') == 'no_matching_place'), None)
        slot = next((s for s in shown.slots if s.activity_id == target), None)
        if slot:
            name = title(slot, data, lang)
            state = shown.plan_state
            if slot.pinned or target in state.pinned.values() or target in (state.day.edit_protected if state.day.edit_protected is not None else state.day.include):
                return (f'{name} is an experience you chose. To replace it, say “Remove {name}”.' if en else f'{name}は選んでいただいた体験なので、替えるなら「{name}を外して」と言ってください。')
            return (f'No replacement for {name} fits the current time window.' if en else f'{name}の代わりに入る体験が、今の時間には見つかりませんでした。')
        return 'No replacement fits the current time window.' if en else '代わりに入る体験が、今の時間には見つかりませんでした。'
    ctx = PlanContext.build(data, shown.plan_state, now, weather)
    return (f'Including travel and opening hours, this change does not fit in {clock(ctx.start)}–{clock(ctx.end)}.' if en
            else f'移動と営業時間を含めると、今の時間（{clock(ctx.start)}〜{clock(ctx.end)}）にはこの直しが入りません。')


def _from_spec(spec):
    return PlanEditOp(proposal=spec if ((spec.op == 'extend' and spec.until is not None) or (spec.op == 'shorten' and spec.target) or bool(spec.counts)) else None, op={'add_one': 'more', 'extend': 'extend_evening', 'shorten': 'set_end', 'keep': 'keep_only', 'lunch': 'set_lunch'}.get(spec.op, spec.op), target=','.join(spec.keep) if spec.op in ('keep', 'extend') and spec.keep else spec.target, with_=spec.with_id, kind=','.join(spec.tags) or ('other' if spec.op == 'replace' and not spec.with_id else None), when=spec.when if spec.when != 'any' else None, time=clock(spec.until) if spec.until is not None else None)


_NO_LUNCH = re.compile(
    r'(?:お昼|昼食|昼ご飯|昼ごはん|昼|ランチ)(?:は|を|も)?\s*(?:いらない|いりません|要らない|要りません|不要|なし|抜き|食べない|とらない|とりません|省い|なくて(?:いい|大丈夫))'
    r'|\b(?:no lunch|skip (?:the |a )?lunch|skipping lunch|without (?:a )?lunch|(?:don.t|do not) need (?:a )?lunch|no need for lunch|(?:drop|remove|cut) (?:the )?lunch)\b')


def ops_from_text(user_text: str, turn: PlanTurn) -> list[PlanEditOp]:
    from app.crud.activity_store import get_planning_data
    from app.usecases.planning.dates import parse_time_text, sun_times
    shown = turn.latest or turn.plan_payload
    if not shown or shown.status != 'ok':
        return []
    data = get_planning_data()
    text = unicodedata.normalize('NFKC', user_text).casefold()
    if turn.ask_only or is_plan_question(text) or is_plan_reflection(text):
        return []
    # Read independent requests separately, including those following a special pattern.
    clauses = [c.strip() for c in re.split(r'[。．!?！？;；、,]|(?<=\.)(?=\s)|\b(?:but|and)\b', text) if c.strip()]
    from app.usecases.planning.edit_parse import explicit_operation
    if len(clauses) > 1 and (sum(explicit_operation(c) for c in clauses) >= 2
                             or re.search(r'[。．!?！？;；]|(?<=\.)(?=\s)', text)):
        combined = []
        for clause in clauses:
            for op in ops_from_text(clause, turn):
                if op not in combined:
                    combined.append(op)
        if combined:
            return combined
    req = boundary_request(text, data)
    if req:
        tags, first = req
        ordered = sorted(activities(shown).values(), key=_starts)
        matching = [r for r in ordered if r.activity_id in data.activities
                    and {data.activities[r.activity_id].primary_tag, data.activities[r.activity_id].secondary_tag} & set(tags)]
        when = 'morning' if first else 'afternoon'
        if matching:
            edge = ordered[0 if first else -1]
            pick = edge if edge in matching else (matching[0] if first else matching[-1])
            return [PlanEditOp(op='move', target=pick.activity_id, when=when)]
        # その種類がプランに無いときは、足す案を出す従来の経路へ（ここでは直接足さない）
    gone = absent_kind_removal(text, shown, data)
    if gone:
        return [PlanEditOp(op='remove', kind=','.join(gone))]
    if re.search(r'滝|\b(?:waterfalls?|falls)\b', text) and re.search(r'足|追加|入れ|\b(?:add|include)\b', text):
        return [PlanEditOp(op='add', kind='waterfall')]
    from app.usecases.question_intent import topic
    if topic(text, 'light_meal') and re.search(r'お昼|昼食|昼は|ランチ|軽食|lunch', text):
        return [PlanEditOp(op='set_lunch', kind='light')]
    # 計画71 第2周：お昼の枠を外す・お弁当にする（「お昼いらない」を「お弁当の案」に読み替えない）
    if _NO_LUNCH.search(text):
        return [PlanEditOp(op='set_lunch', kind='none')]
    if re.search(r'お弁当|弁当|\b(?:bring|take|pack)\w*\s+(?:a\s+|my\s+)?(?:packed\s+)?lunch|\bpacked lunch\b', text) and not re.search(r'[?？]|ある|\bany\b', text):
        return [PlanEditOp(op='set_lunch', target='packed')]
    # 昼食は体験の追加ではなく、データの食事場所へ解決する。
    if re.search(r'お昼|昼食|昼は|ごはん|\b(?:lunch|meal)\b', text):
        for spot in data.lunch_spots.values():
            names = list(spot.name.values())
            words = [word for word in ('牧場', 'ジェラート', 'gelato', 'farm')
                     if word in text and word in str((spot.name, spot.food)).casefold()]
            if any(name.casefold() in text for name in names) or words:
                return [PlanEditOp(op='set_lunch', target=spot.id)]
    # 昼食の長さを帰着延長へ、休憩を体験追加へ写さない。
    if re.search(r'お昼|昼食|ごはん|食後|\b(?:lunch|meal|eating)\b', text):
        if re.search(r'長く|ゆっくり|急ぎたくない|\b(?:longer|not rush|don.t want to rush)\b', text):
            return [PlanEditOp(op='set_lunch', kind='longer')]
        if re.search(r'早め|\bearlier\b', text):
            return [PlanEditOp(op='set_lunch', kind='earlier')]
        if re.search(r'地元|\blocal\b', text) and not re.search(r'何|どんな|どこ|\b(?:what|where|which)\b', text):
            return [PlanEditOp(op='set_lunch', kind='local')]
    if re.search(r'午前.*午後.*入れ替|\b(?:switch|swap)\b.*morning.*afternoon', text):
        if not all(any(row.slot == period for row in activities(shown).values()) for period in ('morning', 'afternoon')):
            return [PlanEditOp(op='move', kind='missing_pair')]
        return [PlanEditOp(op='move', target=a, when='afternoon' if row.slot == 'morning' else 'morning')
                for a, row in activities(shown).items() if row.slot in ('morning', 'afternoon')]
    if re.search(r'午後.*(?:一か所|1か所|一箇所|ひとつ|一つ|1つ).*だけ|(?:just|only) one afternoon stop', text):
        current = sum(s.slot == 'afternoon' for s in activities(shown).values())
        if current == 0:
            return [PlanEditOp(op='more', when='afternoon', kind='one')]
        return [PlanEditOp(op='fewer', when='afternoon', count=min(3, max(1, current - 1)), kind='one')]
    if re.search(r'もう少しゆっくり(?!したい)|もっとゆっくり(?:め|に)|のんびり(?:に|め)|余裕を持|\b(?:slower|more relaxed|less packed)\b|歩く.*(?:少なめ|軽め|減ら)|歩くところ.*減ら|写真.*ゆっくり|休憩多め|全体.*ゆったり|ゆったりした|予定を詰めず|のんびりしたい|休む時間を取りたい|'
                 r'less walking|rather not walk much|not too much walking|reduce the walking|more breaks|(?:whole day|it) more relaxed|nothing too strenuous|'
                 r'time for (?:photos|a break)|end of the day.*unhurried', text):
        return [PlanEditOp(op='fewer', kind='relaxed', when='afternoon' if re.search(r'午後|afternoon', text) else None)]
    if re.search(r'午後.*(?:替えて|換えて|変えて)|\bswap\b.*afternoon.*\b(?:for|with)\b', text):
        target = next((a for a, row in activities(shown).items() if row.slot == 'afternoon'), None)
        kind = 'indoor' if re.search(r'屋根|屋内|sheltered|indoor', text) else 'scenic' if re.search(r'景色|view|scenic', text) else None
        if kind:
            return [PlanEditOp(op='replace', target=target, kind=kind, when='afternoon')]
    if re.search(r'短い散(?:歩|策).*(?:足せ|足して|追加)|\badd\b.*short walk', text):
        return [PlanEditOp(op='add', kind='short_walk', when='afternoon' if re.search(r'午後|afternoon', text) else None)]
    if re.search(r'水辺.*(?:休む|休憩).*足せ|\badd\b.*relax by the water', text):
        return [PlanEditOp(op='add', kind='water_break')]
    out = []
    if re.search(r'減ら|少なく|絞って|多すぎる|ゆとりを|ゆったりにしたい|詰まっている|詰め込みすぎ|\bfewer\b|cut (?:down )?(?:the number of (?:places|stops)|a bit|back)|a bit less|drop one|trim the plan|make it (?:lighter|less packed)|too many places|scale back|remove one stop|remove the last detour', text):
        out.append(PlanEditOp(op='fewer'))
    if re.search(r'もっと(?:いっぱい|たくさん|色々|多く|.*行きたい)|行き先を増や|回りたい|more (?:places|stops|destinations)|squeeze in (?:a couple )?more|visit more', text):
        out.append(PlanEditOp(op='more', count=2 if re.search(r'いっぱい|たくさん|a couple', text) else 1))
    if _consent(text):
        out.insert(0, PlanEditOp(op='extend_evening'))
    from app.usecases.plan_day import lunch_request
    if re.search(r'(?:昼食|お昼).*(?:考えて|どこで食べる[？?]|決めて|景色のいいところで)', text) or lunch_request(user_text):
        out.append(PlanEditOp(op='set_lunch'))
    if re.search(r'work in.*(?:sea|coast)|海の近くも寄りたい', text):
        out.append(PlanEditOp(op='add', kind='sea'))
    if re.search(r'見送って.*代わりに', text):
        skipped = re.split(r'は?今回は見送って', text)[0]
        named = _mentions(skipped, data, _context(shown, turn))
        target = next((a for a in named if a in activities(shown)), None)
        if not target and re.search(r'馬|horse', skipped, re.I):
            target = next((a for a in activities(shown) if '馬' in data.activities[a].title), None)
        if target:
            out.append(PlanEditOp(op='replace', target=target, kind='other'))
    shorter = (re.search(r'\b(?:swap|replace|change|switch)\s+(.+?)\s+(?:for|with)\s+(?:something|one|a|an)?\s*(?:much\s+)?(?:shorter|quicker|briefer)', text)
               or re.search(r'(.+?)を(?:もっと)?(?:短い|短め|時間のかからない|さっと見られる)(?:もの|体験|の|ところ)?に(?:替えて|換えて|変えて)', text))
    if shorter:
        from app.usecases.planning.edit_parse import _target
        short_target = _target(shorter.group(1), _context(shown, turn), data)
        if short_target in activities(shown):
            out.append(PlanEditOp(op='replace', target=short_target, kind='shorter'))
    ordinal = re.search(r'swap the (first|second|third) stop.*indoors', text)
    if ordinal:
        out.append(PlanEditOp(op='replace', target=str(('first', 'second', 'third').index(ordinal[1]) + 1), kind='indoor'))
    parsed = parse_time_text(text, sun_times(shown.date)) if shown.date else None
    # 計画71 第2周：「もっと早く終わりたい」は時刻が無くても終わりを早める直し（今の帰着の1時間前を案にする）
    if (not parsed and not out and shown.return_leg
            and re.search(r'早(?:め|く)(?:に)?(?:終わ|帰|切り上げ)|\b(?:finish|end|wrap up|get back|be back|head back)\s+(?:a bit |a little |much )?(?:earlier|sooner)\b', text)):
        h, m = map(int, shown.return_leg.time.split(':'))
        earlier = max(h * 60 + m - 60, 600)
        out.append(PlanEditOp(op='set_end', time=clock(earlier)))
    if parsed and re.search(r'出発|出たい|から|\b(?:start|leave|depart|around)\b', text):
        out.insert(0, PlanEditOp(op='set_start', time=user_text))
    elif parsed and re.search(r'帰りたい|帰り.*電車|かえり.*でんしゃ|まで|\b(?:until|back by|end|return.*train)\b', text):
        out.insert(0, PlanEditOp(op='set_end', time=user_text))
    # 複数の名指し操作は節ごとに読み、種類と時間帯は既存の辞書を使う。
    for clause in re.split(r'[。;；]|(?<=外して)[、 ]*|(?:、|,|\band\b)(?=\s*(?:remove|add|move|replace|keep))', text):
        spec = None if out and any(o.kind in ('sea', 'other', 'indoor', 'shorter') for o in out) else parse_edit(clause, _context(shown, turn), data, turn.lang)
        if spec is None and any(o.op == 'remove' for o in out) and _tags(clause) and re.search(r'[123１２３]つ|[123１２３]か所|足して|追加', clause):
            count = re.search(r'[123１２３]', clause)
            out.append(PlanEditOp(op='add', kind=','.join(_tags(clause)), count=int(count.group()) if count else 1))
        if spec and not (spec.op in ('extend', 'shorten', 'add_one') and any(o.op in ('fewer', 'more', 'extend_evening', 'set_start', 'set_end') for o in out)):
            op = _from_spec(spec)
            if op not in out:
                out.append(op)
    if not out and re.search(r'外して|なしで|やめて|\b(?:remove|drop|skip|take out)\b', text):
        # プランに無い場所を外す依頼は、会話の間は入れない扱いにする。
        from app.usecases.planning.edit_parse import mentioned_activities
        absent = [a for a in mentioned_activities(text, data) if a not in activities(shown)]
        if absent:
            out.append(PlanEditOp(op='remove', target=absent[0]))
    if not out:
        from app.usecases.plan_day import _day_shape_actions, _looks_like_time_proposal
        if parsed and _looks_like_time_proposal(user_text, sun_times(shown.date)):
            out.append(PlanEditOp(op='set_start' if parsed[0] is not None else 'set_end', time=user_text))
        for key, value in _day_shape_actions(user_text, data, shown.plan_state, {f'{s.slot}#{i}': a for i, (a, s) in enumerate(activities(shown).items())}):
            if key.startswith('count_'):
                when = key[6:] if key[6:] in ('morning', 'afternoon') else None
                current = sum(not when or s.slot == when for s in activities(shown).values())
                delta = 1 if value == '+1' else -1 if value == '-1' else int(value) - current
                if delta:
                    out.append(PlanEditOp(op='more' if delta > 0 else 'fewer', count=min(3, abs(delta)), when=when))
    return out


_TAG_NAMES = {'mountain': ('山', 'mountain'), 'wetland_forest': ('森・湿原', 'forest or wetland'), 'water': ('水辺', 'water'),
              'faith_history': ('歴史・信仰', 'history'), 'food': ('食', 'food'), 'onsen': ('温泉', 'hot spring'),
              'snow': ('雪', 'snow'), 'drive_cycle': ('ドライブ・サイクリング', 'drive or cycling')}


def _short_name(name):
    """ボタン用の短い名前（「遊佐町の無料レンタサイクル」→「無料レンタサイクル」）。"""
    if len(name) > 12 and 'の' in name:
        tail = name.rsplit('の', 1)[1]
        if len(tail) >= 4:
            return tail
    return name


def _tag_none_note(tags, lang):
    ja = '・'.join(_TAG_NAMES[x][0] for x in tags)
    en = ' / '.join(_TAG_NAMES[x][1] for x in tags)
    if lang == 'en':
        return f'No {en} experience fits this day: it is closed for the season or does not fit the time window, so I did not add one.'
    return f'{ja}の体験は、この時期・この時間では季節の閉鎖や営業・移動の条件で入れられないため、足していません。'


def _tag_fallback_note(tags, lang):
    ja = '・'.join(_TAG_NAMES[x][0] for x in tags)
    en = ' / '.join(_TAG_NAMES[x][1] for x in tags)
    if lang == 'en':
        return f'{en.capitalize()} experiences do not fit this day (season or time), so here is a nearby alternative, a forest or wetland walk.'
    return f'{ja}の体験は、この時期・この時間には入れられません。近い代わりに、麓の森・湿原の散策を選びました。'


def _record(turn, shown, result, reply, changed, ops, read_ops, valid_ops, failures=()):
    """単純な直し（お昼を外す など）の記録を、通常の直しと同じ形で残す。"""
    failures = list(failures)
    record = PlanEditResult(status='applied' if changed else 'unchanged', applied=[o.op for o in valid_ops] if changed else [],
                            not_applied=failures, reply=reply, changed=changed)
    result.change_note = reply
    result.first_ok = False
    result.question = None
    result.edit_result = record.model_dump()
    result.plan_state.edits.append(record.model_dump())
    result.plan_state.edits = result.plan_state.edits[-10:]
    push_edit(result.plan_state, 'ops', record.status, record.model_dump(), reply)
    turn.edit = EditOutcome('applied' if changed else 'offered', result, reply, 'ops', [])
    turn.payloads.append(result)
    return result


def _skip_lunch(ops, turn, shown, st, old, data, now, weather, lang, read_ops, packed=False):
    """「お昼いらない」：お昼の枠を外して組み直す。体験はそのまま、空いた時間は空きのまま。"""
    from app.usecases.planning.engine import plan
    en = lang == 'en'
    lunch_row = next((s for s in shown.slots if s.lunch), None)
    if packed:
        if lunch_row is not None and lunch_row.lunch.packed:
            return _record(turn, shown, shown.model_copy(deep=True),
                           'Lunch is already a packed lunch.' if en else 'お昼はもうお弁当になっています。', False, ops, read_ops, [])
    elif lunch_row is None:
        reply = 'There is already no lunch slot in the plan.' if en else 'お昼の枠はもう入っていません。'
        return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    trial = st.model_copy(deep=True)
    trial.day.lunch_skip = False if packed else True
    trial.day.lunch_spot = None
    trial.day.lunch_packed = packed
    trial.day.lunch_near = None
    trial.day.include = {a: 'any' for a in old}
    candidate = plan(trial, now, weather, data=data, lang=lang)
    got = next((s for s in candidate.slots if s.lunch), None)
    if packed and (candidate.status == 'ok' and set(old) <= set(activities(candidate)) and got is not None and got.lunch.packed):
        reply = ('Lunch is now a packed lunch you bring along. The stops stay as they are.' if en
                 else 'お昼はお弁当を持っていく形にしました。立ち寄りはそのままです。')
        return _record(turn, shown, candidate, reply, True, ops, read_ops, ops)
    if packed:
        # お弁当の枠（長い体験の中で食べる形）に収まらないときは、お昼の枠を外して持参の一言にする。
        trial.day.lunch_skip, trial.day.lunch_packed = True, False
        candidate = plan(trial, now, weather, data=data, lang=lang)
        if candidate.status == 'ok' and set(old) <= set(activities(candidate)) and not any(s.lunch for s in candidate.slots):
            same = [(x.activity_id, x.start) for x in candidate.slots if x.activity_id] == [(x.activity_id, x.start) for x in shown.slots if x.activity_id]
            reply = (('You will bring your own lunch, so I took the lunch slot out.' + (' The stops stay at the same times.' if same else ' The following stops moved up.')) if en
                     else 'お弁当を持っていくので、お昼の枠を外しました。' + ('ほかの予定は同じ時刻のままです。' if same else 'あとの予定を詰めました。'))
            return _record(turn, shown, candidate, reply, True, ops, read_ops, ops)
        reply = ('A packed lunch does not fit without moving other stops, so the plan stays as it is.' if en
                 else 'お弁当にするとほかの予定が動いてしまうため、今のプランのままにしました。')
        return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    if candidate.status != 'ok' or not set(old) <= set(activities(candidate)) or any(s.lunch for s in candidate.slots):
        reply = ('I could not take lunch out without moving other stops, so the plan stays as it is.' if en
                 else 'お昼の枠を外すとほかの予定が動いてしまうため、今のプランのままにしました。')
        return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    same = [(s.activity_id, s.start) for s in candidate.slots if s.activity_id] == [(s.activity_id, s.start) for s in shown.slots if s.activity_id]
    if same:
        reply = ('I took the lunch slot out. The other stops stay at the same times, and the time is left free.' if en
                 else 'お昼の枠を外しました。ほかの予定は同じ時刻のままで、空いた時間は自由に使えます。')
    else:
        reply = ('I took the lunch slot out and moved the following stops up.' if en
                 else 'お昼の枠を外して、あとの予定を詰めました。')
    return _record(turn, shown, candidate, reply, True, ops, read_ops, ops)


def _run_plan_edit(ops: list[PlanEditOp], turn: PlanTurn, settings: Settings | None = None, *, user_text: str = '') -> PlanPayload:
    from app.crud.activity_store import get_planning_data
    from app.schemas.weather import WeatherContext
    from app.usecases.plan_day import Applied, PlanDayArgs, _apply_time_texts
    from app.usecases.planning.context import PlanContext
    from app.usecases.planning.dates import JST, parse_time_text, sun_times
    from app.usecases.planning.engine import plan
    from app.usecases.planning.preferences import apply_action

    shown = turn.latest or turn.plan_payload
    if shown is None:
        raise ValueError('A shown plan is required')
    data = get_planning_data(settings) if settings else get_planning_data()
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    weather = turn.weather or WeatherContext(fetched_at=now)
    text = user_text or turn.user_text
    read_ops = ops_from_text(text, turn)
    if read_ops and ops and read_ops != ops:
        logging.getLogger(__name__).info('edit_plan readers=%s llm=%s', read_ops, ops)
    # 計画59：提示済みの追加案への同意は、単なる延長の許可に読み替えない。
    if any(o.op == 'extend_evening' and o.target for o in ops) and read_ops and all(o.op == 'extend_evening' and not o.target for o in read_ops):
        read_ops = []
    if any(o.proposal is not None for o in ops):
        read_ops = []  # 確認済みの案の対象・時間帯・件数を、ボタンの短い文で読み直さない。
    ops = read_ops or ops
    ops = [PlanEditOp(op='set_lunch', target='packed' if o.op == 'remove' else o.with_) if o.target == 'L' and o.op in ('remove', 'replace') else o for o in ops]
    st = turn.current_state().model_copy(deep=True)
    from app.usecases.planning.condition_phrases import apply_conditions
    st = apply_conditions(st, text, now.date(), data, turn.lang)
    from app.usecases.planning.origin import explicit_origin
    found = explicit_origin(text, data, turn.lang)
    if found:
        st.origin = found
    if shown.mode == 'rain' and st.weather_mode == 'auto':
        st.weather_mode = 'rain'
    old = activities(shown)
    if len(ops) == 1 and ops[0].proposal is not None:
        spec = ops[0].proposal
        trial = _prepare(spec, st, shown, data)
        trial.day.edit_area = shown.area.id if shown.area else None
        candidate = plan(trial, now, weather, data=data, lang=turn.lang)
        if _satisfied(spec, shown, candidate, data):
            return _record(turn, shown, candidate, describe_change(shown, candidate, data, turn.lang, spec.op), True, ops, read_ops, ops)
    if any(o.kind == 'relaxed' for o in ops) or re.search(r'ゆったり|詰まっている', text):
        st.day.pace = 'slow'
    st.day.edit_area = shown.area.id if shown.area else None
    ctx = _context(shown, turn)
    lang = turn.lang
    if len(ops) == 1 and ops[0].op == 'add' and ops[0].target and not ops[0].when:
        named = ops[0].target if ops[0].target in data.activities else next(iter(_mentions(ops[0].target, data, ctx)), None)
        if named in old:
            # 計画71 第2周：もう入っている場所を入れてと言われたら、入っている時刻だけを言う（延ばす案を出さない）
            row = old[named]
            name = title(row, data, lang) if lang == 'en' else row.title
            reply = f'{name} is already in your plan ({row.start}–{row.end}).' if lang == 'en' else f'{name}はもうプランに入っています（{row.start}〜{row.end}）。'
            return _record(turn, shown, shown.model_copy(deep=True), reply, False, ops, read_ops, [])
    if any(o.op == 'set_lunch' and o.kind == 'none' for o in ops):
        return _skip_lunch(ops, turn, shown, st, old, data, now, weather, lang, read_ops)
    if len(ops) == 1 and ops[0].op == 'set_lunch' and ops[0].target == 'packed' and read_ops:
        return _skip_lunch(ops, turn, shown, st, old, data, now, weather, lang, read_ops, packed=True)
    lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id), None)
    if lunch:
        st.day.lunch_spot = lunch.spot_id
    if st.day.edit_protected is None:
        st.day.edit_protected = list(set(st.day.include) | set(st.pinned.values()) | {a for a, s in old.items() if s.pinned})
    scoped_replace = any(o.op == 'replace' and o.when for o in ops)
    included = {a: row.slot if scoped_replace and row.slot in ('morning', 'afternoon') else 'any' for a, row in old.items()}
    specs, valid, failures, time_notes, already_notes = [], [], [], [], []
    consent = (('移しましょうか？' in turn.prev_assistant or 'Shall I move it to the evening?' in turn.prev_assistant) and bool(re.search(r'はい|yes', text, re.I))) or _consent(text) or any(o.op in ('extend_evening', 'set_end') for o in ops)

    def resolve(value, allow_kind=False):
        if not value:
            return None
        if value in data.activities:
            return value
        if value.isdigit():
            return list(old)[int(value)-1] if 0 < int(value) <= len(old) else None
        names = _mentions(value, data, ctx)
        if not names and allow_kind:
            tags = _tags(value)
            if tags:
                return next((a for a in old if {data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(tags)), None)
        return names[0] if names else resolve_reference(value, ctx, data) if re.search(r'そこ|there|that|it', value) else None

    # 種類を端に寄せる依頼は、同種が複数あっても端の実際の場所を先に確認する。
    gone = absent_kind_removal(text, shown, data)
    if gone and any(o.op == 'remove' and o.kind and not o.target for o in ops):
        names = [_TAG_NAMES[x][1 if lang == 'en' else 0] for x in gone]
        kind_name = (' / '.join(names)) if lang == 'en' else '・'.join(names)
        note = f'There is no {kind_name} stop in the plan now, so nothing to remove.' if lang == 'en' else f'{kind_name}はもう入っていません。'
        return _record(turn, shown, shown.model_copy(deep=True), note, False, ops, read_ops, [])
    requested = boundary_request(text, data)
    if requested:
        requested_tags, first = requested
        ordered = sorted(old.values(), key=_starts)
        edge = ordered[0 if first else -1] if ordered else None
        matching = [row for row in ordered if {data.activities[row.activity_id].primary_tag, data.activities[row.activity_id].secondary_tag} & set(requested_tags)]
        if edge is not None and edge in matching:
            name = title(edge, data, lang)
            edge_act = data.activities[edge.activity_id]
            shared = next((x for x in requested_tags if x in (edge_act.primary_tag, edge_act.secondary_tag)), requested_tags[0])
            kind_name = _TAG_NAMES[shared][1 if lang == 'en' else 0]
            position = ('first' if first else 'last') if lang == 'en' else ('最初' if first else '最後')
            note = f"The {position} stop is already {name} ({kind_name})." if lang == 'en' else f"{position}はもう{name}（{kind_name}）です。"
            others = [row for row in matching if row != edge]
            if others:
                def part_of_day(row):
                    minutes = int(row.start[:-3] or 0) * 60 + int(row.start[-2:]) if ':' in row.start else 0
                    return ('morning' if minutes < 720 else 'early afternoon' if minutes < 840 else 'afternoon') if lang == 'en' \
                        else ('午前' if minutes < 720 else '午後の早い時間' if minutes < 840 else '午後')
                names = [title(row, data, lang) for row in others]
                if lang == 'en':
                    note += f" {', '.join(names)} {'is' if len(names) == 1 else 'are'} also {kind_name}, but stays in the {part_of_day(others[0])} because of travel and opening hours."
                else:
                    note += f"{'、'.join(names)}も{kind_name}ですが、移動と営業時間の都合で{part_of_day(others[0])}のままです。"
            return _record(turn, shown, shown.model_copy(deep=True), note, False, ops, read_ops, [])

    # 時刻を先に変更し、内容はまとめて一度だけ組む。
    for op in sorted(ops, key=lambda o: o.op not in ('set_start', 'set_end', 'extend_evening')):
        tags = [x for x in (op.kind or '').split(',') if x in ('mountain', 'wetland_forest', 'water', 'faith_history', 'food', 'onsen', 'snow', 'drive_cycle')] or _tags(op.kind or '')
        target = resolve(op.target, allow_kind=True)
        if op.op in ('add', 'replace') and (op.kind in ('sea', 'waterfall', 'other', 'indoor', 'scenic', 'short_walk', 'water_break', 'shorter') or (op.kind and re.search(r'屋内|室内|\bindoor(?:s)?\b', op.kind, re.I))):
            # 海沿い・屋内などの施設属性は、実際に入る候補のIDへ解決する。
            from app.usecases.planning.travel import travel_minutes
            anchor = next((data.activities[a].first_site for a in old), None)
            candidates = sorted(data.activities.values(), key=lambda a: travel_minutes(data, anchor, a.first_site)[0] if anchor else 0)
            if st.preferences:
                from app.usecases.planning.scoring import base_score, penalty, weighted
                pref_ctx = PlanContext.build(data, st, now, weather)
                candidates.sort(key=lambda a: -weighted(base_score(a, pref_ctx), 0) * penalty(a, pref_ctx, [], shown.mode == 'rain'))
            matching = []
            for activity in candidates:
                if activity.id in old or activity.id in {d.id for d in st.dismissed}:
                    continue
                if op.kind == 'waterfall':
                    if not re.search(r'滝|\b(?:waterfalls?|falls)\b', activity.title, re.I):
                        continue
                elif op.kind == 'sea':
                    if not near_sea(activity, data):
                        continue
                elif op.kind == 'short_walk':
                    if not re.search(r'散策|散歩|遊歩|フットパス|walk', activity.title, re.I) or not activity.dmax or activity.dmax > 60:
                        continue
                elif op.kind == 'scenic':
                    if not data.value_tags.get(activity.id, {}).get('view'):
                        continue
                elif op.kind == 'water_break':
                    if not {activity.primary_tag, activity.secondary_tag} & {'water'} or not activity.dmax or activity.dmax > 60:
                        continue
                elif op.kind == 'shorter':
                    from app.usecases.planning.gates import required_minutes
                    if not target or target not in data.activities or required_minutes(activity) >= required_minutes(data.activities[target]):
                        continue
                elif op.kind != 'other' and activity.indoor_outdoor != 'indoor':
                    continue
                matching.append(activity)
                trial_spec = EditSpec(op=op.op, target=target if op.op == 'replace' else activity.id, with_id=activity.id if op.op == 'replace' else None, when=op.when)
                trial = _prepare(trial_spec, st, shown, data)
                if scoped_replace:
                    trial.day.include.update({a: row.slot for a, row in old.items()
                                              if a != target and row.slot in ('morning', 'afternoon')})
                if op.kind == 'sea':
                    trial.day.edit_area = data.site_of(activity).area
                candidate = plan(trial, now, weather, data=data, lang=lang)
                if _satisfied(trial_spec, shown, candidate, data):
                    op = op.model_copy(update={'kind': None, 'with_': activity.id} if op.op == 'replace' else {'kind': None, 'target': activity.id})
                    target = resolve(op.target)
                    st.day.edit_area = trial.day.edit_area
                    # 施設属性で決めた場所は種類の条件で絞り直さない（「海」が滝・湧水の種類に読まれ、温泉が落ちた）。
                    tags = []
                    break
            else:
                if op.kind == 'sea' and matching:
                    # 入らない場合も海沿いの名指し操作として扱い、成立を確認した代案だけを示す。
                    # 季節・営業で閉じている場所（10月の海水浴場）は名指しにしない（理由が「移動」ではなくなる）。
                    from app.usecases.planning.gates import evaluate
                    sea_ctx = PlanContext.build(data, st, now, weather)
                    open_sea = [a for a in matching if not evaluate(a, sea_ctx, rain_mode=shown.mode == 'rain').block]
                    if not open_sea:
                        failures.append({'op': op.op, 'reason': 'sea_closed'})
                        continue
                    activity = open_sea[0]
                    op = op.model_copy(update={'kind': None, 'target': activity.id})
                    target = activity.id
                    tags = []
                    st.day.edit_area = data.site_of(activity).area
                else:
                    failures.append({'op': op.op, 'target': target, 'reason': 'no_shorter' if op.kind == 'shorter' else 'no_matching_place'})
                    continue
        if op.kind and op.kind != 'one' and not tags and op.op in ('add', 'more', 'replace'):
            failures.append({'op': op.op, 'reason': 'unresolved_kind'})
            continue
        if op.kind == 'missing_pair':
            failures.append({'op': op.op, 'reason': 'missing_pair'})
            continue
        if op.op == 'set_lunch' and op.kind in ('longer', 'earlier', 'local', 'light'):
            failures.append({'op': op.op, 'reason': 'lunch_' + op.kind})
            continue
        if op.op == 'fewer' and op.when and not any(row.slot == op.when for row in old.values()):
            already_notes.append('There is no stop in that period to remove.' if lang == 'en' else 'その時間帯には減らす体験がありません。')
            continue
        if op.op == 'fewer' and op.kind == 'one' and sum(row.slot == op.when for row in old.values()) <= 1:
            already_notes.append('There is already at most one afternoon stop.' if lang == 'en' else '午後の立ち寄りはすでに1か所以下です。')
            continue
        if op.op == 'move' and op.when and target in old:
            from app.usecases.planning.edits import period
            slots_in_order = sorted(old.values(), key=lambda x: int(x.start.replace(':', '')))
            last = slots_in_order[-1].activity_id == target
            if period(old[target], 'en') == op.when and (last or not re.search(r'最後|後回し|\b(?:last|at the end)\b', text, re.I)):
                # 計画52：もう望みの時間帯（と最後）にあるなら、直さずにそう言う（行き止まりの拒否文にしない）。
                slot = old[target]
                name = title(slot, data, lang)
                label = op.when if lang == 'en' else {'morning': '午前', 'afternoon': '午後', 'evening': '夕方'}[op.when]
                already_notes.append((f'{name} is already in the {label} ({slot.start}–{slot.end})' + (', as the last stop.' if last else '.')) if lang == 'en'
                                     else f'{name}はもう{label}（{slot.start}〜{slot.end}）に入っています' + ('。最後の立ち寄りです。' if last else '。'))
                continue
        if op.op == 'move' and not op.when:
            failures.append({'op': op.op, 'reason': 'missing_period'})
            continue
        if op.op == 'replace' and not resolve(op.with_) and not (_tags(op.with_ or '') or tags):
            failures.append({'op': op.op, 'reason': 'unresolved_replacement'})
            continue
        spec = None
        if op.op in ('set_start', 'set_end') or (op.op == 'extend_evening' and op.time):
            key = 'start' if op.op == 'set_start' else 'end'
            applied = Applied(state=st)
            def act(k, value):
                nonlocal st
                if k == 'end_time' and consent:
                    st.day.evening_until = min(value, 1290)
                try:
                    st = apply_action(st, PlanAction(kind='set_condition', key=k, value=value), today=now.date(), data=data, current_area=shown.area.id if shown.area else None, current_slots={}).state
                    if k == 'end_time' and consent:
                        st.conditions.end_time.value = min(value, 1290)
                    applied.state = st  # noqa: B023 - act はこの分岐の中だけで呼ぶ
                    return True
                except ValueError:
                    return False
            time_phrase = op.time or text
            resolved_time = parse_time_text(time_phrase, sun_times(st.conditions.visit_date.value or now.date()))
            if key == 'end' and resolved_time and resolved_time[1] is None and resolved_time[0] is not None:
                time_phrase = 'until ' + clock(resolved_time[0])
            _apply_time_texts(PlanDayArgs(**{key + '_text': time_phrase}), applied, now.date(), now.hour*60+now.minute, act, lang=lang)
            if applied.warnings and any(x.startswith('start_time:') for x in applied.dropped):
                failures.append({'op': op.op, 'reason': 'start_early'})
                continue
            value = getattr(st.conditions, key + '_time').value
            if value is None or value == getattr(shown.plan_state.conditions, key + '_time').value:
                failures.append({'op': op.op, 'reason': 'unresolved_or_unchanged_time'})
                continue
            if op.op == 'extend_evening' and op.target:
                included = {a: 'any' for a in op.target.split(',') if a in data.activities}
            if key == 'end':
                st.day.evening_until = value if value > PlanContext.build(data, st, now, weather).base_end else None
            time_notes.append((f'Set departure to {clock(value)}.' if key == 'start' else f'Set return to {clock(value)}.') if lang == 'en' else (f'出発を{clock(value)}にしました。' if key == 'start' else f'帰りを{clock(value)}までにしました。'))
        elif op.op == 'extend_evening':
            # 計画59：延長の許可だけでは新しい体験を足さない。
            if not re.search(r'もっと|入れて|足して|寄りたい|追加|\b(?:more|add|visit)\b', text, re.I) and not any(x.op in ('more', 'add') for x in ops):
                st.day.evening_until = 1290
                valid.append(op)
                continue
            if any(x.op == 'more' for x in ops):
                valid.append(op)
                continue
            spec = EditSpec(op='add_one')
        elif op.op == 'fewer' and len(old) == 1:
            aid = next(iter(old))
            activity = data.activities[aid]
            if activity.dmin and activity.dmax and activity.dmin < activity.dmax and aid not in st.day.short_activities:
                spec = EditSpec(op='shorten', target=aid)
            else:
                failures.append({'op': op.op, 'reason': 'single_stop'})
                continue
        elif op.op == 'fewer':
            protected = set(st.day.edit_protected or []) | set(st.pinned.values())
            removable = sorted(old, key=lambda a: (a in protected,
                not bool(re.search(r'散策|散歩|遊歩|フットパス|walk', data.activities[a].title, re.I)) if op.kind == 'relaxed' else False,
                -int(old[a].start.replace(':', ''))))
            in_period = [a for a in removable if not op.when or old[a].slot == op.when]
            removable = [a for a in in_period if a not in protected or len(old) == 1][:(op.count or 1)]
            if not removable and len(old) > 1:
                # 計画52：残りがどれも名指しの場所（「主な体験はこの2か所」）でも、減らす依頼は通す。カードで選んだ
                # 体験（pinned）は残し、名指しの中では後の時間帯のもの（終わりの側）から外す（L2-JA-EDIT-009）。
                card = set(st.pinned.values()) | {a for a, s in old.items() if s.pinned}
                removable = [a for a in in_period if a not in card][:min(op.count or 1, len(old) - 1)]
            if not removable:
                failures.append({'op': op.op, 'reason': 'pinned'})
                continue
            for aid in removable:
                included.pop(aid, None)
            spec = EditSpec(op='keep', keep=list(included))
        elif op.op == 'keep_only':
            keep = [resolve(v.strip(), allow_kind=True) for v in (op.target or '').split(',')]
            keep = [a for a in keep if a]
            if keep:
                included = {a: 'any' for a in keep}
                spec = EditSpec(op='keep', keep=keep)
        elif op.op == 'more' or (op.op == 'add' and not target and tags):
            spec = EditSpec(op='add_one', tags=tags, when=op.when)
        elif op.op == 'remove' and target and target not in old:
            from app.schemas.plan import Dismissed
            st.dismissed = [x for x in st.dismissed if x.id != target] + [Dismissed(id=target)]
            name = title(_Named(target, data.activities[target].title), data, lang)
            already_notes.append(f'{name} is not in the current plan. I will leave it out in this conversation.' if lang == 'en'
                                 else f'{name}は今のプランに入っていません。この会話では入れないようにしますね。')
            continue
        elif op.op in ('add', 'remove', 'replace', 'move') and target:
            spec = EditSpec(op=op.op, target=target, with_id=resolve(op.with_), tags=_tags(op.with_ or '') or tags, when=op.when)
            if op.op in ('remove', 'replace'):
                included.pop(target, None)
            if op.op in ('add', 'move'):
                included[target] = op.when or 'any'
            if spec.with_id:
                included[spec.with_id] = op.when or 'any'
                st.day.edit_protected.append(spec.with_id)
            if op.op == 'add':
                st.day.edit_protected.append(target)
        elif op.op == 'set_lunch':
            st.day.lunch_skip = False
            spot = lunch.spot_id if op.target == 'L' and lunch else op.target if op.target in data.lunch_spots else None
            if not spot and op.target:
                spot = next((x.id for x in data.lunch_spots.values() if any(op.target.casefold() in name.casefold() for name in x.name.values())), None)
            if op.target and op.target != 'packed' and not spot:
                failures.append({'op': op.op, 'reason': 'unresolved_lunch'})
                continue
            if op.target == 'packed':
                st.day.lunch_packed = True
                st.day.lunch_spot = None
            if spot:
                st.day.lunch_spot = spot
            elif not lunch:
                st.day.lunch_search_extra = 30
            valid.append(op)
            continue
        if spec:
            prepared = _prepare(spec, st, shown, data)
            st = prepared
            if op.op == 'fewer':
                for dismissed in st.dismissed:
                    if dismissed.id in old and dismissed.id not in spec.keep:
                        dismissed.automatic = True
            if spec.op == 'add_one' and (op.count or 1) > 1:
                for _ in range((op.count or 1) - 1):
                    st = _prepare(spec, st, shown, data)
            if spec.op == 'keep':
                included = dict(st.day.include)
            specs.append((op, spec))
        elif op.op not in ('set_start', 'set_end', 'extend_evening'):
            failures.append({'op': op.op, 'reason': 'unresolved_target'})
            continue
        valid.append(op)
    if not valid and ops and (fallback := ops_from_text(text, turn)) and fallback != ops:
        return run_plan_edit(fallback, turn, settings, user_text=text)
    st.day.include = included
    requested_removals = set(old) - set(included)
    if any(o.op in ('fewer', 'remove', 'keep_only') for o in valid) and not any(o.op in ('more', 'add') for o in valid):
        st.day.counts = {p: sum(old[a].slot == p for a in included if a in old) for p in ('morning', 'afternoon')}
        st.day.addon = None
    stable = bool(valid) and all(o.op in ('set_start', 'set_end') or (o.op == 'extend_evening' and not o.target) for o in valid) and not specs
    if stable:
        st.day.keep_only = list(old)
        # 計画59：保持候補は必須条件にしない。新しい時間に入らない分は外せる。
        st.day.include = {}
    if unchanged_time_reply(shown, shown, ops, lang):
        # 既に間に合う行程を組み直すと、滞在時間などまで変わり得る。条件だけを更新する。
        result = shown.model_copy(deep=True)
        result.plan_state.conditions = st.conditions.model_copy(deep=True)
        result.plan_state.day.evening_until = st.day.evening_until
    else:
        result = plan(st, now, weather, data=data, lang=lang) if valid else shown.model_copy(deep=True)
    time_removals = set()
    if time_notes and (result.status != 'ok' or not activities(result) or not set(included) <= set(activities(result))):
        # 時間に収まる利用者の選択を優先し、外れたものは却下にしない。
        from itertools import combinations
        chosen = set(st.pinned.values()) | set(st.day.edit_protected or [])
        priorities = sorted(included, key=lambda a: a not in chosen)
        rebuilt = None
        subsets = [kept for size in range(len(priorities), -1, -1) for kept in combinations(priorities, size)]
        subsets.sort(key=lambda kept: (-len(set(kept) & chosen), -len(kept)))
        for kept in subsets:
            for area in (shown.area.id if shown.area else None, None):
                trial = st.model_copy(deep=True)
                trial.day.include = {a: included[a] for a in kept}
                trial.pinned = {p: a for p, a in trial.pinned.items() if a in kept}
                trial.day.counts = {}
                trial.day.edit_area = area
                candidate = plan(trial, now, weather, data=data, lang=lang)
                if candidate.status == 'ok' and activities(candidate) and set(kept) <= set(activities(candidate)):
                    rebuilt = candidate
                    break
            if rebuilt:
                break
        if rebuilt:
            result = rebuilt
            time_removals = set(old) - set(activities(result))
    if result.status != 'ok' and time_notes:
        protected = set(st.pinned.values()) | set(st.day.edit_protected or [])
        for aid in sorted(included, key=lambda a: (a in protected, -int(old[a].start.replace(':', '')) if a in old else 0)):
            if aid in protected:
                continue
            st.day.include.pop(aid, None)
            result = plan(st, now, weather, data=data, lang=lang)
            if result.status == 'ok':
                break
    options = []
    refusal_text = ''
    lunch_requested = any(o.op == 'set_lunch' for o in valid)
    scenic_lunch = lunch_requested and bool(re.search(r'景色|scenic|view', text, re.I))
    if lunch_requested:
        from app.usecases.planning.travel import travel_minutes
        anchor = next((data.activities[a].first_site for a in old), None)
        ranked = sorted(data.lunch_spots.values(), key=lambda x: travel_minutes(data, anchor, x.site_id)[0] if anchor else 0)
        if scenic_lunch:
            ranked = [x for x in ranked if x.value_tags.get('view', 0) or re.search(r'景色|眺|展望|海|view|scen', str(x.experience), re.I)]
        current_scenic = scenic_lunch and lunch and any(x.id == lunch.spot_id for x in ranked)
        for spot in ranked:
            if lunch and spot.id == lunch.spot_id:
                continue
            trial = st.model_copy(deep=True)
            trial.day.lunch_spot = spot.id
            trial.day.lunch_search_extra = 30
            candidate = plan(trial, now, weather, data=data, lang=lang)
            found = next((s.lunch for s in candidate.slots if s.lunch and s.lunch.spot_id == spot.id), None)
            from app.usecases.planning.lunch import on_route
            if candidate.status != 'ok' or not found or not set(included) <= set(activities(candidate)) or not on_route(candidate, spot, PlanContext.build(data, trial, now, weather)):
                continue
            options.append((found.name or spot.id, EditSpec(op='lunch', target=spot.id)))
            if ((scenic_lunch and not current_scenic and len(options) == 1)
                    or (not lunch and not any(s.lunch and s.lunch.spot_id for s in result.slots))):
                result = candidate
            if len(options) >= 2:
                break
        if not options:
            options.append(('Bring a packed lunch' if lang == 'en' else 'お弁当を持っていく', EditSpec(op='lunch', target='packed')))
    if lunch_requested and not specs and not time_notes:
        selected_lunch = next((s.lunch for s in result.slots if s.lunch and (s.lunch.spot_id or s.lunch.packed)), None)
        explicit_lunch = next((o for o in valid if o.op == 'set_lunch' and o.target), None)
        if not selected_lunch or (lunch and not explicit_lunch and (not scenic_lunch or current_scenic)):
            result = shown.model_copy(deep=True)
    baseline = shown.model_copy(deep=True)
    baseline.slots = [s for s in baseline.slots if not s.activity_id or s.activity_id in included]
    def base_for(spec):
        return baseline if spec.op in ('add', 'add_one', 'move', 'extend', 'shorten') else shown
    def satisfied(spec, after):
        return _satisfied(spec, base_for(spec), after, data)
    # 複数追加は、昼に一つ入っただけでも残りを同意済みの夕方まで試す。
    requested_more = sum(o.count or 1 for o in valid if o.op == 'more')
    if consent and requested_more and len(activities(result)) < len(activities(baseline)) + requested_more:
        trial = st.model_copy(deep=True)
        trial.day.evening_until = 1290
        trial.conditions.end_time.value = 1290
        candidate = plan(trial, now, weather, data=data, lang=lang)
        if (candidate.status == 'ok' and set(activities(baseline)) <= set(activities(candidate))
                and len(activities(candidate)) > len(activities(result)) and candidate.return_leg):
            h, m = map(int, candidate.return_leg.time.split(':'))
            until = ((h * 60 + m + 9) // 10) * 10
            trial.day.evening_until = until
            trial.conditions.end_time.value = until
            verified = plan(trial, now, weather, data=data, lang=lang)
            if verified.status == 'ok' and set(activities(candidate)) <= set(activities(verified)):
                result = verified
    # 追加が入らなければ既存の延長試行を使う。同意がある場合だけ自動で採用する。
    for op, spec in specs:
        if spec.op in ('add_one', 'add', 'move') and (not satisfied(spec, result) or (spec.op == 'add' and spec.target in old)):
            outcome = run_edit(spec, st, base_for(spec), now, weather, data, lang)
            options = outcome.options
            refusal_text = re.sub(r'\.([A-Z])', r'. \1', outcome.text) if lang == 'en' else outcome.text
            extension = next((s for _, s in options if s and s.op == 'extend'), None)
            if consent and extension:
                outcome = run_edit(extension, st, base_for(spec), now, weather, data, lang)
            candidate = outcome.payload
            if all(satisfied(other, candidate) for _, other in specs if other.op != 'add_one'):
                result = candidate
            elif outcome.status != 'applied' and result.status != 'ok' and not time_notes:
                # 計画52：名指しの追加が入らないときは、まとめて組んだ失敗の行程（no_plan）で一般の拒否文に
                # 置き換えない。その場所の理由（「丸池様は今の時間では入りません」）と確かめた案を残す。
                result = shown.model_copy(deep=True)
        if not satisfied(spec, result) or (spec.op == 'add_one' and len(activities(result)) - len(activities(baseline)) < (op.count or 1)):
            failures.append({'op': op.op, 'reason': 'time_window_or_gate'})
    from app.usecases.planning.edits import guard_rebuild
    guarded = guard_rebuild(shown, result, st, now, weather, data, lang, allowed_removals=requested_removals | time_removals)
    if guarded:
        result = guarded.payload
        refusal_text = guarded.text
        options = guarded.options
        failures += [{'op': o.op, 'reason': 'no_feasible_plan'} for o in valid]
    if result.status != 'ok' or (shown.area and result.area and shown.area.id != result.area.id and not time_notes):
        result = shown.model_copy(deep=True)
        failures += [{'op': o.op, 'reason': 'no_feasible_plan'} for o in valid]
    if lunch and result.status == 'ok' and not any(s.lunch and s.lunch.spot_id for s in result.slots):
        # 元のお昼だけが営業時間・移動に合わなくなったら、体験を保持して近くを探す。
        alternate = result.plan_state.model_copy(deep=True)
        alternate.day.lunch_spot = None
        alternate.day.lunch_search_extra = 30
        candidate = plan(alternate, now, weather, data=data, lang=lang)
        if candidate.status == 'ok' and set(activities(result)) <= set(activities(candidate)) and any(s.lunch and s.lunch.spot_id for s in candidate.slots):
            result = candidate
    changed = [(s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in result.slots] != [(s.activity_id, s.start, s.end, (s.lunch.spot_id, s.lunch.packed) if s.lunch else None) for s in shown.slots] or result.plan_state.conditions != shown.plan_state.conditions or (stable and result.plan_state.day.evening_until != shown.plan_state.day.evening_until)
    if lang == 'en':
        reply = '; '.join(n.rstrip('.') for n in time_notes) + ('.' if time_notes else '')
    else:
        reply = '、'.join([*(n.removesuffix('しました。') for n in time_notes[:-1]), *time_notes[-1:]])
    if changed:
        shortened = next((spec.target for _, spec in specs if spec.op == 'shorten' and spec.target in activities(result)), None)
        if shortened:
            slot = activities(result)[shortened]
            reply += (f'Shortened {title(slot, data, lang)} to {data.activities[shortened].dmin} minutes.' if lang == 'en' else f'{title(slot, data, lang)}を{data.activities[shortened].dmin}分の短いコースにしました。')
        elif set(activities(result)) != set(old) or (not time_notes and not lunch_requested):
            reply += (' ' if reply and lang == 'en' else '') + describe_change(shown, result, data, lang, 'remove' if any(o.op in ('remove', 'fewer') for o in valid) else 'time' if time_notes else None)
        if result.plan_state.day.evening_until and result.plan_state.day.evening_until != shown.plan_state.day.evening_until and not any(o.op == 'set_end' or (o.op == 'extend_evening' and o.time) for o in valid):
            until = result.return_leg.time if result.return_leg else clock(result.plan_state.day.evening_until)
            reply = re.sub(r'（帰着 [0-9:]+）| \(back at [0-9:]+\)| Back at [0-9:]+\.|帰着は[0-9:]+です。', '', reply)
            reply = (f'Extended your return to around {until}. ' if lang == 'en' else f'帰りを{until}ごろまで延ばしました。') + reply
        new_lunch = next((s.lunch for s in result.slots if s.lunch and s.lunch.spot_id), None)
        if lunch and new_lunch and lunch.spot_id == new_lunch.spot_id and any(o.op in ('fewer', 'remove', 'set_lunch') for o in valid):
            reply += f' Lunch stays at {data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name)}.' if lang == 'en' else (f'お昼の{lunch.name}は食事だけなのでそのままです。' if '温泉' in text else f'お昼は{lunch.name}のままです。')
        elif lunch and new_lunch and lunch.spot_id != new_lunch.spot_id:
            reply += f' Lunch moved to {new_lunch.name} to fit the route and opening hours.' if lang == 'en' else f'お昼は移動と営業時間に合う{new_lunch.name}に替えました。'
        elif new_lunch and any(o.op == 'set_lunch' for o in valid):
            reply += f' Lunch is at {new_lunch.name}, along your route.' if lang == 'en' else f'お昼を{new_lunch.name}にしました（行程の途中で寄れます）。'
        if lunch_requested and any(s.lunch and s.lunch.packed for s in result.slots) and not new_lunch:
            reply += ' Lunch will be a packed lunch.' if lang == 'en' else 'お昼はお弁当を持っていく形にしました。'
        evening = [title(s, data, lang) for s in result.slots if s.activity_id and s.after_sunset]
        if evening:
            for name in evening:
                if name in reply:
                    reply = reply.replace(name, name + (' (indoors, after sunset)' if lang == 'en' else '（屋内・日の入り後）'), 1)
            if not any(name in reply for name in evening):
                reply += ' After sunset: ' + ', '.join(evening) + ' (indoors).' if lang == 'en' else '日の入り後の' + 'と'.join(evening) + 'は屋内です。'
        if failures:
            context = PlanContext.build(data, result.plan_state, now, weather)
            added = len(set(activities(result)) - set(old))
            from app.usecases.planning.gates import evaluate, evening_ok
            remaining = [a for a in data.activities.values() if a.id not in activities(result) and (not result.area or data.site_of(a).area == result.area.id)]
            night = [a for a in remaining if not evaluate(a, context, rain_mode=result.mode == 'rain').block and evening_ok(a, context, context.base_end, context.base_end + (a.dmin or 60))]
            dismissed_night = [data.activities[d.id] for d in result.plan_state.dismissed if d.automatic and d.id in data.activities and evening_ok(data.activities[d.id], context, context.base_end, context.base_end + (data.activities[d.id].dmin or 60))]
            if consent and dismissed_night:
                for activity in dismissed_night[:2]:
                    restore = EditSpec(op='add', target=activity.id)
                    trial = _prepare(restore, result.plan_state, result, data)
                    trial.day.evening_until = 1290
                    trial.conditions.end_time.value = 1290
                    candidate = plan(trial, now, weather, data=data, lang=lang)
                    if candidate.status != 'ok' or not set(activities(result)) < set(activities(candidate)) or not _satisfied(restore, result, candidate, data):
                        continue
                    name = title(_Named(activity.id, activity.title), data, lang)
                    arrival = candidate.return_leg.time if candidate.return_leg else clock(trial.day.evening_until)
                    # 確かめた延長時間を操作にも保存する。
                    restore = EditSpec(op='extend', keep=list(activities(candidate)), until=int(arrival.split(':')[0]) * 60 + int(arrival.split(':')[1]))
                    reply = reply.replace('ごろまで延ばしました。', 'ごろまで延ばして、')
                    reply = re.sub(r'^(Extended your return to around [0-9:]+)\. ([A-Z])', lambda m: m[1] + ' and ' + m[2].lower(), reply)
                    options = [(f'Restore {name}' if lang == 'en' else name + 'を戻す', restore)]
                    result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=options[0][0], action=PlanAction(kind='edit', value=restore.dumps()))])
                    reply += (f' One more stop fits if you restore the removed {name} in the evening (back around {arrival}); restore it?' if lang == 'en' else f'もう1か所は、先ほど外した{name}を夕方に戻せば入ります（帰着 {arrival}ごろ）。戻しますか？')
                    break
            elif consent and not night:
                reply += (f' Only {added} ' + ('stop' if added == 1 else 'stops') + f' could be added: no other nearby indoor venue is open after sunset ({clock(context.sun.sunset)}).' if lang == 'en' else f'日の入り（{clock(context.sun.sunset)}）後に利用できる屋内施設がこの近くにほかに無いため、足せたのは{added}か所です。')
            else:
                reply += (f' Only {added} ' + ('stop' if added == 1 else 'stops') + f' could be added within {clock(context.start)}–{clock(context.end)}, including travel and opening hours.' if lang == 'en' else f'移動と営業時間を含めると{clock(context.start)}〜{clock(context.end)}に足せたのは{added}か所です。')
    else:
        reply = _failure_text(failures, shown, data, now, weather, lang)
        if refusal_text:
            reply = refusal_text + (' Choose an option below.' if lang == 'en' else '下の候補から選べます。')
        if any(o.op == 'set_lunch' for o in valid):
            reply = (f'Lunch is already at {data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name)}.' if lang == 'en' else f'お昼は{lunch.name}です。') if lunch else ('No reachable lunch spot is open in this window. You can bring a packed lunch.' if lang == 'en' else 'この時間に寄れるお昼の場所がないため、お弁当を持っていく案があります。')
        if lunch_requested and lunch:
            spot = data.lunch_spots[lunch.spot_id]
            name = spot.name.get(lang, lunch.name)
            reason = spot.experience.get(lang, '')
            reason = (reason or '').strip().rstrip('。.')
            reply = (f'Lunch stays at {name}' + (f' ({reason})' if reason else '') + '.' if lang == 'en' else f'お昼は{name}のままです' + (f'（{reason}）' if reason else '') + '。')
        if lunch_requested and not any(spec and spec.target != 'packed' for _, spec in options):
            reply += (' No other reachable experience lunch spot was found nearby; you can bring a packed lunch.' if lang == 'en' else 'この近くで体験と結びついたお昼の場所はほかに見つかりませんでした（お弁当を持っていく案もあります）。')
        result = shown.model_copy(deep=True)
        result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=label, action=PlanAction(kind='edit', value=s.dumps()) if s else PlanAction(kind='skip_question', key='edit')) for label, s in options] or [QuestionOption(label='Keep as is' if lang == 'en' else 'このままで', action=PlanAction(kind='skip_question', key='edit'))])
    explicit_lunch = next((o for o in ops if o.op == 'set_lunch' and o.target in data.lunch_spots), None)
    if explicit_lunch:
        selected = next((s.lunch.spot_id for s in result.slots if s.lunch and s.lunch.spot_id), None)
        if selected != explicit_lunch.target:
            name = data.lunch_spots[explicit_lunch.target].name.get(lang, explicit_lunch.target)
            reply = (f'{name} does not fit the current route and opening hours. Lunch stays as shown.' if lang == 'en'
                     else f'{name}は今の移動と営業時間に合わないため、お昼は表示中の場所のままです。')
    if already_notes and not valid:
        reply = (' ' if lang == 'en' else '').join(already_notes)
        result.question = None
    if lunch_requested and options and not result.question:
        result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=label, action=PlanAction(kind='edit', value=spec.dumps())) for label, spec in options if spec])
    # 時刻の変更には削除の案を出さない（計画52 task15：入らなければ新しい時間で組み直す）。
    if not changed and result.question and all(x.action.kind == 'skip_question' for x in result.question.options) and len(old) > 1 and not any(f['reason'] == 'no_shorter' for f in failures) and not any(o.op in ('more', 'add') for o in valid) and not time_notes and not any(o.op in ('set_start', 'set_end') for o in ops):
        # 何も変えられないときも、実際に成立した最小の削除案を一つ示す。
        protected = set(st.pinned.values()) | set(st.day.edit_protected or [])
        for aid in reversed(old):
            if aid in protected:
                continue
            alternative = EditSpec(op='remove', target=aid)
            candidate = plan(_prepare(alternative, shown.plan_state, shown, data), now, weather, data=data, lang=lang)
            if _satisfied(alternative, shown, candidate, data):
                result.question.options.insert(0, QuestionOption(label=('Remove ' + title(old[aid], data, lang)) if lang == 'en' else title(old[aid], data, lang) + 'を外す', action=PlanAction(kind='edit', value=alternative.dumps())))
                break
    wants_more = any(o.op in ('more', 'add') for o in valid)
    if wants_more and not any(o.kind or o.target for o in ops):
        options = [(label, spec) for label, spec in options if spec and spec.op not in ('remove', 'keep', 'replace')]
        if result.question:
            result.question.options = [o for o in result.question.options if o.action.kind == 'skip_question' or (o.action.kind == 'edit' and EditSpec.loads(o.action.value).op not in ('remove', 'keep', 'replace'))]
            if not result.question.options:
                result.question.options = [QuestionOption(label='Keep as is' if lang == 'en' else 'このままで', action=PlanAction(kind='skip_question', key='edit'))]
    if already_notes:
        result.plan_state.dismissed = st.dismissed
    result.plan_state.day.edit_area = None
    result.first_ok = False
    if not stable:
        result.addon_offer = None
    # 計画59：移動・時刻の変更では、外れた理由や帰着の文を省略しない。
    # それ以外の編集は、カード用に問いも含めて最大三文に収める。
    if lang == 'en':
        reply = re.sub(r'\.([A-Z])', r'. \1', reply)
    if not changed and not lunch_requested:
        first = re.split(r'(?<=。)|(?<=\.)\s+', refusal_text or reply)[0]
        choices = [(label, spec) for label, spec in options if spec][:2]
        if choices:
            offer = (' You can choose ' + ' or '.join(label for label, _ in choices) + '.' if lang == 'en' else '「' + '」か「'.join(label for label, _ in choices) + '」なら選べます。')
            if any(spec.op == 'extend' for _, spec in choices):
                # 確かめた延長の時刻があれば、その時刻を言う（計画39：「終わりを17:50まで延ばせば入れられます」）。
                until = re.search(r'終わりを([0-9:]+)まで延ばせば|extend the day until ([0-9:]+)', refusal_text or '')
                if until:
                    offer = (f' Extending the day until {until[2] or until[1]} would make it fit.' if lang == 'en' else f'終わりを{until[1] or until[2]}まで延ばせば入れられます。') + offer
                else:
                    offer = (' Extending the day would make it fit. ' if lang == 'en' else '帰りを延ばせば入れられます。') + offer
            reply = first + offer
        else:
            labels = [o.label for o in result.question.options if o.action.kind != 'skip_question'] if result.question else []
            reply = first + ((' You can choose ' + ' or '.join(labels[:2]) + '.') if lang == 'en' else '「' + '」か「'.join(labels[:2]) + '」なら選べます。') if labels else first
    if wants_more and not changed and not options and not guarded and not any(o.kind or o.target for o in ops):
        context = PlanContext.build(data, result.plan_state, now, weather)
        from app.usecases.planning.gates import evaluate
        remaining = [a for a in data.activities.values() if a.id not in old
                     and (not shown.area or data.site_of(a).area == shown.area.id)
                     and not evaluate(a, context, rain_mode=shown.mode == 'rain').block]
        if not remaining:
            reply = (f'All available places in this area already fit within {clock(context.start)}–{clock(context.end)}; there are no more to add.' if lang == 'en' else f'この地域で、この時間（{clock(context.start)}〜{clock(context.end)}）に入る場所はもう全部入っています。')
    sea_request = any(o.kind == 'sea' for o in ops)
    if not changed and sea_request:
        # 計画52：海の近くの追加が入らないときは、本当の理由（季節・営業か、時間と移動か）と確かめた案を言う。
        first, *tail = re.split(r'(?<=。)|(?<=\.)\s+', reply)
        sea_choices = [o.label for o in result.question.options if o.action.kind == 'edit'] if result.question else []
        if any(f.get('reason') == 'sea_closed' for f in failures):
            head = ('Places by the sea are closed for the season or not open on this day.' if lang == 'en'
                    else '海の近くの場所は、この時期・この日は季節や営業の条件で入れられません。')
        else:
            head = ('A coastal stop does not fit the travel time in this window.' if lang == 'en' else '海の近くの場所は、この時間では移動が合いません。')
            sea_target = next((o.target for o in valid if o.target in data.activities and near_sea(data.activities[o.target], data)), None)
            if sea_target:
                window_ctx = PlanContext.build(data, shown.plan_state, now, weather)
                name = title(_Named(sea_target, data.activities[sea_target].name(lang)), data, lang)
                head = (f'{name}, by the sea, does not fit in the current time window ({clock(window_ctx.start)}–{clock(window_ctx.end)}).' if lang == 'en'
                        else f'海の近くの{name}は、今の時間（{clock(window_ctx.start)}〜{clock(window_ctx.end)}）には入りません。')
        tail = [x.strip() for x in tail if x.strip()]
        if not sea_choices:
            tail = [('No other verified option fits, including a later return or another area; the current plan stays.' if lang == 'en'
                     else '帰りを延ばしたり地域を変えたりしても成立する案がないため、今のプランのままにしています。')]
        reply = head + (' ' if lang == 'en' else '') + (' ' if lang == 'en' else '').join(tail)
    if guarded and time_notes:
        reply = guarded.text
        if not result.question or not any(o.action.kind != 'skip_question' for o in result.question.options):
            result.question = Question(kind='edit', key='edit', text='', options=[QuestionOption(label='Keep as is' if lang == 'en' else 'このままで', action=PlanAction(kind='skip_question', key='edit'))])
        if any(o.op == 'set_end' for o in ops):
            end = clock(st.conditions.end_time.value or 0)
            names = (' / ').join(title(row, data, lang) for row in old.values())
            reply = (f'{names} cannot fit before {end}, including travel from the current departure. No shorter itinerary was verified; the displayed plan stays.' if lang == 'en'
                     else f'今の出発から{end}までには、移動を含めて{names}が入りません。短くしても成立する行程を確認できなかったため、表示中のプランを残しています。')
    recent = [e.get('reply', '') for e in shown.plan_state.edits[-3:]]
    recent += turn.recent_assistant[-3:] + [turn.prev_assistant, shown.change_note or '']
    single_fewer = len(old) == 1 and any(o.op == 'fewer' for o in ops) and not changed
    repeated = any(_reply_key(reply) == _reply_key(p) for p in recent if p)
    concrete = result.question and any(o.action.kind == 'edit' for o in result.question.options)
    if single_fewer or (wants_more and not changed and (not concrete or repeated) and not any(o.kind == 'sea' for o in ops)):
        from app.usecases.planning.gates import required_minutes
        candidates = sorted(data.activities.values(), key=lambda a: (
            bool(shown.area and data.site_of(a).area != shown.area.id), required_minutes(a), a.id))
        proposals = []
        wanted_tags = [x for o in valid for x in (o.kind or '').split(',') if x in ('mountain', 'wetland_forest', 'water', 'faith_history', 'food', 'onsen', 'snow', 'drive_cycle')] if wants_more else []
        tag_sets = [wanted_tags] + ([['wetland_forest']] if wanted_tags == ['mountain'] else [])
        used_tags = []
        for tag_set in tag_sets:
            used_tags = tag_set
            for activity in candidates:
                if activity.id in old or activity.id in {d.id for d in st.dismissed}:
                    continue
                if single_fewer and required_minutes(activity) >= required_minutes(data.activities[next(iter(old))]):
                    continue
                if not single_fewer and len(old) >= 4:
                    continue
                if tag_set and not {activity.primary_tag, activity.secondary_tag} & set(tag_set):
                    continue
                spec = EditSpec(op='replace', target=next(iter(old)), with_id=activity.id) if single_fewer else EditSpec(op='add', target=activity.id)
                trial = _prepare(spec, shown.plan_state, shown, data)
                trial.day.edit_area = shown.area.id if shown.area else data.site_of(activity).area
                candidate = plan(trial, now, weather, data=data, lang=lang)
                if not _satisfied(spec, shown, candidate, data) and wants_more:
                    trial.day.evening_until = 1290
                    trial.conditions.end_time.value = 1290
                    candidate = plan(trial, now, weather, data=data, lang=lang)
                    if _satisfied(spec, shown, candidate, data) and candidate.return_leg:
                        from app.usecases.planning.edits import minutes
                        spec = EditSpec(op='extend', until=minutes(candidate.return_leg.time), keep=list(activities(candidate)), counts=trial.day.counts)
                        replay = run_edit(spec, shown.plan_state, shown, now, weather, data, lang)
                        candidate = replay.payload
                shortened_ids = []
                if not single_fewer and not _satisfied(spec, shown, candidate, data):
                    shortened_ids = [a for a in old if data.activities[a].dmin and data.activities[a].dmax and data.activities[a].dmin < data.activities[a].dmax and a not in shown.plan_state.day.short_activities]
                    if shortened_ids:
                        trial.day.short_activities = list(dict.fromkeys([*trial.day.short_activities, *shortened_ids]))
                        candidate = plan(trial, now, weather, data=data, lang=lang)
                        if _satisfied(spec, shown, candidate, data) and candidate.return_leg:
                            from app.usecases.planning.edits import minutes
                            spec = EditSpec(op='extend', until=minutes(candidate.return_leg.time), keep=list(activities(candidate)), short_ids=shortened_ids, counts=trial.day.counts)
                            candidate = run_edit(spec, shown.plan_state, shown, now, weather, data, lang).payload
                if not activities(candidate) or not _satisfied(spec, shown, candidate, data):
                    continue
                name = title(activities(candidate)[activity.id], data, lang)
                duration = required_minutes(activity)
                duration_text = f'{duration // 60}時間' if duration % 60 == 0 else f'{duration}分'
                label = f'{name} ({duration} min)' if lang == 'en' else f'{name}（{duration_text}）'
                button = f'Add {name}' if lang == 'en' else f'{_short_name(name)}を足す'
                lead = ''
                if shortened_ids:
                    names = (' and ' if lang == 'en' else 'と').join(title(old[a], data, lang) for a in shortened_ids)
                    lead = (f'shorten {names}, and add ' if lang == 'en' else f'{names}を短くして、')
                    button = f'Shorten and add {name}' if lang == 'en' else f'短くして{_short_name(name)}を足す'
                if any(label in p for p in recent):
                    continue
                proposals.append((label, spec, button, lead))
                break
            if proposals:
                break
        if proposals:
            label, spec, button, lead = proposals[0]
            options = [(button, spec)]
            arrival = candidate.return_leg.time if candidate.return_leg else max((s.end for s in activities(candidate).values()), key=lambda v: int(v.replace(":", "")))
            result.question = Question(kind='edit', key='edit', text='', free_text=False, options=[QuestionOption(label=button, action=PlanAction(kind='edit', value=spec.dumps()))])
            if single_fewer:
                reply = (f'There is only one stop now. You can replace it with {label} for a shorter visit. Replace it?' if lang == 'en' else f'今は1か所だけです。短めにするなら、{label}に替えられます。替えますか？')
            elif consent and len(old) < 2 and not guarded and not shortened_ids:
                result = candidate
                changed = True
                reply = (f'Extended your return to {arrival} and {lead or "added "}{label}.' if lang == 'en' else f'帰りを{arrival}まで延ばして、{lead}{label}を入れました。')
            else:
                reply = (f'You can {lead or "add "}{label} (back at {arrival}). Add it?' if lang == 'en' else f'{lead}{label}を足せます（帰着 {arrival}）。入れますか？')
                if wanted_tags and used_tags != wanted_tags:
                    reply = _tag_fallback_note(wanted_tags, lang) + (' ' if lang == 'en' else '') + reply
                if consent and len(old) >= 2 and refusal_text:
                    first = re.split(r'(?<=。)|(?<=\.)\s+', refusal_text)[0]
                    reply = first + (' ' if lang == 'en' else '') + reply
        elif single_fewer:
            reply = ('There is only one stop now, and no shorter replacement fits this time window. You can change the departure time or area.' if lang == 'en' else '今は1か所だけです。この時間に入る短い代案がないため、出発時刻や地域を変える方法があります。')
        elif wants_more and concrete:
            choices = [o.label for o in result.question.options if o.action.kind == 'edit']
            reply = ('The verified option is ' + ' or '.join(choices) + '; it includes travel and opening hours. Shall I apply it?' if lang == 'en' else '移動と営業時間を確かめて成立した案は「' + '」か「'.join(choices) + '」です。この案で組み直しますか？')
        elif wants_more and wanted_tags:
            reply = _tag_none_note(wanted_tags, lang)
        elif wants_more:
            context = PlanContext.build(data, result.plan_state, now, weather)
            window = f'{clock(context.start)}–{clock(context.end)}' if lang == 'en' else f'{clock(context.start)}〜{clock(context.end)}'
            explanation = (f'Within {window}, no additional stop anywhere in the park fits travel, opening hours and seasonal access, even with a later return.' if lang == 'en' else f'今の時間（{window}）から帰りを延ばして公園全域を調べても、移動・営業時間・季節の通行条件に合う追加の立ち寄り先がありません。')
            reply = (refusal_text.split('。')[0] + '。' + explanation if guarded and lang == 'ja' else refusal_text.split('.')[0] + '. ' + explanation if guarded else explanation)
    if already_notes and not changed and not specs and not time_notes and not lunch_requested:
        # 頼まれた形にもうなっている。案のボタンは出さない（このままで良い）。
        reply = (' ' if lang == 'en' else '').join(already_notes)
        result.question = None
    lunch_failure = next((f['reason'] for f in failures if f['reason'].startswith('lunch_')), None)
    if lunch_failure:
        reason = {
            'lunch_light': ('Lunch cannot be shortened by the current planner.', '昼食だけの時間短縮はできません。'),
            'lunch_longer': ('Lunch duration is fixed in the current planner.', '今のプランでは昼食の長さが固定のため、昼食だけは延ばせません。'),
            'lunch_earlier': ('Lunch time is set by the activity order in the current planner.', '今のプランでは体験の順序に合わせて昼食時刻を決めるため、昼食だけは早められません。'),
            'lunch_local': ('The lunch data does not confirm which local dishes are served.', '昼食のデータでは地元料理の提供を確かめられないため、料理を指定して替えられません。'),
        }[lunch_failure]
        alternative = {
            'lunch_light': (' No verified light-meal alternative is available.', f'昼食は{lunch.name}のままです。軽食の候補は資料にありませんでした。' if lunch else '軽食の候補は資料にありませんでした。'),
            'lunch_longer': (' You could reduce an afternoon stop to leave more time for your meal.', '午後の立ち寄りを減らして食事に余裕を作る案があります。'),
            'lunch_earlier': (' You could reduce a morning stop to reach lunch sooner.', '午前の立ち寄りを減らして昼食に早めに向かう案があります。'),
            'lunch_local': (' You could ask the current lunch venue about its local dishes on the day.', '今のお昼の施設で、当日の地元料理を確認する案があります。'),
        }[lunch_failure][0 if lang == 'en' else 1]
        explanation = reason[0 if lang == 'en' else 1]
        reply = explanation + alternative
        result.question = None
    time_ack = unchanged_time_reply(shown, result, ops, lang)
    if time_ack:
        reply = time_ack
        result.question = None
        failures = [f for f in failures if f['reason'] != 'unresolved_or_unchanged_time']
    if stable and not guarded and not time_ack:
        from app.usecases.planning.change_notes import logistics_note
        reply = (' '.join(time_notes) + (' ' if time_notes else '') if lang == 'en' else ''.join(time_notes)) + logistics_note(shown, result, [], data, lang)
        result.question = None
        result.plan_state.day.keep_only = None
    elif not stable:
        reply = compact_edit_reply(reply, lang)
    previous = recent
    if lunch_requested and not changed and lunch and any(_reply_key(reply) == _reply_key(p) for p in previous if p):
        # 計画52：同じお昼の依頼の繰り返しは、出発時刻の一般の案ではなく、お昼の事情と選べる案で言い直す。
        name = data.lunch_spots[lunch.spot_id].name.get(lang, lunch.name) if lunch.spot_id in data.lunch_spots else lunch.name
        others = [label for label, spec in options if spec and spec.target != 'packed']
        if lang == 'en':
            variants = [f"I'm keeping lunch at {name}: it is the experience-linked lunch spot that fits your route and opening hours."
                        + (f" You can switch to {' or '.join(others)} below." if others else ' If you prefer, choose a packed lunch below.'),
                        f'{name} stays as your lunch stop.' + (f" Other verified choices: {' or '.join(others)}." if others else ' The only other verified choice is a packed lunch.')]
        else:
            variants = [f'お昼は{name}にしています。行程の途中で、移動と営業時間に合う体験つきのお昼の場所です。'
                        + (f"「{'」か「'.join(others)}」にも替えられます。" if others else 'お弁当にするなら下から選べます。'),
                        f'お昼の場所は{name}のままです。' + (f"確かめたほかの案は「{'」か「'.join(others)}」です。" if others else '確かめたほかの案はお弁当だけです。')]
        reply = next((v for v in variants if not any(_reply_key(v) == _reply_key(p) for p in previous if p)), reply)
    if lunch_failure and any(_reply_key(reply) == _reply_key(p) for p in previous if p):
        reply = alternative.strip() + (' ' if lang == 'en' else '') + explanation
    if not time_ack and not lunch_failure and not already_notes and any(_reply_key(reply) == _reply_key(p) for p in previous if p):
        reply = distinct_edit_reply(reply, next(p for p in previous if p and _reply_key(reply) == _reply_key(p)), lang)
    # 帰路だけが日の入りを越える場合も同じ注意を一度だけ表示する。
    context = PlanContext.build(data, result.plan_state, now, weather)
    if result.return_leg and int(result.return_leg.time.split(':')[0]) * 60 + int(result.return_leg.time.split(':')[1]) > context.sun.sunset and not any(n.rule_id == 'PLAN-EVENING' for n in result.day_checks):
        from app.schemas.plan import Notice
        from app.usecases.i18n import t
        result.day_checks.append(Notice(rule_id='PLAN-EVENING', level='check', what=t('note.evening', lang, sunset=clock(context.sun.sunset)), do=''))
    if any(f['reason'] == 'start_early' for f in failures):
        from app.usecases.i18n import t
        reply = t('err.start_early', lang)
        result.question = None
    if not changed:
        protected = set(shown.plan_state.pinned.values()) | set(shown.plan_state.day.edit_protected if shown.plan_state.day.edit_protected is not None else shown.plan_state.day.include)
        target = next((o.target for o in valid if o.op == 'replace' and o.target in old and (resolve(o.with_) or o.target in protected or old[o.target].pinned)), None)
        if target:
            explicit = next((o for o in valid if o.op == 'replace' and o.target == target and resolve(o.with_)), None)
            reply = (('The replacement does not fit the current travel times, opening hours and return time.' if lang == 'en' else '移動時間・営業時間・帰着時刻の条件に収まらないため、差し替えられません。') if explicit
                     else _failure_text([{'reason': 'no_matching_place', 'target': target}], shown, data, now, weather, lang))
            result.question = None
    if not changed and any(f.get('reason') == 'no_matching_place' and f.get('target') for f in failures):
        reply = _failure_text(failures, shown, data, now, weather, lang)
    failed = {f['op'] for f in failures}
    applied_ops = [o.op for o in valid if o.op not in failed] if changed else []
    if changed:
        for op in valid:
            added_count = len(set(activities(result)) - set(old))
            if op.op == 'more' and op.op in failed and added_count:
                applied_ops.append(f'more:{added_count}')
    if not changed:
        failures.extend({'op': o.op, 'reason': 'unchanged'} for o in valid if o.op not in failed)
    record = PlanEditResult(status='partial' if changed and failures else 'applied' if changed else 'offered' if result.question else 'unchanged', applied=applied_ops, not_applied=failures, reply=reply, changed=changed)
    if already_notes and not valid:
        reply = (' ' if lang == 'en' else '').join(already_notes)
    result.change_note = reply
    result.edit_result = record.model_dump()
    result.__pydantic_private__ = dict(result.__pydantic_private__ or {}, _edit_tool_log={'request': {'source': 'text' if read_ops else 'llm', 'ops': [o.model_dump(mode='json', by_alias=True, exclude_none=True) for o in ops]}, 'result': record.model_dump(exclude={'reply', 'changed'})})
    result.plan_state.edits.append(record.model_dump())
    result.plan_state.edits = result.plan_state.edits[-10:]
    push_edit(result.plan_state, 'ops', record.status, record.model_dump(), reply)
    turn.edit = EditOutcome('applied' if changed else 'offered', result, reply, 'ops', options)
    turn.payloads.append(result)
    return result


def plan_context_block(payload: PlanPayload, state: PlanState, data, *, now, weather, lang: str = 'ja') -> str:
    from app.usecases.i18n import t
    from app.usecases.planning.context import PlanContext
    from app.usecases.planning.gates import evaluate, evening_ok
    from app.usecases.planning.preferences import area_name
    from app.usecases.planning.scoring import base_score, weighted
    ctx = PlanContext.build(data, state, now, weather)
    en = lang == 'en'
    lines = ['## Current plan (edit_plan)' if en else '## 表示中のプラン（edit_plan）']
    # 計画54：「最初の場所」「午後の散策」は前の会話のプランではなく、この番号で読む（外した場所を答えていた）
    lines.append('"first stop", "the walk" etc. mean the numbered stops below, not earlier versions.' if en
                 else '「最初の場所」「午後の散策」などは下の番号のこと（前のプランではない）。')
    lines.append(f'{payload.date} / {("rain version / " if en else "雨の日版 / ") if payload.mode == "rain" else ""}{payload.departure.time if payload.departure else clock(ctx.start)} → {payload.return_leg.time if payload.return_leg else clock(ctx.end)} / ' + (f'day end {clock(ctx.base_end)}, sunset {clock(ctx.sun.sunset)}' if en else f'日の終わり {clock(ctx.base_end)}・日の入り {clock(ctx.sun.sunset)}') + f' / {area_name(data, payload.area.id, lang) if payload.area else ""}')
    origin = state.origin.label if state.origin else ('default origin' if en else '既定の出発地')
    if en and re.search(r'[ぁ-んァ-ヶ一-龥]', origin):
        origin = 'current location' if state.origin and state.origin.kind == 'here' else 'chosen origin'
    pace = state.day.pace or 'normal'
    transport = ('car' if state.conditions.has_car.value else 'public transport') if en else ('車' if state.conditions.has_car.value else '公共交通')
    lines.append(f'{origin} / {transport} / {state.conditions.party_size.value} ' + ('people / pace ' + pace if en else '人・ペース ' + {'slow': 'のんびり', 'normal': 'ふつう', 'full': 'しっかり'}[pace]))
    if payload.weather.available:
        lines.append((f'Rain probability {payload.weather.pop}%' if en else f'降水確率{payload.weather.pop}%') if payload.weather.pop is not None else '')
    n = 0
    for s in sorted(payload.slots, key=lambda s: int(s.start.replace(':', ''))):
        if s.activity_id:
            n += 1
            a = data.activities[s.activity_id]
            flags = [a.primary_tag, a.indoor_outdoor] if en else [t('tag.' + a.primary_tag, lang), '屋内' if a.indoor_outdoor == 'indoor' else '屋外']
            if s.pinned or s.activity_id in (state.day.edit_protected if state.day.edit_protected is not None else state.day.include) or s.activity_id in state.pinned.values():
                flags.append('user chosen' if en else '利用者が選んだ')
            lines.append(f'{n} {s.start}–{s.end} {a.name(lang) if en else s.title} [{",".join(flags)}]')
        elif s.lunch:
            lines.append(f'L {s.start}–{s.end} ' + ('Lunch ' if en else 'お昼 ') + (data.lunch_spots[s.lunch.spot_id].name.get(lang, '') if s.lunch.spot_id in data.lunch_spots else ('packed lunch' if en else 'お弁当')))
    if not en:
        lines.append('施設の状態は次の体験データを優先する。検索資料の別施設の状態と混同しない。駐車場・トイレの質問には、各施設について資料に明記された設備だけを短く答える。')
        for slot in payload.slots:
            a = data.activities.get(slot.activity_id)
            if a:
                hours = '・'.join(f"{h['open']}〜{h['close']}" for h in a.raw.get('operating_hours', []) if h.get('open') and h.get('close')) or '営業時間の指定なし'
                status = '営業中' if a.status == 'active' else a.status
            elif slot.lunch:
                hours = slot.lunch.hours or '営業時間の指定なし'
                status = '営業中'
            else:
                continue
            lines.append(f'{slot.title}：{status}（資料の営業時間：{hours}）')
    candidates = []
    restored = set()
    # 外した施設は延長への同意があるときだけ、最大二回の試し組みで復帰可能か確かめる。
    if state.day.evening_until:
        from app.usecases.planning.engine import plan
        for removed in state.dismissed[:2]:
            if not removed.automatic or removed.id not in data.activities or removed.id in activities(payload):
                continue
            spec = EditSpec(op='add', target=removed.id)
            trial = _prepare(spec, state, payload, data)
            trial.day.evening_until = 1290
            trial.conditions.end_time.value = 1290
            candidate = plan(trial, now, weather, data=data, lang=lang)
            if _satisfied(spec, payload, candidate, data):
                restored.add(removed.id)
    for a in data.activities.values():
        if a.id in {d.id for d in state.dismissed if not d.automatic} or a.id in activities(payload) or (payload.area and data.site_of(a).area != payload.area.id and a.id not in restored):
            continue
        from dataclasses import replace
        if a.id not in restored and evaluate(a, replace(ctx, dismissed=frozenset()), rain_mode=payload.mode == 'rain').block:
            continue
        candidates.append((weighted(base_score(a, ctx), 0), a))
    candidates.sort(key=lambda x: (x[1].id in restored, x[0]), reverse=True)
    if candidates:
        lines.append(('Candidates: ' if en else '足せる候補：') + ' / '.join(a.name(lang) + ((' (removed)' if en else '（外した）') if a.id in {d.id for d in state.dismissed} else '') for _, a in candidates[:3]))
    night = [a for a in data.activities.values() if (not payload.area or data.site_of(a).area == payload.area.id) and evening_ok(a, ctx, ctx.base_end, ctx.base_end + (a.dmin or 60))]
    if state.day.evening_until or ctx.base_end < ctx.end or night:
        lines.append('After day end: open indoor town/coast venues only.' if en else '日の終わり後は、営業中の屋内施設（町・海沿い）だけ。')
    if payload.edit_result:
        last = payload.edit_result.get('reply', '')
        if en and re.search(r'[ぁ-んァ-ヶ一-龥]', last):
            last = payload.edit_result.get('status', '') + ': ' + ', '.join(payload.edit_result.get('applied', []))
        lines.append(('Last edit: ' if en else '直前の直し：') + last)
    return '\n'.join(lines)[:1400 if en else 700]


def run_plan_edit(ops, turn, settings=None, *, user_text=''):
    """条件と直しが同時に言われた場合も、両方の結果を返す。"""
    from app.crud.activity_store import get_planning_data
    from app.usecases.planning.condition_phrases import read_conditions
    from app.usecases.planning.condition_request import natural_condition_note
    shown = turn.latest or turn.plan_payload
    result = _run_plan_edit(ops, turn, settings, user_text=user_text)
    if (any(o.op == 'more' and o.when in ('morning', 'afternoon') for o in ops)
            and result.edit_result and not result.edit_result['changed']):
        from app.usecases.planning.context import PlanContext
        from app.usecases.planning.dates import JST
        ctx = PlanContext.build(get_planning_data(settings), result.plan_state, turn.now or datetime.now(JST), turn.weather)
        window = f'{clock(ctx.start)}–{clock(ctx.end)}'
        from app.usecases.i18n import t
        rain_note = t('edit.rain', turn.lang, target='Another experience' if turn.lang == 'en' else 'もう1つ')
        needs_rain = shown.mode == 'rain' and not (result.change_note or '').startswith(rain_note)
        if needs_rain or (shown.mode != 'rain' and window not in (result.change_note or '')):
            prefix = (rain_note + (' ' if turn.lang == 'en' else '') if needs_rain else
                      f'Another stop does not fit within the current time window ({window}). ' if turn.lang == 'en'
                      else f'今の時間（{window}）には、もう1か所は入りません。')
            result.change_note = prefix + (result.change_note or '')
            result.edit_result['reply'] = result.change_note
            push_edit(result.plan_state, 'ops', result.edit_result['status'], result.edit_result, result.change_note)
            if turn.edit:
                turn.edit.text = result.change_note
    values = read_conditions(user_text or turn.user_text)
    if shown and values:
        note = natural_condition_note(result, shown, values, get_planning_data(settings), turn.lang)
        if note and note != result.change_note:
            result.change_note = note + (' ' if turn.lang == 'en' else '') + (result.change_note or '')
            if result.edit_result:
                result.edit_result['reply'] = result.change_note
            if turn.edit:
                turn.edit.text = result.change_note
    return result
