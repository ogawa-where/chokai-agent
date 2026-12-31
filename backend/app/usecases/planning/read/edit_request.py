"""編集の依頼を発話から読む（操作の型と、文から操作を取り出す関数）。実行は run/plan_edit.py と edit_* の段。"""

import re
import unicodedata
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

from app.usecases.dialogue.question_intent import topic
from app.usecases.planning.core.dates import MORNING_ONLY, MORNING_ONLY_EN, parse_time_text, sun_times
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
    narrow_to_kind,
    parse_edit,
    removal_requested,
    wish_activities,
    wish_choices,
    wish_noun,
    wish_word,
)
from app.usecases.planning.read.edit_remove import negated_removal
from app.usecases.planning.read.edit_restore import restore_request
from app.usecases.planning.read.edit_swap import swap_ops
from app.usecases.planning.read.lunch_place import lunch_spot_ids
from app.usecases.planning.read.matching import mention_fold
from app.usecases.planning.read.request_kind import is_question, lunch_request
from app.usecases.planning.read.wish_kind import kind_wish

# 発話を節に分ける（外して／各操作の動詞の前の読点）
# 「and」は次に操作の語が続くときだけ切る（「add salmon and a waterfall」の「a waterfall」は入れたい物の続き）
_NEXT_OP = r"(?:then\s+)?(?:please\s+)?(?:don.?t|do not|never|no|not|remove|add|drop|skip|move|replace|swap|keep|include|put|make|extend|shorten|start|end|finish|leave|take|change|switch|fit|stay|go|visit|i|let|can|could|also|have)\b"
SENTENCES = rf"[。．!?！？;；、,]|(?<=\.)(?=\s)|\bbut\b|\band\b(?=\s+{_NEXT_OP})|(?<=外して)(?=.+(?:入れて|足して|追加))|(?<=はずして)(?=.+(?:入れて|足して|追加))|(?:(?<=[しれえい]て)|(?<=たい))(?=(?:お昼|昼食|ランチ|昼ご飯|昼ごはん|出発|終わり|帰り|帰着))"
CLAUSES = r"[。;；]|(?<=外して)[、 ]*|(?<=入れて)(?=.*(?:外して|はずして|消して|削って|抜いて|除いて|やめて))|(?:、|,|\band\b)(?=\s*(?:remove|add|move|replace|keep))"
# count_morning / count_afternoon の「morning」「afternoon」部分（一日の形の件数の指定）
COUNT_PERIODS: dict[str, Literal["morning", "afternoon"]] = {"morning": "morning", "afternoon": "afternoon"}

OpName = Literal[
    "add",
    "remove",
    "replace",
    "move",
    "set_start",
    "set_end",
    "extend_evening",
    "more",
    "fewer",
    "set_lunch",
    "keep_only",
]


class PlanEditOp(BaseModel):
    op: OpName
    target: str | None = None
    with_: str | None = Field(default=None, alias="with")
    kind: str | None = None
    when: Literal["morning", "afternoon", "evening"] | None = None
    time: str | None = None
    count: int | None = Field(default=None, ge=1, le=3)
    proposal: SkipJsonSchema[EditSpec | None] = None
    model_config = ConfigDict(populate_by_name=True)


class PlanEditResult(BaseModel):
    status: Literal["applied", "partial", "offered", "refused", "unchanged"]
    applied: list[str] = Field(default_factory=list)
    not_applied: list[dict] = Field(default_factory=list)
    reply: str
    changed: bool


_BOUNDARY = r"最後|最初|帰りに|帰りは|帰り道|帰りがけ|\b(?:last|first|at the end|on the way (?:back|home)|before (?:heading |going )?(?:back|home))\b"


_BOUNDARY_INTENT = r"して|したい|にしたい|寄りたい|よりたい|入りたい|行きたい|入れて|\b(?:put|make|move|end|finish|stop|visit|go|want|like to|would like|d like|have|fit|add|save|keep)\b"


_PERIOD_WORDS = r"午前|午後|夕|朝|\b(?:morning|afternoon|evening)\b"


def boundary_request(text, data):
    """「温泉は最後にして」「帰りに温泉よりたい」「put hot springs last」：種類を最後（最初）に置く依頼。
    (種類のタグ, 最初か) を返す。場所の名指し・時間帯・外す依頼・問いは含めない。"""
    t = unicodedata.normalize("NFKC", text).casefold()
    m = re.search(_BOUNDARY, t, re.I)
    if (
        not m
        or not re.search(_BOUNDARY_INTENT, t, re.I)
        or re.search(_PERIOD_WORDS, t, re.I)
        or removal_requested(t, data)
        or re.search(r"[?？]|何|どう|\b(?:what|how|which|should)\b", t)
    ):
        return None
    tags = mentioned_tags(re.sub(r"hot[ -]?springs?", "onsen", t))  # "spring" を水の語に数えない
    if not tags or mentions(t, data):
        return None
    return tags, bool(re.search(r"最初|first", m.group(), re.I))


def absent_kind_removal(text, shown, data):
    """「温泉なしで」：外す対象の種類が、もうプランに入っていないとき、その種類のタグ。"""
    t = unicodedata.normalize("NFKC", text).casefold()
    if (
        not shown
        or not removal_requested(t, data)
        or negated_removal(t)
        or re.search(r"[?？]|何|どう", t)
        or _NO_LUNCH.search(t)
    ):
        return None
    tags = mentioned_tags(re.sub(r"hot[ -]?springs?", "onsen", t))  # "spring" を水の語に数えない
    if not tags or mentions(t, data):
        return None
    placed = [r.activity_id for r in activities(shown).values() if r.activity_id in data.activities]
    if narrow_to_kind(
        t,
        tags,
        [a for a in placed if {data.activities[a].primary_tag, data.activities[a].secondary_tag} & set(tags)],
        data,
    ):
        return None  # 種類の語（海）は、語に当たる体験が入っているときだけ「入っている」
    return tags


# 「カヌーを外して」の「カヌー」（外す言い方の前の語）。「それ」「最後の」「午後の」などの指し方・時間帯・昼食の語は体験の名前ではない
_REMOVE_NOUN = (
    r"([^\s、。,.!?！？]{2,12}?)(?:を|は|も)?(?:外して|外したい|はずして|はずしたい|抜いて|消して|やめて|やめたい|削って|カットして)"
    r"|\b(?:remove|drop|skip|delete|take\s+out|get\s+rid\s+of|cut)\s+(?:the\s+|a\s+|an\s+|my\s+|that\s+)?([a-z][a-z-]*(?:\s+[a-z-]+){0,2}?)(?=\s+(?:please|from|and|now)\b|[.!,]|$)"
)
_NOT_A_NOUN = r"^(?:それ|これ|あれ|その|この|あの|ここ|そこ|全部|すべて|最後|最初|午前|午後|夕方|朝|夜|昼|お昼|昼食|ランチ|もの|やつ|体験|場所|it|that|this|one|them|all|everything|the last|the first)"


def absent_noun_removal(text, shown, data):
    """「カヌーを外して」：外す対象の語が、データのどこかの体験の名前・種類に入っているが、プランの体験には1つも入っていないとき、その語。
    種類のタグの語（温泉・滝）は absent_kind_removal が見る。プランの体験に当たる語なら None（そのまま外す）。"""
    t = unicodedata.normalize("NFKC", text).casefold()
    if (
        not shown
        or not removal_requested(t, data)
        or negated_removal(t)
        or re.search(r"[?？]|何|どう", t)
        or _NO_LUNCH.search(t)
    ):
        return None
    if mentioned_tags(re.sub(r"hot[ -]?springs?", "onsen", t)) or mentions(t, data):
        return None
    m = re.search(_REMOVE_NOUN, t)
    noun = ((m[1] or m[2]) if m else "").strip()
    if len(noun) < 2 or re.match(_NOT_A_NOUN, noun) or re.search(r"[0-9０-９]|番目", noun):
        return None

    def words(act):
        return mention_fold(
            " ".join(
                [act.name("ja"), act.name("en"), str(act.raw.get("subcategory") or ""), *(act.raw.get("aliases") or [])]
            )
        )

    key = mention_fold(noun)
    if not any(key in words(a) for a in data.activities.values()):
        return None
    placed = [r.activity_id for r in activities(shown).values() if r.activity_id in data.activities]
    return None if any(key in words(data.activities[a]) for a in placed) else noun


def late_consent(text):
    """帰りが遅くなってよいという同意の言い方か。"""
    return bool(
        re.search(
            r"(?:帰る?|帰り[がは]?)?遅くなって(?:も)?(?:良い|いい|大丈夫|構わない)|暗くなっても(?:平気|大丈夫|いい)|夜まで|遅くなっても|延ばして|伸ばして|(?:stay )?out late|don.t mind (?:being|getting back) late|late is fine|(?:getting |get )back (?:late|later) is (?:okay|ok|fine)|(?:fine|okay|ok) if we get back later|extend",
            text,
            re.I,
        )
    )


def from_spec(spec):
    """EditSpec を PlanEditOp に直す。"""
    return PlanEditOp(
        proposal=spec
        if (
            (spec.op == "extend" and spec.until is not None)
            or (spec.op == "shorten" and spec.target)
            or bool(spec.counts)
        )
        else None,
        op={
            "add_one": "more",
            "extend": "extend_evening",
            "shorten": "set_end",
            "keep": "keep_only",
            "lunch": "set_lunch",
        }.get(spec.op, spec.op),
        target=",".join(spec.keep) if spec.op in ("keep", "extend") and spec.keep else spec.target,
        with_=spec.with_id,
        kind=",".join(spec.tags) or ("other" if spec.op == "replace" and not spec.with_id else None),
        when=spec.when if spec.when != "any" else None,
        time=clock(spec.until) if spec.until is not None else None,
    )


_NO_LUNCH = re.compile(
    r"(?:お昼|昼食|昼ご飯|昼ごはん|昼|ランチ)(?:は|を|も)?\s*(?:いらない|いりません|要らない|要りません|不要|なし|抜き|食べない|とらない|とりません|省い|なくて(?:いい|大丈夫)|外し(?:て|たい)|はずし(?:て|たい)|抜い(?:て|た)|カット|やめ(?:て|たい))"
    r"|\b(?:no lunch|skip (?:the |a )?lunch|skipping lunch|without (?:a )?lunch|(?:don.t|do not) need (?:a )?lunch|no need for lunch|(?:drop|remove|cut|delete|ditch) (?:the |a )?lunch|take (?:the )?lunch out|take out (?:the )?lunch|leave out (?:the )?lunch)\b"
)
# お昼の枠を入れる（戻す）言い方
_ADD_LUNCH = re.compile(
    r"(?:お昼|昼食|昼ご飯|昼ごはん|ランチ)(?:は|を|も)?\s*(?:入れ(?:て|たい)|追加|付けて|つけて|足して|欲しい|ほしい|あり(?:で|に)|戻して)"
    r"|\b(?:add|include|put\s+in|put\s+back|restore|bring\s+back)\s+(?:a\s+|the\s+)?lunch\b"
    r"|\b(?:put|bring|add)\s+(?:a\s+|the\s+)?lunch\s+back\b"
)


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


def lunch_phrase_ops(text: str, shown, data) -> list[PlanEditOp] | None:
    """お昼の言い回し（軽め・いらない・入れる・お弁当・場所の指定・長さ・早め・地元）の操作。お昼の話でなければ None。"""
    if topic(text, "light_meal") and re.search(r"お昼|昼食|昼は|ランチ|軽食|lunch", text):
        return [PlanEditOp(op="set_lunch", kind="light")]
    # お昼の枠を外す。「お昼いらない」をお弁当の案に読み替えない
    if _NO_LUNCH.search(text):
        return [PlanEditOp(op="set_lunch", kind="none")]
    if _ADD_LUNCH.search(text) and not re.search(
        r"[?？]", text
    ):  # お昼がもうあるなら、そのお昼のまま（もう入っている）と言う。無いなら入れ直す
        lunch = next((s.lunch for s in shown.slots if s.lunch and s.lunch.spot_id), None)
        return [PlanEditOp(op="set_lunch", target=lunch.spot_id if lunch else None)]
    if re.search(
        r"お弁当|弁当|\b(?:bring|take|pack)\w*\s+(?:a\s+|my\s+)?(?:packed\s+)?lunch|\bpacked lunch\b|\bbento\b|\blunch\s*box\b",
        text,
        re.I,
    ) and not re.search(r"[?？]|ある|\bany\b", text):
        return [PlanEditOp(op="set_lunch", target="packed")]
    # 昼食は体験の追加ではなく、データの食事場所（名前・種類）へ解決する。
    spots = lunch_spot_ids(text, data)
    if spots:
        return [PlanEditOp(op="set_lunch", target=spots[0])]
    # 昼食の長さを帰着延長へ、休憩を体験追加へ写さない。
    if re.search(r"お昼|昼食|ごはん|食後|\b(?:lunch|meal|eating)\b", text):
        if re.search(r"長く|ゆっくり|急ぎたくない|\b(?:longer|not rush|don.t want to rush)\b", text):
            return [PlanEditOp(op="set_lunch", kind="longer")]
        if re.search(r"早め|\bearlier\b", text):
            return [PlanEditOp(op="set_lunch", kind="earlier")]
        if re.search(r"地元|\blocal\b", text) and not re.search(r"何|どんな|どこ|\b(?:what|where|which)\b", text):
            return [PlanEditOp(op="set_lunch", kind="local")]
    return None


def _boundary_move_ops(text: str, shown, data) -> list[PlanEditOp] | None:
    """「最初・最後に◯◯を」の頼みから、その種類の体験を前か後ろへ動かす操作を読む。読めなければ None。"""
    req = boundary_request(text, data)
    if req:
        tags, first = req
        ordered = sorted(activities(shown).values(), key=starts)
        matching = [
            r
            for r in ordered
            if r.activity_id in data.activities
            and {data.activities[r.activity_id].primary_tag, data.activities[r.activity_id].secondary_tag} & set(tags)
        ]
        when = "morning" if first else "afternoon"
        if matching:
            edge = ordered[0 if first else -1]
            pick = edge if edge in matching else (matching[0] if first else matching[-1])
            return [PlanEditOp(op="move", target=pick.activity_id, when=when)]
        # その種類がプランに無いときは、ここでは足さず、足す案を出す経路に任せる
    return None


def _period_swap_ops(text: str, shown) -> list[PlanEditOp] | None:
    """午前と午後の入れ替えの頼みを、操作に読む。その頼みでなければ None。"""
    if re.search(r"午前.*午後.*入れ替|\b(?:switch|swap)\b.*morning.*afternoon", text):
        if not all(
            any(row.slot == period for row in activities(shown).values()) for period in ("morning", "afternoon")
        ):
            return [PlanEditOp(op="move", kind="missing_pair")]
        return [
            PlanEditOp(op="move", target=a, when="afternoon" if row.slot == "morning" else "morning")
            for a, row in activities(shown).items()
            if row.slot in ("morning", "afternoon")
        ]
    return None


def _afternoon_count_ops(text: str, shown) -> list[PlanEditOp] | None:
    """午後は 1 か所だけの頼みを、増やす・減らす操作に読む。その頼みでなければ None。"""
    if re.search(r"午後.*(?:一か所|1か所|一箇所|ひとつ|一つ|1つ).*だけ|(?:just|only) one afternoon stop", text):
        current = sum(s.slot == "afternoon" for s in activities(shown).values())
        if current == 0:
            return [PlanEditOp(op="more", when="afternoon", kind="one")]
        return [PlanEditOp(op="fewer", when="afternoon", count=min(3, max(1, current - 1)), kind="one")]
    return None


def _afternoon_replace_ops(text: str, shown, data) -> list[PlanEditOp] | None:
    """午後の体験を替える頼みを、操作に読む。その頼みでなければ None。"""
    if re.search(
        r"午後.*(?:替え|換え|変え|入れ替え)(?:て|たい)|\b(?:swap|replace|change|switch)\b.*afternoon.*\b(?:for|with)\b|\bafternoon\b.*\b(?:swap|replace|change|switch)",
        text,
    ):
        aimed = [a for a in mentioned_activities(text, data) if a in activities(shown)]
        target = next((a for a, row in activities(shown).items() if row.slot == "afternoon"), None)
        kind = (
            "indoor"
            if re.search(r"屋根|屋内|sheltered|indoor", text)
            else "scenic"
            if re.search(r"景色|view|scenic", text)
            else None
        )
        if kind:
            return [PlanEditOp(op="replace", target=target, kind=kind, when="afternoon")]
        if not aimed and not mentioned_tags(
            text
        ):  # 行き先の指定が無い「午後を別の体験に」：午後が1つならそれ、いくつかならどれかを聞く
            afternoon = [a for a, row in activities(shown).items() if row.slot == "afternoon"]
            if afternoon:
                return (
                    [PlanEditOp(op="replace", target=afternoon[0], kind="offer")]
                    if len(afternoon) == 1
                    else [PlanEditOp(op="replace", kind="ask", when="afternoon")]
                )
    return None


def _ops_clauses_and_special(r: _OpsRun) -> Any:
    """文を句に分けて別々に読む再帰、境目・無い種類・昼・時間帯などの決まった言い回しを読む。"""
    from app.catalog.activity_store import get_planning_data

    clause, current, data, op, shown, target, text, turn, user_text, when = (
        r.clause,
        r.current,
        r.data,
        r.op,
        r.shown,
        r.target,
        r.text,
        r.turn,
        r.user_text,
        r.when,
    )
    shown = turn.latest or turn.plan_payload
    if not shown or shown.status != "ok":
        return []
    data = get_planning_data()
    text = unicodedata.normalize("NFKC", user_text).casefold()
    if turn.ask_only or is_plan_question(text) or is_plan_reflection(text):
        return []
    # 独立した頼みは節ごとに読む（決まった言い回しのあとに続くものも）
    clauses = [c.strip() for c in re.split(SENTENCES, text) if c.strip()]
    if len(clauses) > 1 and (
        sum(explicit_operation(c) for c in clauses) >= 2
        or re.search(r"[。．!?！？;；]|(?<=\.)(?=\s)", text)
        or len({o.op for c in clauses for o in ops_from_text(c, turn)}) >= 2
    ):  # 節ごとに別の種類の頼みが読めるなら、片方だけにしない（「あぽん西浜を外して、昼食を軽くして」）
        combined: list[PlanEditOp] = []
        for clause in clauses:
            combined.extend(op for op in ops_from_text(clause, turn) if op not in combined)
        _add_wishes(
            clauses, combined, turn, data, shown
        )  # 「温泉を外して、鮭を入れて」「鮭を入れて、温泉を外して」の入れる側
        if combined:
            return combined
    swap = swap_ops(
        text, shown, edit_context(shown, turn), data, PlanEditOp
    )  # 「AとBを入れ替えて」は順番（時間帯）の入れ替え。置き換えにしない
    if swap:
        return swap
    back = restore_request(text, shown, data)  # 「やっぱり温泉を戻して」：外した体験は、新しい追加として入れ直す
    if back:
        return [PlanEditOp(op="add", target=back)]
    moved = _boundary_move_ops(text, shown, data)
    if moved is not None:
        return moved
    gone = absent_kind_removal(text, shown, data)
    if gone:
        return [PlanEditOp(op="remove", kind=",".join(gone))]
    absent = absent_noun_removal(text, shown, data)
    if absent:
        return [PlanEditOp(op="remove", kind=f"absent:{absent}")]
    # 「元滝を入れて」「元滝伏流水を入れ替えて」は滝の種類ではなく、その体験（名前を言っていれば、種類として読まない）
    if (
        re.search(r"滝|\b(?:waterfalls?|falls)\b", text)
        and re.search(r"足|追加|入れ|\b(?:add|include)\b", text)
        and not mentioned_activities(text, data)
    ):
        return [PlanEditOp(op="add", kind="waterfall")]
    lunch_ops = lunch_phrase_ops(text, shown, data)
    if lunch_ops:
        return lunch_ops
    swapped = _period_swap_ops(text, shown)
    if swapped is not None:
        return swapped
    counted = _afternoon_count_ops(text, shown)
    if counted is not None:
        return counted
    if re.search(
        r"もう少しゆっくり(?!したい)|もっとゆっくり(?:め|に)|のんびり(?:に|め)|余裕を持|\b(?:slower|more relaxed|less packed)\b|歩く.*(?:少なめ|軽め|減ら)|歩くところ.*減ら|写真.*ゆっくり|休憩多め|全体.*ゆったり|ゆったりした|予定を詰めず|のんびりしたい|休む時間を取りたい|"
        r"less walking|rather not walk much|not too much walking|reduce the walking|more breaks|(?:whole day|it) more relaxed|nothing too strenuous|"
        r"time for (?:photos|a break)|end of the day.*unhurried",
        text,
    ):
        return [
            PlanEditOp(op="fewer", kind="relaxed", when="afternoon" if re.search(r"午後|afternoon", text) else None)
        ]
    replaced = _afternoon_replace_ops(text, shown, data)
    if replaced is not None:
        return replaced
    if re.search(r"短い散(?:歩|策).*(?:足せ|足して|追加)|\badd\b.*short walk", text):
        return [
            PlanEditOp(op="add", kind="short_walk", when="afternoon" if re.search(r"午後|afternoon", text) else None)
        ]
    if re.search(r"水辺.*(?:休む|休憩).*足せ|\badd\b.*relax by the water", text):
        return [PlanEditOp(op="add", kind="water_break")]
    r.clause = clause
    r.current = current
    r.data = data
    r.op = op
    r.shown = shown
    r.target = target
    r.text = text
    r.when = when
    return _CONTINUE


def _phrase_ops(text: str, user_text: str, shown, turn: PlanTurn, data) -> list[PlanEditOp]:
    """減らす・増やす・昼・海・見送り・短いものへの替え・序数の入れ替えの言い回しを操作に読む。"""
    out = []
    if re.search(
        r"減ら|少なく|絞って|多すぎる|ゆとりを|ゆったりにしたい|詰まっている|詰め込みすぎ|\bfewer\b|cut (?:down )?(?:the number of (?:places|stops)|a bit|back)|a bit less|drop one|trim the plan|make it (?:lighter|less packed)|too many places|scale back|remove one stop|remove the last detour",
        text,
    ):
        out.append(PlanEditOp(op="fewer"))
    if re.search(
        r"もっと(?:いっぱい|たくさん|色々|多く|.*行きたい)|行き先を増や|回りたい|more (?:places|stops|destinations)|squeeze in (?:a couple )?more|visit more",
        text,
    ):
        out.append(PlanEditOp(op="more", count=2 if re.search(r"いっぱい|たくさん|a couple", text) else 1))
    if late_consent(text):
        out.insert(0, PlanEditOp(op="extend_evening"))
    if re.search(r"(?:昼食|お昼).*(?:考えて|どこで食べる[？?]|決めて|景色のいいところで)", text) or lunch_request(
        user_text
    ):
        out.append(PlanEditOp(op="set_lunch"))
    if re.search(r"work in.*(?:sea|coast)|海の近くも寄りたい", text):
        out.append(PlanEditOp(op="add", kind="sea"))
    if re.search(r"見送って.*代わりに", text):
        skipped = re.split(r"は?今回は見送って", text)[0]
        named = mentions(skipped, data, edit_context(shown, turn))
        target = next((a for a in named if a in activities(shown)), None)
        if not target and re.search(r"馬|horse", skipped, re.I):
            target = next((a for a in activities(shown) if "馬" in data.activities[a].title), None)
        if target:
            out.append(PlanEditOp(op="replace", target=target, kind="other"))
    shorter = re.search(
        r"\b(?:swap|replace|change|switch)\s+(.+?)\s+(?:for|with)\s+(?:something|one|a|an)?\s*(?:much\s+)?(?:shorter|quicker|briefer)",
        text,
    ) or re.search(
        r"(.+?)を(?:もっと)?(?:短い|短め|時間のかからない|さっと見られる)(?:もの|体験|の|ところ)?に(?:替えて|換えて|変えて)",
        text,
    )
    if shorter:
        short_target = edit_target(shorter.group(1), edit_context(shown, turn), data)
        if short_target in activities(shown):
            out.append(PlanEditOp(op="replace", target=short_target, kind="shorter"))
    ordinal = re.search(r"swap the (first|second|third) stop.*indoors", text)
    if ordinal:
        out.append(
            PlanEditOp(op="replace", target=str(("first", "second", "third").index(ordinal[1]) + 1), kind="indoor")
        )
    return out


def _add_time_ops(text: str, user_text: str, shown, out: list[PlanEditOp]) -> tuple[int | None, int | None] | None:
    """出発・終了の時刻の指定を操作に読んで out に足す。読んだ時刻（無ければ None）を返す。"""
    # 出発・終了の時刻の指定
    parsed = parse_time_text(text, sun_times(shown.date)) if shown.date else None
    # 「もっと早く終わりたい」は時刻が無くても終わりを早める直し（今の帰着の1時間前を案にする）
    if (
        not parsed
        and not out
        and shown.return_leg
        and re.search(
            r"早(?:め|く)(?:に)?(?:終わ|帰|切り上げ)|\b(?:finish|end|wrap up|get back|be back|head back)\s+(?:a bit |a little |much )?(?:earlier|sooner)\b",
            text,
        )
    ):
        h, m = map(int, shown.return_leg.time.split(":"))
        earlier = max(h * 60 + m - 60, 600)
        out.append(PlanEditOp(op="set_end", time=clock(earlier)))
    if parsed and re.search(r"出発|出たい|から|\b(?:start|leave|depart|around)\b", text):
        out.insert(0, PlanEditOp(op="set_start", time=user_text))
    elif parsed and (
        re.search(r"帰りたい|帰り.*電車|かえり.*でんしゃ|(?<!ま)まで|\b(?:until|back by|end|return.*train)\b", text)
        or (parsed[0] is None and not is_question(text))
    ):  # 「終わりを16時にして」：終了だけを言う時刻は終了の直し
        out.insert(0, PlanEditOp(op="set_end", time=user_text))
    elif (
        parsed
        and parsed[0] is not None
        and parsed[1] is not None
        and (MORNING_ONLY.search(text) or MORNING_ONLY_EN.search(text))
    ):
        out.insert(
            0, PlanEditOp(op="set_start", time=user_text)
        )  # 「午前中だけにして、温泉は入りたくない」：午前中だけの頼みを、ほかの読みで落とさない
    return parsed


def _add_clause_ops(text: str, out: list[PlanEditOp], shown, turn: PlanTurn, data) -> None:
    """複数の名指し操作を、節ごとに読んで out に足す。"""
    # 複数の名指し操作は節ごとに読む
    for clause in re.split(CLAUSES, text):
        spec = (
            None
            if out and any(o.kind in ("sea", "other", "indoor", "shorter") for o in out)
            else parse_edit(clause, edit_context(shown, turn), data, turn.lang)
        )
        if (
            spec is None
            and any(o.op == "remove" for o in out)
            and mentioned_tags(clause)
            and re.search(r"[123１２３]つ|[123１２３]か所|足して|追加", clause)
        ):
            count = re.search(r"[123１２３]", clause)
            out.append(
                PlanEditOp(op="add", kind=",".join(mentioned_tags(clause)), count=int(count.group()) if count else 1)
            )
        if spec and not (
            spec.op in ("extend", "shorten", "add_one")
            and any(o.op in ("fewer", "more", "extend_evening", "set_start", "set_end") for o in out)
        ):
            op = _kind_word_op(clause, from_spec(spec), data)
            if op and op not in out:
                out.append(op)


def _add_day_shape_ops(
    user_text: str, shown, data, parsed: tuple[int | None, int | None] | None, out: list[PlanEditOp]
) -> None:
    """何も読めなかったとき、時刻の提案と一日の形（件数）の言い方を操作に読んで out に足す。"""
    if not out:
        if parsed and looks_like_time_proposal(user_text, sun_times(shown.date)):
            out.append(PlanEditOp(op="set_start" if parsed[0] is not None else "set_end", time=user_text))
        for key, value in day_shape_actions(
            user_text,
            data,
            shown.plan_state,
            {f"{s.slot}#{i}": a for i, (a, s) in enumerate(activities(shown).items())},
        ):
            if key.startswith("count_"):
                when = COUNT_PERIODS.get(key[6:])
                current = sum(not when or s.slot == when for s in activities(shown).values())
                delta = 1 if value == "+1" else -1 if value == "-1" else int(cast(str | int, value)) - current
                if delta:
                    out.append(PlanEditOp(op="more" if delta > 0 else "fewer", count=min(3, abs(delta)), when=when))


def _ops_conditions(r: _OpsRun) -> Any:
    """昼・ゆっくり・件数・入れ替えなど、言い回しごとの操作を読む。"""
    clause, current, data, op, shown, target, text, turn, user_text, when = (
        r.clause,
        r.current,
        r.data,
        r.op,
        r.shown,
        r.target,
        r.text,
        r.turn,
        r.user_text,
        r.when,
    )
    out = _phrase_ops(text, user_text, shown, turn, data)
    parsed = _add_time_ops(text, user_text, shown, out)
    _add_clause_ops(text, out, shown, turn, data)
    # 読めなかったときのやり直し（対象の無い頼み・プランに無い場所を外す・時刻の提案・一日の形）
    _add_wishes(
        re.split(CLAUSES, text), out, turn, data, shown
    )  # 「温泉を外して鮭に関するものを入れて」の入れる側：候補から1つに決まるなら入れる（決まらないときは unmatched_wishes が言う）
    if not out:
        out.extend(unaimed_request(text, shown, turn, data))
    if not out and removal_requested(text, data):
        # プランに無い場所を外す依頼は、会話の間は入れない扱いにする。
        absent = [a for a in mentioned_activities(text, data) if a not in activities(shown)]
        if absent:
            out.append(PlanEditOp(op="remove", target=absent[0]))
    _add_day_shape_ops(user_text, shown, data, parsed, out)
    return out


# 何を替えるか言っていない入れ替えの頼み（「別のものにして」「入れ替えたいんだけど」）と、中身の無い頼み（「いい感じにして」）
_ASK_REPLACE = (
    r"入れ替え(?:たい|て|られ)|(?:替え|換え|変え)たい|別の(?:もの|体験|場所|やつ)?(?:に(?:して|したい|変えて|替えて|入れ替えて)|がいい)|"
    r"(?:ほか|他|違う)の(?:もの|体験|場所|やつ)?(?:に(?:して|したい)|がいい)|"
    r"\b(?:swap|replace|change|switch)\s+(?:it|one|something|that|them)\b|\bsomething (?:else|different)\b|\ba different one\b|\banother one\b"
)
_VAGUE = (
    r"(?:いい|良い)(?:感じ|かんじ|具合)(?:に|で)(?:して|直して|変えて|なおして|お願い|組み直して|調整)|適当に(?:直|変|して)|(?:何とか|なんとか)(?:して|直して)|"
    r"(?:順番|順序|並び)を?(?:逆|反対|入れ替え|変え)|逆(?:順|に(?:して|したい))|"
    r"(?:子ども|子供|こども|キッズ)向け(?:の(?:プラン|行程|内容))?(?:に|の)?(?:して|したい|変えて)|予算を?(?:抑え|減ら|節約|下げ)|費用を?(?:抑え|減ら|節約)|(?:安く|節約)(?:して|したい)|\b(?:cheaper|save money|cut costs?)\b|\b(?:keep|lower|reduce)\s+(?:the\s+)?(?:budget|costs?)\b|"
    r"\b(?:make|get)\s+it\s+(?:better|nicer)\b|\bimprove\s+(?:it|the\s+plan)\b|\bfix\s+it\b|\b(?:reverse|flip)\s+(?:the\s+)?(?:order|itinerary|plan)\b"
)

UNAIMED_HINT = (
    _ASK_REPLACE + "|" + _VAGUE + "|午後|afternoon"
)  # この語が無い文は、対象の無い頼みとして読まない（読む前の絞り込み）


def unaimed_request(text: str, shown, turn: PlanTurn, data) -> list[PlanEditOp]:
    """対象を言っていない頼み。操作の kind で区別する：vague=中身の無い頼み（どこを変えたいか聞く）、ask=どれを替えるか聞く、
    offer=直前の返答が話題にした1つの体験を替える候補を出す、absent=名前を言った体験がプランに無い。問い・名前や種類を言う文は対象にしない。"""
    if is_question(text) or not shown:
        return []
    named = mentioned_activities(text, data)
    inside = activities(shown)
    lacking = re.search(
        r"^(.+?)(?:が|は|も)(?:まだ|やっぱり)?入って(?:い)?(?:ない|ません|なくて|ないよう|ないみたい)", text
    )
    if (
        lacking and not named and not mentioned_tags(lacking[1])
    ):  # 「あぽんが入っていないようですが」：入っていないと言った体験を入れてほしい頼み（短い呼び名でも、1つに決まれば）
        ctx = edit_context(shown, turn)
        found = [aid for _, aid in wish_activities(wish_noun(lacking[1]), ctx, data)]
        if len(found) == 1 and found[0]:
            return [PlanEditOp(op="add", target=found[0])]
    moved = re.search(
        r"(午前|午後|夕方|朝|morning|afternoon|evening)\s*(?:の枠)?(?:に|へ|to the|to)?\s*(?:移し|回し|動か|ずらし|入れ直|\bmove|\bshift)",
        text,
    )
    if (
        named and moved and named[0] not in inside
    ):  # プランに入っていない体験を「午後に移して」：移すものが無いと言う（読めなかったことにしない）
        when = {"午前": "morning", "朝": "morning", "午後": "afternoon", "夕方": "evening"}.get(moved[1], moved[1])
        return [PlanEditOp(op="move", target=named[0], when=when)]  # type: ignore[arg-type]
    if re.search(_ASK_REPLACE, text) and named:  # 名前に滝・川の語が入る体験（元滝伏流水）は、種類の語ではなく名前
        return [PlanEditOp(op="replace", target=a, kind="absent") for a in named[:1] if a not in inside]
    if named or mentioned_tags(text):
        return []
    if re.search(_VAGUE, text):
        return [PlanEditOp(op="replace", kind="vague")]
    if re.search(_ASK_REPLACE, text):
        topic = [a for a in mentions(turn.prev_assistant, data) if a in inside]
        return (
            [PlanEditOp(op="replace", target=topic[0], kind="offer")]
            if len(topic) == 1
            else [PlanEditOp(op="replace", kind="ask")]
        )
    return []


def ops_from_text(user_text: str, turn: PlanTurn) -> list[PlanEditOp]:
    """ユーザーの文から、表示中のプランへの編集操作（PlanEditOp）の並びを取り出す。"""

    r = _OpsRun(user_text, turn)
    result = _ops_clauses_and_special(r)
    if result is not _CONTINUE:
        return result
    return _ops_conditions(r)


def edit_context(shown, turn):
    """表示中のプランと前の発話から、直しの読み取りに渡す文脈を作る。"""
    return EditContext(
        shown_ids=list(activities(shown)),
        shown_titles={a: s.title for a, s in activities(shown).items()},
        prev_assistant=turn.prev_assistant,
        prev_user=turn.prev_user,
        periods={a: period(s, "en") for a, s in activities(shown).items()},
    )


def starts(row):
    """行の開始時刻（HHMM の整数）。"""
    return int(row.start.replace(":", ""))


def _kind_word_op(clause: str, op: PlanEditOp, data) -> PlanEditOp | None:
    """「神社を入れて」「海に関するものを入れて」のような種類の語の追加（タグで選ぶ more）は、語に当たる体験が1つならその追加にする。
    無い・複数あるときは操作にしない（語から離れた体験を入れず、unmatched_wishes が言う・聞き返す）。"""
    found = kind_wish(clause, data) if op.op == "more" else None
    if found is None:
        return op
    return PlanEditOp(op="add", target=found[1][0], when=op.when) if len(found[1]) == 1 else None


def _wished_add(clause: str, turn, data, shown) -> list[PlanEditOp]:
    """「鮭に関するものを入れて」の入れたい体験が候補から1つに決まり、プランにまだ無いなら、その追加（決まらないときは空）。"""
    word = wish_word(clause)
    if not word or mentioned_tags(clause):
        return []
    placed = activities(shown)
    return [
        PlanEditOp(op="add", target=aid)
        for _, aid in wish_activities(word, edit_context(shown, turn), data)
        if aid and aid not in placed
    ]


def _add_wishes(clauses, ops: list[PlanEditOp], turn, data, shown) -> None:
    """外す操作があるとき、各節の「◯◯を入れて」から決めた追加を足す（同じ体験の追加が既にあれば足さない）。"""
    if any(o.op == "remove" for o in ops):
        for clause in clauses:
            added = {o.target for o in ops if o.op == "add"}
            ops.extend(op for op in _wished_add(clause, turn, data, shown) if op.target not in added)


def unmatched_wishes(
    text: str, ops: list[PlanEditOp], turn, shown, data, *, alone: bool = False
) -> list[tuple[str, str]]:
    """外す操作のあとの「◯◯を入れて」で、入れなかったものを黙って捨てないための一覧。
    ('missing', 語)=当たる体験を1つに決められなかった、('present', 体験ID)=もうプランに入っている、
    ('wished', 体験ID)=決めた体験（入ったかどうかは実行の結果で確かめる）、('ask', '語|ID,ID…')=複数の候補があり聞き返す。
    外す操作が無いときは、操作が1つも読めなかった依頼（alone）だけを見る。"""
    if not (alone or any(o.op == "remove" for o in ops)):
        return []
    ctx = edit_context(shown, turn)
    out: list[tuple[str, str]] = []
    folded = unicodedata.normalize("NFKC", text).casefold()
    for sentence in re.split(SENTENCES, folded):
        for clause in re.split(CLAUSES, sentence):
            word = wish_word(clause)
            kind = kind_wish(clause, data)
            if kind and len(kind[1]) != 1:  # 神社・海：語に当たる体験が無い・複数ある
                out.append(("missing", word) if not kind[1] else ("ask", f"{word}|{','.join(kind[1])}"))
                continue
            if not word or mentioned_tags(clause):
                continue
            for part, aid in wish_activities(word, ctx, data):
                if aid is None and (choices := wish_choices(part, ctx, data)):  # カヌー・馬：複数ある
                    out.append(("ask", f"{part}|{','.join(choices)}"))
                else:
                    out.append(
                        ("missing", part) if aid is None else ("present" if aid in ctx.shown_ids else "wished", aid)
                    )
    return list(dict.fromkeys(out))  # 文と節の両方で同じ語を数えて、同じ文を 2 回言わない
