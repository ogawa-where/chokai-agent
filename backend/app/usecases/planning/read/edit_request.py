"""編集の依頼を発話から読む（操作の型と、文から操作を取り出す関数）。実行は run/plan_edit.py。"""
import re
import unicodedata
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from app.usecases.planning.core.dates import parse_time_text, sun_times
from app.usecases.planning.core.plan_view import activities, clock, period
from app.usecases.planning.core.turn_args import EditSpec, PlanTurn
from app.usecases.planning.read.date_proposals import looks_like_time_proposal
from app.usecases.planning.read.day_shape import day_shape_actions
from app.usecases.planning.read.edit_parse import (
    EditContext,
    edit_target,
    explicit_operation,
    is_plan_question,
    is_plan_reflection,
    mentioned_activities,
    mentioned_tags,
    mentions,
    parse_edit,
    removal_requested,
    wish_activities,
    wish_choices,
    wish_word,
)
from app.usecases.planning.read.edit_remove import negated_removal
from app.usecases.planning.read.edit_restore import restore_request
from app.usecases.planning.read.request_kind import lunch_request
from app.usecases.planning.read.wish_kind import kind_wish
from app.usecases.question_intent import topic

# count_morning / count_afternoon の「morning」「afternoon」部分（一日の形の件数の指定）
# 発話を節に分ける（外して／各操作の動詞の前の読点）
# 「and」は次に操作の語が続くときだけ切る（「add salmon and a waterfall」の「a waterfall」は入れたい物の続き）
_NEXT_OP = r'(?:then\s+)?(?:please\s+)?(?:don.?t|do not|never|no|not|remove|add|drop|skip|move|replace|swap|keep|include|put|make|extend|shorten|start|end|finish|leave|take|change|switch|fit|stay|go|visit|i|let|can|could|also|have)\b'
SENTENCES = rf'[。．!?！？;；、,]|(?<=\.)(?=\s)|\bbut\b|\band\b(?=\s+{_NEXT_OP})|(?<=外して)(?=.+(?:入れて|足して|追加))|(?<=はずして)(?=.+(?:入れて|足して|追加))'
CLAUSES = r'[。;；]|(?<=外して)[、 ]*|(?<=入れて)(?=.*(?:外して|はずして|消して|削って|抜いて|除いて|やめて))|(?:、|,|\band\b)(?=\s*(?:remove|add|move|replace|keep))'
COUNT_PERIODS: dict[str, Literal['morning', 'afternoon']] = {'morning': 'morning', 'afternoon': 'afternoon'}

OpName = Literal['add', 'remove', 'replace', 'move', 'set_start', 'set_end', 'extend_evening', 'more', 'fewer', 'set_lunch', 'keep_only']


class PlanEditOp(BaseModel):
    op: OpName
    target: str | None = None
    with_: str | None = Field(default=None, alias='with')
    kind: str | None = None
    when: Literal['morning', 'afternoon', 'evening'] | None = None
    time: str | None = None
    count: int | None = Field(default=None, ge=1, le=3)
    proposal: SkipJsonSchema[EditSpec | None] = None
    model_config = ConfigDict(populate_by_name=True)


class PlanEditResult(BaseModel):
    status: Literal['applied', 'partial', 'offered', 'refused', 'unchanged']
    applied: list[str] = Field(default_factory=list)
    not_applied: list[dict] = Field(default_factory=list)
    reply: str
    changed: bool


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
            or re.search(_REMOVE_WORDS, t, re.I) or removal_requested(t, data) or re.search(r'[?？]|何|どう|\b(?:what|how|which|should)\b', t)):
        return None
    tags = mentioned_tags(re.sub(r'hot[ -]?springs?', 'onsen', t))  # "spring" を水の語に数えない
    if not tags or mentions(t, data):
        return None
    return tags, bool(re.search(r'最初|first', m.group(), re.I))


def absent_kind_removal(text, shown, data):
    """「温泉なしで」：外す対象の種類が、もうプランに入っていないとき、その種類のタグ。"""
    t = unicodedata.normalize('NFKC', text).casefold()
    if not shown or not (re.search(_REMOVE_WORDS, t, re.I) or removal_requested(t, data)) or negated_removal(t) or re.search(r'[?？]|何|どう', t):
        return None
    tags = mentioned_tags(re.sub(r'hot[ -]?springs?', 'onsen', t))  # "spring" を水の語に数えない
    if not tags or mentions(t, data):
        return None
    if any({data.activities[r.activity_id].primary_tag, data.activities[r.activity_id].secondary_tag} & set(tags)
           for r in activities(shown).values() if r.activity_id in data.activities):
        return None
    return tags


def late_consent(text):
    return bool(re.search(r'(?:帰る?|帰り[がは]?)?遅くなって(?:も)?(?:良い|いい|大丈夫|構わない)|暗くなっても(?:平気|大丈夫|いい)|夜まで|遅くなっても|延ばして|伸ばして|(?:stay )?out late|don.t mind (?:being|getting back) late|late is fine|(?:getting |get )back (?:late|later) is (?:okay|ok|fine)|(?:fine|okay|ok) if we get back later|extend', text, re.I))


def from_spec(spec):
    return PlanEditOp(proposal=spec if ((spec.op == 'extend' and spec.until is not None) or (spec.op == 'shorten' and spec.target) or bool(spec.counts)) else None, op={'add_one': 'more', 'extend': 'extend_evening', 'shorten': 'set_end', 'keep': 'keep_only', 'lunch': 'set_lunch'}.get(spec.op, spec.op), target=','.join(spec.keep) if spec.op in ('keep', 'extend') and spec.keep else spec.target, with_=spec.with_id, kind=','.join(spec.tags) or ('other' if spec.op == 'replace' and not spec.with_id else None), when=spec.when if spec.when != 'any' else None, time=clock(spec.until) if spec.until is not None else None)


_NO_LUNCH = re.compile(
    r'(?:お昼|昼食|昼ご飯|昼ごはん|昼|ランチ)(?:は|を|も)?\s*(?:いらない|いりません|要らない|要りません|不要|なし|抜き|食べない|とらない|とりません|省い|なくて(?:いい|大丈夫))'
    r'|\b(?:no lunch|skip (?:the |a )?lunch|skipping lunch|without (?:a )?lunch|(?:don.t|do not) need (?:a )?lunch|no need for lunch|(?:drop|remove|cut) (?:the )?lunch)\b')


_CONTINUE = object()  # 段が結果を返さずに次の段へ進むときの印（None も正当な結果なので別に持つ）


class _OpsRun:
    """ops_from_text の各段が共有する入力と途中の値。段が書いた値を、あとの段が読む。"""

    def __init__(self, user_text: str, turn: PlanTurn) -> None:
        self.user_text = user_text
        self.turn = turn
        self.clause: Any = None
        self.current: Any = None
        self.data: Any = None
        self.op: Any = None
        self.shown: Any = None
        self.target: Any = None
        self.text: Any = None
        self.when: Any = None


def _ops_clauses_and_special(r: _OpsRun) -> Any:
    """文を句に分けて別々に読む再帰、境目・無い種類・昼・時間帯などの決まった言い回しを読む。"""
    from app.catalog.activity_store import get_planning_data
    clause, current, data, op, shown, target, text, turn, user_text, when = r.clause, r.current, r.data, r.op, r.shown, r.target, r.text, r.turn, r.user_text, r.when
    shown = turn.latest or turn.plan_payload
    if not shown or shown.status != 'ok':
        return []
    data = get_planning_data()
    text = unicodedata.normalize('NFKC', user_text).casefold()
    if turn.ask_only or is_plan_question(text) or is_plan_reflection(text):
        return []
    # Read independent requests separately, including those following a special pattern.
    clauses = [c.strip() for c in re.split(SENTENCES, text) if c.strip()]
    if len(clauses) > 1 and (sum(explicit_operation(c) for c in clauses) >= 2
                             or re.search(r'[。．!?！？;；]|(?<=\.)(?=\s)', text)):
        combined: list[PlanEditOp] = []
        for clause in clauses:
            combined.extend(op for op in ops_from_text(clause, turn) if op not in combined)
        _add_wishes(clauses, combined, turn, data, shown)  # 「温泉を外して、鮭を入れて」「鮭を入れて、温泉を外して」の入れる側
        if combined:
            return combined
    back = restore_request(text, shown, data)  # 「やっぱり温泉を戻して」：外した体験は、新しい追加として入れ直す
    if back:
        return [PlanEditOp(op='add', target=back)]
    req = boundary_request(text, data)
    if req:
        tags, first = req
        ordered = sorted(activities(shown).values(), key=starts)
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
    named_new = [a for a in mentioned_activities(text, data) if a not in activities(shown)]  # 「元滝を入れて」は滝の種類ではなく、その体験
    if re.search(r'滝|\b(?:waterfalls?|falls)\b', text) and re.search(r'足|追加|入れ|\b(?:add|include)\b', text) and not named_new:
        return [PlanEditOp(op='add', kind='waterfall')]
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
    r.clause = clause
    r.current = current
    r.data = data
    r.op = op
    r.shown = shown
    r.target = target
    r.text = text
    r.when = when
    return _CONTINUE


def _ops_conditions(r: _OpsRun) -> Any:
    """昼・ゆっくり・件数・入れ替えなど、言い回しごとの操作を読む。"""
    clause, current, data, op, shown, target, text, turn, user_text, when = r.clause, r.current, r.data, r.op, r.shown, r.target, r.text, r.turn, r.user_text, r.when
    out = []
    if re.search(r'減ら|少なく|絞って|多すぎる|ゆとりを|ゆったりにしたい|詰まっている|詰め込みすぎ|\bfewer\b|cut (?:down )?(?:the number of (?:places|stops)|a bit|back)|a bit less|drop one|trim the plan|make it (?:lighter|less packed)|too many places|scale back|remove one stop|remove the last detour', text):
        out.append(PlanEditOp(op='fewer'))
    if re.search(r'もっと(?:いっぱい|たくさん|色々|多く|.*行きたい)|行き先を増や|回りたい|more (?:places|stops|destinations)|squeeze in (?:a couple )?more|visit more', text):
        out.append(PlanEditOp(op='more', count=2 if re.search(r'いっぱい|たくさん|a couple', text) else 1))
    if late_consent(text):
        out.insert(0, PlanEditOp(op='extend_evening'))
    if re.search(r'(?:昼食|お昼).*(?:考えて|どこで食べる[？?]|決めて|景色のいいところで)', text) or lunch_request(user_text):
        out.append(PlanEditOp(op='set_lunch'))
    if re.search(r'work in.*(?:sea|coast)|海の近くも寄りたい', text):
        out.append(PlanEditOp(op='add', kind='sea'))
    if re.search(r'見送って.*代わりに', text):
        skipped = re.split(r'は?今回は見送って', text)[0]
        named = mentions(skipped, data, edit_context(shown, turn))
        target = next((a for a in named if a in activities(shown)), None)
        if not target and re.search(r'馬|horse', skipped, re.I):
            target = next((a for a in activities(shown) if '馬' in data.activities[a].title), None)
        if target:
            out.append(PlanEditOp(op='replace', target=target, kind='other'))
    shorter = (re.search(r'\b(?:swap|replace|change|switch)\s+(.+?)\s+(?:for|with)\s+(?:something|one|a|an)?\s*(?:much\s+)?(?:shorter|quicker|briefer)', text)
               or re.search(r'(.+?)を(?:もっと)?(?:短い|短め|時間のかからない|さっと見られる)(?:もの|体験|の|ところ)?に(?:替えて|換えて|変えて)', text))
    if shorter:
        short_target = edit_target(shorter.group(1), edit_context(shown, turn), data)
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
    for clause in re.split(CLAUSES, text):
        spec = None if out and any(o.kind in ('sea', 'other', 'indoor', 'shorter') for o in out) else parse_edit(clause, edit_context(shown, turn), data, turn.lang)
        if spec is None and any(o.op == 'remove' for o in out) and mentioned_tags(clause) and re.search(r'[123１２３]つ|[123１２３]か所|足して|追加', clause):
            count = re.search(r'[123１２３]', clause)
            out.append(PlanEditOp(op='add', kind=','.join(mentioned_tags(clause)), count=int(count.group()) if count else 1))
        if spec and not (spec.op in ('extend', 'shorten', 'add_one') and any(o.op in ('fewer', 'more', 'extend_evening', 'set_start', 'set_end') for o in out)):
            op = _kind_word_op(clause, from_spec(spec), data)
            if op and op not in out:
                out.append(op)
    _add_wishes(re.split(CLAUSES, text), out, turn, data, shown)  # 「温泉を外して鮭に関するものを入れて」の入れる側：候補から1つに決まるなら入れる（決まらないときは unmatched_wishes が言う）
    if not out and removal_requested(text, data):
        # プランに無い場所を外す依頼は、会話の間は入れない扱いにする。
        absent = [a for a in mentioned_activities(text, data) if a not in activities(shown)]
        if absent:
            out.append(PlanEditOp(op='remove', target=absent[0]))
    if not out:
        if parsed and looks_like_time_proposal(user_text, sun_times(shown.date)):
            out.append(PlanEditOp(op='set_start' if parsed[0] is not None else 'set_end', time=user_text))
        for key, value in day_shape_actions(user_text, data, shown.plan_state, {f'{s.slot}#{i}': a for i, (a, s) in enumerate(activities(shown).items())}):
            if key.startswith('count_'):
                when = COUNT_PERIODS.get(key[6:])
                current = sum(not when or s.slot == when for s in activities(shown).values())
                delta = 1 if value == '+1' else -1 if value == '-1' else int(cast(str | int, value)) - current
                if delta:
                    out.append(PlanEditOp(op='more' if delta > 0 else 'fewer', count=min(3, abs(delta)), when=when))
    return out
    r.clause = clause
    r.current = current
    r.op = op
    r.target = target
    r.when = when
    return _CONTINUE


def ops_from_text(user_text: str, turn: PlanTurn) -> list[PlanEditOp]:
    """ユーザーの文から、表示中のプランへの編集操作（PlanEditOp）の並びを取り出す。"""

    r = _OpsRun(user_text, turn)
    result = _ops_clauses_and_special(r)
    if result is not _CONTINUE:
        return result
    return _ops_conditions(r)


def edit_context(shown, turn):
    return EditContext(shown_ids=list(activities(shown)), shown_titles={a: s.title for a, s in activities(shown).items()}, prev_assistant=turn.prev_assistant, prev_user=turn.prev_user,
                       periods={a: period(s, 'en') for a, s in activities(shown).items()})


def starts(row):
    return int(row.start.replace(':', ''))


def _kind_word_op(clause: str, op: PlanEditOp, data) -> PlanEditOp | None:
    """「神社を入れて」「海に関するものを入れて」のような種類の語の追加（タグで選ぶ more）は、語に当たる体験が1つならその追加にする。
    無い・複数あるときは操作にしない（語から離れた体験を入れず、unmatched_wishes が言う・聞き返す）。"""
    found = kind_wish(clause, data) if op.op == 'more' else None
    if found is None:
        return op
    return PlanEditOp(op='add', target=found[1][0], when=op.when) if len(found[1]) == 1 else None


def _wished_add(clause: str, turn, data, shown) -> list[PlanEditOp]:
    """「鮭に関するものを入れて」の入れたい体験が候補から1つに決まり、プランにまだ無いなら、その追加（決まらないときは空）。"""
    word = wish_word(clause)
    if not word or mentioned_tags(clause):
        return []
    placed = activities(shown)
    return [PlanEditOp(op='add', target=aid) for _, aid in wish_activities(word, edit_context(shown, turn), data) if aid and aid not in placed]


def _add_wishes(clauses, ops: list[PlanEditOp], turn, data, shown) -> None:
    """外す操作があるとき、各節の「◯◯を入れて」から決めた追加を足す（同じ体験の追加が既にあれば足さない）。"""
    if any(o.op == 'remove' for o in ops):
        for clause in clauses:
            added = {o.target for o in ops if o.op == 'add'}
            ops.extend(op for op in _wished_add(clause, turn, data, shown) if op.target not in added)


def unmatched_wishes(text: str, ops: list[PlanEditOp], turn, shown, data, *, alone: bool = False) -> list[tuple[str, str]]:
    """外す操作のあとの「◯◯を入れて」で、入れなかったものを黙って捨てないための一覧。
    ('missing', 語)=当たる体験を1つに決められなかった、('present', 体験ID)=もうプランに入っている、
    ('wished', 体験ID)=決めた体験（入ったかどうかは実行の結果で確かめる）、('ask', '語|ID,ID…')=複数の候補があり聞き返す。
    外す操作が無いときは、操作が1つも読めなかった依頼（alone）だけを見る。"""
    if not (alone or any(o.op == 'remove' for o in ops)):
        return []
    ctx = edit_context(shown, turn)
    out: list[tuple[str, str]] = []
    folded = unicodedata.normalize('NFKC', text).casefold()
    for sentence in re.split(SENTENCES, folded):
        for clause in re.split(CLAUSES, sentence):
            word = wish_word(clause)
            kind = kind_wish(clause, data)
            if kind and len(kind[1]) != 1:  # 神社・海：語に当たる体験が無い・複数ある
                out.append(('missing', word) if not kind[1] else ('ask', f'{word}|{",".join(kind[1][:3])}'))
                continue
            if not word or mentioned_tags(clause):
                continue
            for part, aid in wish_activities(word, ctx, data):
                if aid is None and (choices := wish_choices(part, ctx, data)):  # カヌー・馬：複数ある
                    out.append(('ask', f'{part}|{",".join(choices[:3])}'))
                else:
                    out.append(('missing', part) if aid is None else ('present' if aid in ctx.shown_ids else 'wished', aid))
    return out
