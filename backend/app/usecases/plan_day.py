"""`/chat` からプランを組む経路（docs/21_stage2_design.md §6.5・§7.1・§7.3）。

LLM は発話から条件・嗜好の差分を取り出して `plan_day` の引数にするだけ。ここ（コード）が
  1. 各項目の evidence（発話の語句）が**最新の利用者の発話**に実在するかを照合し、無ければ捨てる
  2. 関心の変化は1回に2つまで。confirmed の関心を逆向きに動かす提案は適用せず、チップにする
  3. 条件（日付・人数・同行者・車…）は evidence があるときだけ変える。日付は語句をコードが解く
  4. 計画エンジン（LLM なし）でプランを組み、LLM には要約（1,500字以内）だけを返す
カードの全体（PlanPayload）は `PlanTurn` に置き、chat_turn が SSE `plan` で直接クライアントへ送る。
"""
from __future__ import annotations
from app.usecases.question_intent import question_not_plan, explicit_plan_request, conditional_consultation

import json
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import datetime
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field

from app.usecases.planning.edits import EditOutcome
from app.core.settings import Settings, get_settings
from app.crud.activity_store import get_planning_data
from app.crud.jma_client import fetch_weather_context
from app.schemas.plan import (
    Chip,
    DateCond,
    Effort,
    Interest,
    InterestTag,
    PlanAction,
    Question,
    QuestionOption,
    PlanPayload,
    PlanState,
    Youngest, ValueId, VALUE_IDS,
)
from app.schemas.weather import WeatherContext
from app.usecases.i18n import T as I18N
from app.usecases.i18n import t as tr
from app.usecases.planning.intake import active as intake_active
from app.usecases.planning import render
from app.usecases.planning.context import DAY_OVER_MARGIN_MIN, DAY_START, EARLIEST_START, PlanContext
from app.usecases.planning.dates import (
    JST,
    NOW,
    ambiguous_date_choices,
    find_date_phrases,
    find_period,
    hm,
    looks_like_datetime,
    md_label,
    parse_date_text,
    parse_time_text,
    sun_times,
    weekday_ja,
)
from app.usecases.planning.change_notes import join_notes, outcome_notes
from app.usecases.planning.engine import DAY_OVER_NOTE_LATE, build_plan, join_diff, plan
from app.usecases.planning.preferences import (
    observe_value, choose_values, apply_value_words,
    W_CHIP, ActionError, _push_history, apply_action, area_name, day_end_of, observe, tag_label,
)
from app.usecases.planning.restore import attach_dismissed

logger = logging.getLogger(__name__)

SUMMARY_MAX_CHARS = 1500
PLAN_BLOCK_MAX_CHARS = 600
MAX_INTEREST_CHANGES = 2
# §6.3: LLM の差分の提案（inferred）。強い＝w 1、弱い＝w 0.5。好き v=+2、苦手 v=−1
W_STRONG, W_WEAK = 0.5, 0.25  # E3（eval/stage2 README）で決めた値
V_LIKE, V_DISLIKE = 2.0, -1.0

AreaId = Literal[
    "kisakata_nakajimadai", "nikaho_north", "honjo_yurihara", "hokodate_blueline",
    "yashima_haraigawa", "yuza", "sakata_yunodai", "tobishima",
]
SLOT_JA = {"morning": "午前", "lunch": "昼", "afternoon": "午後"}  # LLM 向けの要約（日本語のまま）

# ---------------------------------------------------------------------------
# 引数（§6.5。説明は短く：16k の文脈の予算。§7.3）
# ---------------------------------------------------------------------------

_EV = "発話の語句をそのまま"


class PartyArg(BaseModel):
    value: int = Field(ge=1, le=50)
    evidence: str = Field(description=_EV)


class YoungestArg(BaseModel):
    value: Youngest = Field(description="同行者でいちばん年下の区分")
    evidence: str


class BoolArg(BaseModel):
    value: bool
    evidence: str


class EffortArg(BaseModel):
    value: Effort = Field(description="easy=木道1〜2時間 normal=山道3〜5時間 hard=6時間以上の登山")
    evidence: str


class InterestChange(BaseModel):
    tag: InterestTag
    direction: Literal["like", "dislike"]
    strength: Literal["strong", "weak"]
    evidence: str


class AvoidArg(BaseModel):
    tag: InterestTag
    evidence: str


class WeatherArg(BaseModel):
    value: Literal["rain", "fair"] = Field(description="rain=雨の日版")
    evidence: str


class AreaArg(BaseModel):
    value: AreaId
    evidence: str


class ValueArg(BaseModel):
    value: ValueId
    direction: Literal["like", "dislike"]
    evidence: str


class EditArg(BaseModel):
    op: str
    target: str | None = None
    when: str | None = None


class PlanDayArgs(BaseModel):
    # 計画39：直しの意図はコードが発話から読む。LLM に edit の引数を見せると、時刻の変更（「やっぱり10時から」）を
    # edit に入れて start_text を空にした（実機の対話試験）。schema には出さず、受け口だけ残す
    edit: EditArg | None = None
    values: list[ValueArg] = Field(default_factory=list)
    date_text: str | None = Field(default=None, description="日付の語句を発話のまま（今度の土曜/10月18日）。計算しない")
    start_text: str | None = Field(default=None, description="出発の語句を発話のまま（午後から/10時）")
    end_text: str | None = Field(default=None, description="終了の語句を発話のまま（15時までに帰る/夕方まで）")
    party_size: PartyArg | None = None
    youngest: YoungestArg | None = None
    has_75plus: BoolArg | None = None
    has_car: BoolArg | None = None
    pets: BoolArg | None = None
    wheelchair: BoolArg | None = None
    effort: EffortArg | None = None
    interest_changes: list[InterestChange] = Field(default_factory=list, description="最大2つ")
    avoid: list[AvoidArg] = Field(default_factory=list, description="苦手・外してほしい関心")
    weather_mode: WeatherArg | None = None
    area_hint: AreaArg | None = None


TAG_IDS = list(InterestTag.__args__)
AREA_IDS = list(AreaId.__args__)


def _ev_obj(value: dict) -> dict:
    return {"type": "object", "properties": {"value": value, "evidence": {"type": "string"}},
            "required": ["value", "evidence"]}


# LLM に見せる引数の JSON スキーマ。pydantic の自動生成（約3,900字）は anyOf/null/title で
# 冗長なので手で書く（約1,500字）。受け取った値の検査は PlanDayArgs で行う
PLAN_DAY_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "date_text": {"type": "string", "description": "日付の語句（今度の土曜/10月18日）"},
        "start_text": {"type": "string", "description": "出発の語句"},
        "end_text": {"type": "string", "description": "終了の語句"},
        "party_size": _ev_obj({"type": "integer"}),
        "youngest": _ev_obj({"enum": list(Youngest.__args__)}),
        "has_75plus": _ev_obj({"type": "boolean"}),
        "has_car": _ev_obj({"type": "boolean"}),
        "pets": _ev_obj({"type": "boolean"}),
        "wheelchair": _ev_obj({"type": "boolean"}),
        "effort": _ev_obj({"enum": list(Effort.__args__)}),
        "interest_changes": {
            "type": "array", "description": "最大2つ",
            "items": {"type": "object", "properties": {
                "tag": {"enum": TAG_IDS}, "direction": {"enum": ["like", "dislike"]},
                "strength": {"enum": ["strong", "weak"]}, "evidence": {"type": "string"}},
                "required": ["tag", "direction", "strength", "evidence"]},
        },
        "avoid": {
            "type": "array", "description": "苦手な関心",
            "items": {"type": "object", "properties": {"tag": {"enum": TAG_IDS}, "evidence": {"type": "string"}},
                      "required": ["tag", "evidence"]},
        },
        "weather_mode": _ev_obj({"enum": ["rain", "fair"]}),
        "area_hint": _ev_obj({"enum": AREA_IDS}),
        "values": {"type": "array", "items": {"type": "object", "properties": {
            "value": {"enum": list(VALUE_IDS)}, "direction": {"enum": ["like", "dislike"]},
            "evidence": {"type": "string"}}, "required": ["value", "direction", "evidence"]}},
    },
}


# ---------------------------------------------------------------------------
# ターンの置き場所（ToolContext から参照する）
# ---------------------------------------------------------------------------


_FULLWIDTH_PUNCT = re.compile(r'(?<![0-9０-９])([．，])|([．，])(?![0-9０-９])')


def normalize_punctuation(text):
    """全角のピリオド・カンマ（．，）を句点・読点に揃える。数字の間（9．5km、1，000）は触らない。"""
    if not isinstance(text, str):
        return text
    return _FULLWIDTH_PUNCT.sub(lambda m: '。' if (m[1] or m[2]) == '．' else '、', text)


@dataclass
class PlanTurn:
    """1ターン分の plan_day の入出力。chat_turn が作り、ツールが結果を置く。"""

    plan_state: PlanState | None = None  # 会話の状態（snapshot と嗜好の合成。嗜好があれば表示中のプランが無くても入る）
    # 表示中のプラン＝最新 snapshot の payload（§4.3）。「最初のプラン」と変化の1行の基準はこちら
    plan_payload: PlanPayload | None = None
    previous_plan: dict | None = None
    prev_assistant: str = ""
    recent_assistant: list[str] = field(default_factory=list)
    prev_user: str = ""
    edit: EditOutcome | None = None
    user_text: str = ""  # 最新の利用者の発話（evidence の照合先）
    now: datetime | None = None  # テスト用。None なら現在時刻（JST）
    weather: WeatherContext | None = None  # テスト用。None なら気象庁（キャッシュつき）
    # コードが書く文（プラン・注記・本文）の言語（users.lang。設計書 2026-10-17 §7.1）。LLM の答えは発話の言語
    lang: str = "ja"
    intake_question: bool = False  # 聞き取りを保ったまま情報の質問に答える
    intake_reading: bool = False
    intake_questions: bool = False
    intake_voi: bool = True
    intake_agent_questions: bool = True
    offer_options: bool = False
    ask_only: bool = False  # 表示中の ok のプランがあれば、状態もプランも変えず質問として扱う
    payloads: list[PlanPayload] = field(default_factory=list)
    # 直近の plan_day を「表示中のプランへの質問」として扱った（組み直さず payloads に積まない。§5.3）
    question: bool = False
    # 対話試験 2026-10-19：質問の早期 return でも決定的な説明を保持する。
    hints: list[str] = field(default_factory=list)
    summaries: list[str] = field(default_factory=list)  # LLM に返した要約（照合に使う）
    dropped: list[str] = field(default_factory=list)  # 照合で捨てた項目（記録用）
    cards: list[dict] = field(default_factory=list)  # 答えの下のカード（天気。計画83）

    def __setattr__(self, name, value):
        # 規則で読む発話はここで一度だけ整える。保存・表示する本文は別の経路で原文のまま
        if name == 'user_text':
            value = normalize_punctuation(value)
        super().__setattr__(name, value)

    @property
    def latest(self) -> PlanPayload | None:
        return self.payloads[-1] if self.payloads else None

    def current_state(self) -> PlanState:
        if self.latest is not None:
            return self.latest.plan_state
        if self.plan_state is not None:
            return self.plan_state.model_copy(deep=True)
        return self.plan_payload.plan_state.model_copy(deep=True) if self.plan_payload else PlanState()


# ---------------------------------------------------------------------------
# evidence の照合
# ---------------------------------------------------------------------------

_PUNCT = re.compile(r"[\s「」『』（）()、。，．,.!！?？・…〜~\"'“”‘’ー-]")


def normalize(text: str) -> str:
    """幅（NFKC）・空白・句読点・長音をならして小文字にする。"""
    return _PUNCT.sub("", unicodedata.normalize("NFKC", text or "")).lower()


_AGE_WORDS = re.compile(r"年生|歳|才|園|幼|未就学|赤ちゃん|乳児|小学|小[1-6一二三四五六]|中学|中[1-3一二三]|高校|低学年|高学年|grade|years? old|year-old|age[ds]?\s+\d")


def evidence_ok(evidence: str | None, user_text: str) -> bool:
    ev = normalize(evidence or "")
    return bool(ev) and ev in normalize(user_text)


def interest_evidence(evidence: str, user_text: str) -> str | None:
    """Recover the actual spoken substring even when evidence_ok normalizes width/case."""
    target = normalize(evidence)
    if not target:
        return None
    chars, indices = [], []
    for index, char in enumerate(user_text):
        normalized = normalize(char)
        chars.extend(normalized)
        indices.extend([index] * len(normalized))
    start = "".join(chars).find(target)
    if start < 0:
        return None
    spoken = user_text[indices[start]:indices[start + len(target) - 1] + 1]
    return clip_words("".join(c for c in spoken if not unicodedata.category(c).startswith("P")).strip(), 40) or None


def clip_words(text: str, limit: int) -> str:
    """limit 字で切る。空白で分かち書きする言語（英語）は語の途中で切らない（"with th" にしない）。"""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if " " in text.strip():
        head = cut.rsplit(" ", 1)[0]
        cut = head if head.strip() else cut
    return cut.rstrip(" ,;:")


# ---------------------------------------------------------------------------
# 引数 → 状態
# ---------------------------------------------------------------------------


@dataclass
class Applied:
    state: PlanState
    notes: list[str] = field(default_factory=list)
    chips: list[Chip] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    # プランの注記に必ず出す文（最初のプランでも。「◯◯にしました」の notes とは別）
    warnings: list[str] = field(default_factory=list)
    # 未解決の語句の案内（警告とは別。設計書 2026-10-18 §4.6）
    hints: list[str] = field(default_factory=list)
    # 条件・嗜好・時刻・日付のどれかが変わったか（設計書 2026-10-17 §5.3：変わらなければ質問のターン）
    changed: bool = False


def resolve_date(date_text: str | None, user_text: str, today: Date) -> Date | None:
    """日付の語句を解く（LLM に計算させない：§6.5）。

    date_text は、解いた日付が発話の中の日付の語句（長い語句から取り出したもの）のどれかと同じ
    ときだけ採る。「今度の土曜日」と「今度の土曜」のような書き換えは通り、「1月の第3土曜」の中の
    「土曜」（→今度の土曜）や LLM が計算した日付は通らない。発話に「1月中旬」のような解けない
    語句があれば、別の日付に読み替えず None（日付を聞く）。
    """
    phrases = find_date_phrases(user_text, today)
    if ambiguous_date_choices(user_text, today):
        return None
    if date_text:
        d = parse_date_text(date_text, today)
        if d is not None and d in {x for _, x in phrases if x is not None}:
            return d
    return parse_date_text(user_text, today)


# ---------------------------------------------------------------------------
# 安全に関わる条件の語（LLM が引数を埋めなくても、コードが発話から拾う：ライブ試験の誤り）
# ---------------------------------------------------------------------------

# 直後に続く否定（「犬は連れていかない」「車椅子は不要」「一人ではなく」）
_NEG_AFTER = re.compile(
    r"^(?:は|も|を|が|と|て|で)?(?:(?:い|行|来|こ)?(?:か(?:ない|ず|ね)|きません|ません)|ず|"
    r"な[いくし]|無[いくし]|じゃな|ではな|不要|必要な|いらな|いりませ|要らな|使わ|使いませ|使って(?:は)?(?:い)?な|しな|しませ|"
    r"留守番|置いて|預け)"
)
_COMPANIONS = re.compile(r"家族|子|娘|息子|母|父|両親|親|友|妻|夫|嫁|旦那|彼氏|彼女|孫|祖|仲間|同僚|兄|姉|弟|妹|みんな|皆で")
_SAFETY_WORDS: tuple[tuple[str, object, re.Pattern], ...] = (
    ("pets", True, re.compile(
        r"(?:愛犬|わんこ|ワンコ|わんちゃん|ワンちゃん)"
        r"|(?:犬|いぬ|イヌ|ペット|猫|ねこ|ネコ)(?:を|も|は|が)?(?:連れ|つれ|づれ|同伴|一緒|と|可|OK|同行)"
        r"|(?:犬|いぬ|イヌ|ペット|猫|ねこ|ネコ)(?=(?:は|を)?(?:留守番|置いて|預け))")),
    ("wheelchair", True, re.compile(r"車椅子|車いす|車イス|くるまいす|クルマイス")),
    ("has_75plus", True, re.compile(
        r"(?<!\d)(?:7[5-9]|[89]\d|1[01]\d)(?:歳|才)|(?<!\d)[89]0(?:代|歳代)|(?<!\d)[89]\d(?:過ぎ|すぎ)"
        r"|後期高齢|喜寿|傘寿|米寿|卒寿|白寿")),
    ("youngest", "preschool", re.compile(
        r"未就学|幼児|赤ちゃん|赤ん坊|乳児|保育園|幼稚園|ベビーカー|(?<![\d.])[0-5](?:歳|才)|生後\d")),
    ("party_size", 1, re.compile(r"一人で|ひとりで|1人で|独りで|単独|ソロ|一人旅|ひとり旅|1人旅")),
)


# 21編 §17.3・英語設計 §4：安全条件は LLM に任せず、空白と語境界を残して照合する。
_SAFETY_WORDS_EN: tuple[tuple[str, object, re.Pattern], ...] = (
    ("wheelchair", True, re.compile(r"\bwheel\s?chair\b")),
    ("has_75plus", True, re.compile(
        r"\b(?:7[5-9]|[89]\d|1[01]\d)[\s-]*(?:years?[\s-]*old|y/?o)\b"
        r"|\bover 75\b|\bin (?:his|her|their|my) (?:late seventies|seventies|eighties|nineties)\b")),
    ("youngest", "preschool", re.compile(
        r"\b(?:toddler|baby|infant|preschool(?:er)?|stroller)\b|(?<![\d.])\b[0-5][\s-]*years?[\s-]*old\b")),
    ("pets", True, re.compile(r"\b(?:dog|dogs|puppy|cat|cats|kitten|pet|pets)\b")),
    ("party_size", 1, re.compile(r"\b(?:alone|solo|by myself|on my own)\b")),
)
# 対話試験 2026-10-19：料理・施設名や solo の修飾先を同行条件と誤認しない。
_PET_COMPOUND_BEFORE_EN = re.compile(r"\b(?:hot|corn|chili)\s+$")
_PET_VENUE_AFTER_EN = re.compile(
    r"^\s+(?:\w+\s+)?(?:caf[eé]|stand|food|park|show|museum|island|statue)\b")
_SOLO_USE_AFTER_EN = re.compile(
    r"^\s+(?:artist|exhibition|exhibit|concert|album|show|performance|climb(?:er|ing)?)\b")
_CHILD_JA = re.compile(r"子ども|子供|子連れ|こども|キッズ|娘|息子|小学生|中学生|高校生|幼児|園児|幼稚園|保育園|赤ちゃん|乳児|未就学")
_CHILD_COUNT_JA = re.compile(r"(?:子ども|子供|こども)(?:たち)?(?:は|が|も)?\s*([0-9]+|[一二三四五六七八九十]+)\s*(?:人|名)")
_CHILD_NEG_JA = re.compile(r"抜き|なし|無し|いない|いません|連れて(?:行|い)か|置いて|預け|留守番|大人だけ|大人のみ|は来な|不在|以外")
_COMPANIONS_EN = re.compile(
    r"\b(?:my|our) (?:mother|father|mom|dad|wife|husband|partner|kids?|children|son|daughter|friends?|family|parents?)\b"
    r"|\bwith (?:my|our|a|two|three)\b")
_NEG_BEFORE_EN = re.compile(r"\b(?:no|not|without|won't|will not|can't|leave|leaving|isn't|aren't)\b")

_NEG_AFTER_EN = re.compile(
    r"\b(?:stay(?:s|ing)?\s+(?:at\s+)?(?:home|behind)|be\s+left|(?:is|are)(?:n't| not)\s+coming|"
    r"won't\s+(?:come|be\s+(?:coming|there))|not\s+coming|can't\s+come|will\s+not\s+come)\b"
)
_DAY_TRIP_ONLY = re.compile(
    r"泊|宿泊|連泊|\d+泊\d*日?"
    r"|\bovernight\b|\bstay(?:ing)?\s+(?:over|the\s+night|a\s+night|\d+\s+nights?)\b"
    r"|\b(?:[2-9]|two|three|four|five)[- ]?(?:nights?|days?)\s+(?:trip|tour|plan|itinerary)\b"
    r"|\bplan\s+(?:[2-9]|two|three|four|five)\s+days?\b"
)


# 車の有無も LLM が引数を埋めない回がある（実機 2026-10-21：「車あり」「we have a car」で車を聞き返した）。
# 否定（なし・ない・公共交通）を先に見る。「電車で」「駐車場」「車椅子」の「車」は拾わない
_CAR_NO_JA = re.compile(
    r"(?<!電)(?<!列)(?<!駐)(?<!転)(?:車|くるま|クルマ)(?:が|は|を)?(?:ない|無い|なし|無し|使わない|持ってない|持っていない|出せない)"
    r"|レンタカー(?:は|も)?(?:なし|ない|借りない)|公共交通(?:機関)?(?:で|を使|のみ|だけ)|電車(?:とバス)?で|バスと電車で|バスで(?:行|回|移動)")
_CAR_YES_JA = re.compile(
    r"(?<!電)(?<!列)(?<!駐)(?<!転)(?:車|くるま|クルマ)(?:あり|有り|で(?!は|も|なく|ない|きな)|を(?:使|出)|が(?:ある|あります))"
    r"|(?:^|[、,。]|人|にん)(?:車|くるま|クルマ)(?:です|だけ|のみ)?(?=$|[、,。.!！])"
    r"|レンタカー(?!(?:は|も)?(?:なし|ない|借りない))|マイカー|自家用車|運転して")
_CAR_NO_EN = re.compile(
    r"\b(?:car[:,]?\s*no|no car|without a car|car[- ]?free|(?:don'?t|do not|won'?t|will not) have a car|not driving|"
    r"by (?:public transport|train|bus)|public transport)\b")
_CAR_YES_EN = re.compile(
    r"\b(?:car[:,]?\s*(?:yes|ok)|(?:yes|yeah)[,.]?\s+(?:we\s+have\s+)?(?:a\s+)?car|by car|(?:we|i) (?:have|got|'ve got) a car|have a car|rental car|rent(?:ing)? a car|driving|"
    r"(?:we|i)(?:'ll| will) drive|(?:our|my) car)\b")


def car_mention(user_text: str) -> tuple[bool, str] | None:
    """発話から車の有無を拾う。(値, 根拠の語句)。無ければ None。否定が勝つ。"""
    t = re.sub(r"\s+", "", unicodedata.normalize("NFKC", user_text or ""))
    english = unicodedata.normalize("NFKC", user_text or "").lower().replace("’", "'")
    for pat, value in ((_CAR_NO_JA, False), (_CAR_YES_JA, True)):
        m = pat.search(t)
        if m:
            return value, m.group(0)
    for pat, value in ((_CAR_NO_EN, False), (_CAR_YES_EN, True)):
        m = pat.search(english)
        if m:
            return value, m.group(0)
    return None


def safety_mentions(user_text: str) -> dict[str, tuple[object, str]]:
    """発話から安全に関わる条件を拾う。{key: (value, 根拠の語句)}。

    否定（「犬は連れていかない」「車椅子は不要」）は真偽の項目なら False として返し、
    ほかの項目は拾わない。「一人で」は同行者の語（家族・母…）があれば拾わない。
    """
    t = unicodedata.normalize("NFKC", user_text or "")
    english = t.lower().replace("’", "'")
    t = re.sub(r"\s+", "", t)
    out: dict[str, tuple[object, str]] = {}
    for key, value, pat in _SAFETY_WORDS:
        for m in pat.finditer(t):
            negated = bool(_NEG_AFTER.search(t[m.end(): m.end() + 12]))
            if negated:
                if isinstance(value, bool) and key not in out:
                    out[key] = (False, t[m.start(): m.end() + 6])
                continue
            if key == "party_size" and _COMPANIONS.search(t):
                break
            out[key] = (value, m.group(0))
            break
    for key, value, pat in _SAFETY_WORDS_EN:
        for m in pat.finditer(english):
            if key == "pets" and (
                    _PET_COMPOUND_BEFORE_EN.search(english[:m.start()])
                    or _PET_VENUE_AFTER_EN.search(english[m.end():])):
                continue
            if key == "party_size" and m.group(0) == "solo" and _SOLO_USE_AFTER_EN.search(english[m.end():]):
                continue
            before = " ".join(english[:m.start()].split()[-3:])
            after = " ".join(english[m.end():].split()[:6])
            if (_NEG_BEFORE_EN.search(before)
                    or (isinstance(value, bool) and _NEG_AFTER_EN.search(after))):
                if isinstance(value, bool) and key not in out:
                    out[key] = (False, before + " " + m.group(0) + " " + after)
                continue
            if key == "party_size" and _COMPANIONS_EN.search(english):
                break
            out[key] = (value, m.group(0))
            break
    return out


SAFETY_BOOLS = ("pets", "wheelchair", "has_75plus")


# 地名の語から地域を引く表を作るときに外す語（複数の地域にまたがる・一般的すぎる）
_AREA_GENERIC = {"鳥海山", "鳥海", "鳥海高原", "山頂", "海水浴場", "神社", "牧場", "キャンプ場", "道の駅", "温泉",
                 "湿原", "公園", "海岸", "ビジターセンター", "鳥海温泉", "大物忌神社", "鳥海山大物忌神社"}
_AREA_SPLIT = re.compile(r"[・（）()「」／/\s]+")
# 場所の中の見どころ・施設の名前（site_geo の場所名に出ない語）。地域は含む場所から決めた
_AREA_LANDMARKS = {
    "あがりこ大王": "SITE-0004", "出つぼ": "SITE-0004", "出壺": "SITE-0004", "鳥海マリモ": "SITE-0004",
    "末端崖": "SITE-0004",  # 獅子ヶ鼻湿原（15編・04編。aliases.json の末端崖の別称もここで地域が決まる）
    "蚶満寺": "SITE-0008",  # 象潟・九十九島（04編）
    "鳥海湖": "SITE-0005",  # 御浜の脇（04編）
    "大平山荘": "SITE-0058", "鳥海山荘": "SITE-0030", "河原宿小屋": "SITE-0057",  # 10編・facilities.json
    "花立": "SITE-0025",  # 花立牧場・花立ゲート（09編 3.2）
    "杉沢比山": "SITE-0038",  # 杉沢熊野神社で奉納（09編 8.2）
    "イヌワシみらい館": "SITE-0043", "ハーブワールド": "SITE-0034",  # 場所名の中の短い呼び方
    "勝浦港": "SITE-0028",  # 飛島の港（09編 5.2）
    "胴腹": "SITE-0015",  # 「胴腹の滝」とも書く
    "南由利原": "SITE-0022",  # 南由利原青少年旅行村（矢島の場所。「由利原」だけでは決めない）
    "十里塚": "SITE-0026",  # 十里塚海水浴場（遊佐町。09編 6.3）
    "鳥海高原ライン": "SITE-0030",  # 湯ノ台口への県道368号（09編 3.2）
    # 駅（JR羽越本線・由利高原鉄道）。駅の市町村の地域が1つに決まるものだけ。酒田駅は出発地が多いので弱い語（下）
    "象潟駅": "SITE-0008", "金浦駅": "SITE-0023", "仁賀保駅": "SITE-0020", "遊佐駅": "SITE-0054",
    "吹浦駅": "SITE-0058", "矢島駅": "SITE-0053", "羽後本荘駅": "SITE-0051", "西目駅": "SITE-0051",
    # 道の駅（場所に無いもの。所在地の地域の場所で引く）
    "鳥海ふらっと": "SITE-0016", "道の駅鳥海": "SITE-0016",  # 道の駅鳥海「ふらっと」（遊佐町吹浦）
    "鳥海郷": "SITE-0011", "清水の里": "SITE-0011", "道の駅鳥海郷": "SITE-0011",  # 道の駅「清水の里・鳥海郷」（由利本荘市鳥海町）
}
# 地域を決めない語（覆いだけ）。「由利原」は地域名（本荘・西目・由利原）にも、矢島の場所（南由利原青少年旅行村）にも出る
_AREA_AMBIGUOUS = ("由利原",)
# ひらがなの読み（「ししがはな」「ほこだて」と書く人がいる）。ナレッジにある読み（ししがはな・きさかた・
# もとたき・なそのしらたき・でつぼ）と、地名の一般的な読み。ふつうの言葉と紛れる読みは入れない
# （ふくら＝「ふくらはぎ」、ゆらり＝「ゆらりと」、やじま＝「おやじまで」）
_AREA_READINGS = {
    "ししがはな": "獅子ヶ鼻", "きさかた": "象潟", "もとたき": "元滝",
    "なそのしらたき": "奈曽の白滝", "でつぼ": "出つぼ", "ほこだて": "鉾立", "はらいがわ": "祓川",
    "ゆのだい": "湯ノ台", "とびしま": "飛島", "まるいけさま": "丸池様", "ほったい": "法体",
    "ひゃくたく": "百宅", "かまいそ": "釜磯", "にしはま": "西浜", "にかほこうげん": "仁賀保高原",
    "くじゅうくしま": "九十九島", "ちょうかいこ": "鳥海湖", "たきのこや": "滝の小屋", "ちゅうじまだい": "中島台",
    "なかじまだい": "中島台", "まるいけ": "丸池様", "くわのきだい": "桑ノ木台", "このうら": "金浦",
    "ゆのだいぐち": "湯ノ台口",
}
# 市町村のかなの読み。「ゆざ」だけは短く紛れるので駅・町の形だけ。「さかた」は「きさかた」の中に出るので入れない
_AREA_MUNICIPALITY_READINGS = {"ゆざまち": "遊佐町", "ゆざえき": "遊佐駅"}
# かなとの混ぜ書き（「シシガ鼻」「なその白滝」「まるいけ様」）のための、漢字の部分の読み。発話と語の両方を
# この表でかなにしてから照合する（漢字のままで地名が1つも当たらなかったときだけ）。ほかの地名と紛れる読み
# （仁賀保＝にかほ市と同じ）は入れない
_KANJI_READINGS = {
    "獅子": "しし", "鼻": "はな", "奈曽": "なそ", "白滝": "しらたき", "丸池": "まるいけ", "様": "さま",
    "象潟": "きさかた", "鉾立": "ほこだて", "祓川": "はらいがわ", "法体": "ほったい", "百宅": "ひゃくたく",
    "飛島": "とびしま", "湯の台": "ゆのだい", "中島台": "ちゅうじまだい", "元滝": "もとたき", "桑の木台": "くわのきだい",
    "金浦": "このうら", "釜磯": "かまいそ", "西浜": "にしはま", "九十九島": "くじゅうくしま", "鳥海湖": "ちょうかいこ",
    "滝の小屋": "たきのこや", "出つぼ": "でつぼ", "湿原": "しつげん", "伏流水": "ふくりゅうすい",
    # 計画61：かな書きの名指し（「りゅうがはら」「きゅうあおやまほんてい」）。固有の名前の形だけ
    "竜ヶ原": "りゅうがはら", "旧青山本邸": "きゅうあおやまほんてい", "青山本邸": "あおやまほんてい",
    "十六羅漢": "じゅうろくらかん", "一ノ滝": "いちのたき", "二ノ滝": "にのたき", "法体の滝": "ほったいのたき",
    "玉田渓谷": "たまだけいこく", "牛渡川": "うしわたりがわ", "大物忌神社": "おおものいみじんじゃ",
}
# 市町村名。1つの地域にしか場所が無い市町村だけ地域を持つ（弱い語：ほかの地名があればそちらを採る）。
# にかほ市（象潟・中島台／仁賀保・金浦／鉾立）と由利本荘市（本荘・由利原／矢島・祓川）は地域が決まらないので
# None（地域は決めないが、中の「本荘」などの短い語に拾わせないための覆いになる）
_AREA_MUNICIPALITIES = {
    "遊佐町": "yuza", "遊佐": "yuza", "酒田市": "sakata_yunodai", "酒田": "sakata_yunodai", "酒田駅": "sakata_yunodai",
    "にかほ市": None, "にかほ": None, "由利本荘市": None, "由利本荘": None,
}
_AREA_ORIGIN = ("から", "発", "駅から")  # 「酒田から」は出発地。ほかの地名があればそちらを採る
_AREA_NEGATION = ("以外", "は除", "を除", "じゃな", "ではな", "はやめ", "は避け", "を避け")
# 「象潟か遊佐で」「遊佐と象潟」: 並べた地名は市町村名でも弱くしない（並べたら決めない）
_AREA_LIST = ("か", "と", "や", "または", "あるいは")


def _mention_fold(s: str) -> str:
    """計画58：名指しの表記ゆれ。英語の単語境界と語の長さの下限は保つ。"""
    s = unicodedata.normalize("NFKC", s or "").casefold().translate(str.maketrans("龍瀧澤嶋濱邊邉齋齊", "竜滝沢島浜辺辺斎斎"))
    # カタカナ語の中の「ケ」（「マルイケサマ」）は外さない。漢字のあとの「ケ」（「獅子ケ鼻」）だけ「が」にする。計画61
    s = re.sub(r"[ヶヵ]|(?<=[\u3400-\u9fff々])ケ", "が", s)
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def _fold(s: str) -> str:
    """照合用の正規化：NFKC、空白・中黒を外す、ヶ・ケ・ヵ を「が」、カタカナをひらがなに（ノ→の）。"""
    return re.sub(r"[\s・]+", "", _mention_fold(s))


@dataclass(frozen=True)
class _AreaTerm:
    area: str | None  # None＝地域を決めない語（覆いだけ）
    weak: bool  # 市町村名など。強い語が無いときだけ使う


_TERMS_CACHE: dict[int, tuple[object, dict[str, _AreaTerm]]] = {}


def _area_terms(data) -> dict[str, _AreaTerm]:
    """_build_area_terms の結果をデータごとに1回だけ作る。"""
    hit = _TERMS_CACHE.get(id(data))
    if hit is None or hit[0] is not data:
        hit = (data, _build_area_terms(data))
        _TERMS_CACHE.clear()
        _TERMS_CACHE[id(data)] = hit
    return hit[1]


def _build_area_terms(data) -> dict[str, _AreaTerm]:
    """照合用の語（_fold 済み）→ 地域。場所名・地域名・aliases.json・見どころ・読み・市町村名から作る。

    場所名・地域名は区切って語にし、2つ以上の地域に出る語は捨てる。aliases.json は、見出しが表の語か
    場所名の一部に当たり地域が1つに決まるときだけ、その別称を同じ地域の語にする。
    """
    from app.crud.knowledge_store import load_aliases

    seen: dict[str, set[str]] = {}

    def add(word: str, area: str) -> None:
        w = _fold(word)
        if len(w) >= 2 and w not in _GENERIC_FOLDED:
            seen.setdefault(w, set()).add(area)

    names = [(s.name, s.area) for s in data.sites.values()] + [(n, a) for a, n in data.areas.items()]
    for name, area in names:
        for w in _AREA_SPLIT.split(unicodedata.normalize("NFKC", name)):
            w = re.sub(r"[0-9]+合目$", "", w)
            if len(w) >= 2 and w not in _AREA_GENERIC:
                add(w, area)
                # 「元滝伏流水」を「元滝」とだけ言う人がいるので、末尾の一般語を外した形も語にする
                short = re.sub(r"(伏流水|湿原|渓谷|高原|海岸|海水浴場|園地|牧場|神社|の滝)$", "", w)
                if short != w and len(short) >= 2 and short not in _AREA_GENERIC:
                    add(short, area)
    for word, site_id in _AREA_LANDMARKS.items():
        if site_id in data.sites:
            add(word, data.sites[site_id].area)
    terms = {w: _AreaTerm(next(iter(a)), False) for w, a in seen.items() if len(a) == 1}

    site_names = [(_fold(s.name), s.area) for s in data.sites.values()]
    for canon, aliases in load_aliases().items():
        c = _fold(canon)
        if c in _GENERIC_FOLDED:
            continue
        areas = {t.area for w, t in terms.items() if w == c}
        areas |= {a for n, a in site_names if c in n}
        if len(areas) != 1:
            continue
        area = next(iter(areas))
        for w in [c, *map(_fold, aliases)]:
            if len(w) >= 2 and w not in _GENERIC_FOLDED and terms.get(w, _AreaTerm(area, False)).area == area:
                terms[w] = _AreaTerm(area, False)
    for reading, word in _AREA_READINGS.items():
        t = terms.get(_fold(word))
        if t is not None:
            terms.setdefault(reading, t)
    for name, area in _AREA_MUNICIPALITIES.items():
        if area is None or area in data.areas:
            terms[_fold(name)] = _AreaTerm(area, True)  # 場所名から来た「遊佐」「酒田」も弱い語に置き換える
    for reading, word in _AREA_MUNICIPALITY_READINGS.items():
        t = terms.get(_fold(word))
        if t is not None:
            terms.setdefault(reading, t)
    for w in _AREA_AMBIGUOUS:
        terms[_fold(w)] = _AreaTerm(None, False)
    return terms


def _kana(s: str) -> str:
    """_fold 済みの文字列の、_KANJI_READINGS の漢字をかなにする（長い語から）。"""
    for k in _KANJI_READINGS_FOLDED:
        s = s.replace(k, _KANJI_READINGS_FOLDED[k])
    return s


_KANA_TERMS_CACHE: dict[int, tuple[object, dict[str, _AreaTerm]]] = {}


def _kana_terms(data) -> dict[str, _AreaTerm]:
    """照合用の語をかなにした表。かなにして2つ以上の地域に出る語・短すぎる語は使わない。"""
    hit = _KANA_TERMS_CACHE.get(id(data))
    if hit is None or hit[0] is not data:
        seen: dict[str, set] = {}
        for w, t in _area_terms(data).items():
            k = _kana(w)
            if len(k) >= 3:
                seen.setdefault(k, set()).add(t)
        hit = (data, {k: next(iter(v)) for k, v in seen.items() if len(v) == 1})
        _KANA_TERMS_CACHE.clear()
        _KANA_TERMS_CACHE[id(data)] = hit
    return hit[1]


_GENERIC_FOLDED = {_fold(w) for w in _AREA_GENERIC}
_KANJI_READINGS_FOLDED = dict(sorted(((_fold(k), v) for k, v in _KANJI_READINGS.items()), key=lambda kv: -len(kv[0])))


def area_mention(user_text: str, data, *, allow_origin: bool = True) -> str | None:
    """発話の地名から地域を1つに決める（「飛島へ」「獅子ヶ鼻湿原に」「ししがはな」）。決まらなければ None。

    E1' で LLM の地域の指定は適合率 0.60 だったので、語の照合だけで決める。
    - 長い語を先に当て、その中の短い語は数えない（「象潟口」は鉾立。中の「象潟」は数えない）
    - 「◯◯以外」「◯◯は避けて」は使わない。2つ以上の地域が出たら決めない
    - 市町村名は弱い。プランの地域指定では allow_origin=False で出発地を除く。
      既定は資料検索などの場所の照合向けに出発地も読む。
    """
    t = _fold(user_text)
    hits, any_term = _area_hits(t, _area_terms(data), allow_origin=allow_origin)
    if not any_term:  # 漢字のままで地名が1つも無ければ、かなにして照合する（「シシガ鼻」「なその白滝」）
        hits, _ = _area_hits(_kana(t), _kana_terms(data), allow_origin=allow_origin)
    return next(iter(hits)) if len(hits) == 1 else None


def area_mentions(user_text: str, data, *, allow_origin: bool = False) -> list[str]:
    text = _fold(user_text)
    terms = dict(_area_terms(data))
    aliases = {
        "nikaho_north": ["konoura"],
        "yuza": ["yuza"],
        "kisakata_nakajimadai": ["kisakata", "nakajimadai"],
        "honjo_yurihara": ["honjo", "yurihara"],
        "hokodate_blueline": ["hokodate", "blue line"],
        "yashima_haraigawa": ["yashima", "haraigawa"],
        "sakata_yunodai": ["sakata", "yunodai"],
        "tobishima": ["tobishima"],
    }
    for area, words in aliases.items():
        for word in words:
            terms[_fold(word)] = _AreaTerm(area, False)
    # 出典: chokai_knowledge/data/site_geo.json の sites[].municipality と area。
    # 山上の鉾立・ブルーラインと、名指し専用の飛島は市町村指定から除く。
    municipalities = {
        "nikaho": (["にかほ市", "にかほ", "nikaho"], ["kisakata_nakajimadai", "nikaho_north"]),
        "yurihonjo": (["由利本荘市", "由利本荘", "ゆりほんじょう", "yurihonjo"], ["honjo_yurihara", "yashima_haraigawa"]),
        "sakata": (["酒田市", "酒田", "さかた", "sakata"], ["sakata_yunodai"]),
        "yuza": (["遊佐町", "遊佐", "ゆざまち", "ゆざ", "yuza"], ["yuza"]),
    }
    for key, (words, _) in municipalities.items():
        for word in words:
            terms[_fold(word)] = _AreaTerm("municipality:" + key, False)
    hits, any_term = _area_hits(text, terms, allow_origin=allow_origin)
    if not any_term:
        hits, _ = _area_hits(_kana(text), _kana_terms(data), allow_origin=allow_origin)
    for key, (_, areas) in municipalities.items():
        if "municipality:" + key in hits:
            hits.update(areas)
    return [a for a in data.areas if a in hits]


def _area_hits(t: str, terms: dict[str, _AreaTerm], *, allow_origin: bool = True) -> tuple[set[str], bool]:
    """(決まった地域の集合（強い語、無ければ弱い語）, 何かの語に当たったか)。"""
    found: list[tuple[int, int, _AreaTerm]] = []
    for w, term in terms.items():
        i = t.find(w)
        while i >= 0:
            found.append((i, i + len(w), term))
            i = t.find(w, i + 1)
    taken: list[tuple[int, int]] = []
    strong: set[str] = set()
    weak: set[str] = set()
    ends = {j for _, j, _ in found}
    for i, j, term in sorted(found, key=lambda x: (x[0] - x[1], x[0])):  # 長い語から
        if any(i < b and a < j for a, b in taken):
            continue
        taken.append((i, j))
        after = t[j: j + 4]
        if term.area is None or after.startswith(_AREA_NEGATION):
            continue
        origin = after.startswith(_AREA_ORIGIN) or bool(re.search(r"(?:from|depart(?:ing)?(?: from)?)$", t[:i]))
        if origin and not allow_origin:
            continue
        # 前の並べ方は、その前が地名で終わるときだけ（「子どもと遊佐で」の「と」は並べ方ではない）
        listed = not origin and (after.startswith(_AREA_LIST) or any(
            t[:i].endswith(c) and i - len(c) in ends for c in _AREA_LIST))
        (weak if (term.weak and not listed) or origin else strong).add(term.area)
    return strong or weak, bool(found)


def _bare_number_while_asking(user_text: str, shown_status: str | None) -> bool:
    """日付・時刻の聞き返し中だけ裸の数字も案内対象にする（設計書 2026-10-18 §4.6）。"""
    return shown_status in ("need_time", "need_date", "need_question") and re.fullmatch(
        r"\s*\d{1,2}\s*", unicodedata.normalize("NFKC", user_text)
    ) is not None


_INTEREST_WORDS = {
    "mountain": ("山|登山|山歩き|登[りるれろ]|のぼ[りるれろ]", r"hik(?:e|ing)|mountain|summit"),
    "wetland_forest": ("森|湿原|ブナ|林|紅葉", "forest|wetland|beech|woods|autumn leaves|fall colors"),
    "water": ("水|湧水|滝|海|川|池", "water|spring|waterfall|sea|coast|lake"),
    "faith_history": ("歴史|神社|寺|信仰|史跡|文化", "history|historic|shrine|temple|heritage"),
    "food": ("食|グルメ|ごはん|ご飯|料理|名物", "food|eat|lunch|cuisine|local dishes"),
    "onsen": ("温泉|湯", "onsen|hot spring|bath"),
    "snow": ("雪|スキー|スノー", "snow|ski"),
    "drive_cycle": ("ドライブ|サイクリング|自転車", "drive|cycling|bike"),
}


_PLACE_NAMES = re.compile(r"鳥海(?:山麓|山|高原|ブルーライン)?|湯ノ台|祓川|\b(?:mt\.?|mount)\s*chokai\b|\bchokai(?:san|-san)?\b", re.I)


def mask_place_names(text: str) -> str:
    return _PLACE_NAMES.sub(lambda m: " " * len(m.group()), text)


def _en_word(en: str) -> str:
    """英語の関心の語を語境界で、複数形（waterfalls・lakes）も拾う（実機の指摘 2026-10-21）。"""
    return r"\b(?:" + en + r")s?\b"


_NEGATIVE_CUE = (r"少なめ|減らし|はいらない|は要らない|は避け|抜き|なし", r"\b(?:less|fewer|no more|skip|avoid|not into)\b")
_POSITIVE_CUE = (r"もっと|多め|中心|重視|メイン|好き|がいい|にして|を増や", r"\b(?:more|prefer|love|focus on|mostly|want(?:s|ed)?)\b")
# 「見たい・行きたい」は願望の合図（研究者の指示 2026-10-22）：確定ではなく推定の重み（W_STRONG）で観測し、言葉は残す
_WISH_CUE = (r"見たい|行きたい|入りたい|食べたい|歩きたい|楽しみたい|やりたい|したい|登[りるれろ]|のぼ[りるれろ]",
             r"\b(?:would like|'d like|hoping|hope to|looking forward|keen on|interested in)\b")


def explicit_preference_phrase(tag: str, user_text: str, lang: str = "ja", wish: bool = False) -> str:
    """明示の好みの語句（「もっと滝を」「温泉が好き」）を発話の文の部分から取る（計画15）。

    タグの語と好みの合図（もっと・好き…。wish=True なら「見たい・行きたい」も）が同じ文の部分にあるものだけ。
    「滝は昨日見た。もっと滝を」で「滝は昨日見た」を引かない（レビューの指摘 2026-10-21）。無ければ空（本人の言葉は残さない）。
    """
    ja, en = _INTEREST_WORDS[tag]
    word = ja if lang != "en" else _en_word(en)
    cue = _POSITIVE_CUE[lang == "en"] + ("|" + _WISH_CUE[lang == "en"] if wish else "")
    for part in re.split(r"[。！？.!?、,\n]", user_text):
        norm = mask_place_names(unicodedata.normalize("NFKC", part).lower())
        if re.search(word, norm, re.I) and re.search(cue, norm):
            return part
    return ""


def explicit_interest_mentions(user_text: str, lang: str = "ja") -> list[tuple[str, str]]:
    """対話試験 2026-10-19 追加ラウンド：明示の好みだけをチップ相当で拾う。

    日本語は体験名を除いた文の部分一致、英語は空白を保ち語境界で照合する。
    """
    text = mask_place_names(unicodedata.normalize("NFKC", user_text or "").lower()).strip()
    if _QUESTION.search(text) or _DAY_TRIP_ONLY.search(text) or "日帰り" in text:
        return []
    negative, positive = _NEGATIVE_CUE[lang == "en"], _POSITIVE_CUE[lang == "en"]
    direction = "avoid" if re.search(negative, text) else "like" if re.search(positive, text) else None
    if direction is None:
        return []
    return [(tag, direction) for tag, (ja, en) in _INTEREST_WORDS.items()
            if (lang != "en" and re.search(ja, text)) or re.search(_en_word(en), text)]


def wish_interest_mentions(user_text: str, lang: str = "ja") -> list[str]:
    """「〜を見たい・行きたい」の願望だけの関心（明示の好みの合図が無いもの）。推定の重みで観測する。"""
    text = mask_place_names(unicodedata.normalize("NFKC", user_text or "").lower()).strip()
    if _QUESTION.search(text) or _DAY_TRIP_ONLY.search(text) or "日帰り" in text:
        return []
    if has_negative_cue(text) or re.search(_NEGATIVE_CUE[lang == "en"], text) or not re.search(_WISH_CUE[lang == "en"], text):
        return []
    return [tag for tag in _INTEREST_WORDS if explicit_preference_phrase(tag, user_text, lang, wish=True)]


def has_question_clause_after_request(text: str) -> bool:
    """対話試験 2026-10-19 追加ラウンド：要望の後の独立した質問節を拾う。"""
    clauses = [m.group().strip() for m in re.finditer(r"[^。．.!！?？\n]+[。．.!！?？\n]*", text or "")
               if m.group().strip()]
    return len(clauses) >= 2 and any(_QUESTION.search(c) for c in clauses[1:])


# Lexical families: Japanese stems cover inflections; English alternatives keep word boundaries.
# Bare seeing/walking and biographical "一人暮らし" are deliberately not value cues.
_VALUE_BROAD_CUES = {
    "view": r"景色|風景|眺[めむ]|ながめ|見渡|絶景|夕日|夕陽|朝日|朝焼け|夕焼け|紅葉|花(?!火大会)|星空|海を見|きれいな|綺麗な|美し|写真|五感|自然を感じ|\b(?:scenery|scenic|views?|vistas?|sunsets?|sunrises?|beautiful|photograph\w*|photos?|pictures?|soak in)\b(?!\s+hotel\b)",
    "learn": r"知[るりろ]|学[ぶびべばん]|まな[ぶびべばん]|解説|ガイドの話|仕組み|成り立ち|由来|歴史|なぜ|なるほど|\b(?:learn\w*|discover\w*|histor\w*|stories behind|explain\w*|guides?|understand\w*|how .{0,30}formed)\b",
    "move": r"登[るりろ]|のぼ[るりろ]|登山|山登り|ハイキング|トレッキング|カヌー|サイクリング|自転車|汗|達成感|(?:体|からだ)を動か|運動|アクティブ|思いっきり|しっかり歩|歩きごたえ|やり[き切]|\b(?:hik(?:e|es|ing)|active|climb\w*|paddl\w*|cycl\w*|bik\w*|exercise\w*|adventur\w*|work ?out|challenge\w*|sweat)\b",
    "rest": r"^気分転換(?:したい)?$|まったり|ゆったり|のんびり|くつろ|寛[ぐぎげ]|癒|ほっと|疲れを[と取]|予定を詰めず|ひと息|ひといき|ひと(?:休|やす)み|ぼ[ーお]+っと|ぼんやり|ゆっくり(?!歩)|静か|リラックス|\b(?:peaceful|quiet|rest(?:ing|ful)?|relax\w*|laid[- ]back|slow pace|chill\w*|take it easy|unwind\w*|slow down)\b",
    "local": r"地元(?!の(?:友|家族|親戚))|郷土|文化|(?<!一人)暮らし|伝統|祭[り典]?|信仰|神社(?!の(?:由来|歴史))|人と[ふ触]れあ|方言|土地の|\b(?:locals?|shrines?|cultur\w*|tradition\w*|way of life|community|people used to live)\b",
    "unique": r"ここだけ|ここでしか|ここならでは|(?:ほか|他)では(?:味わえ|でき)ない|この(?:時期|季節)(?:にしか|だけ)|今だけ|限定|珍し|特別な|\b(?:unique|one[- ]of[- ]a[- ]kind|only here|rare|special|unusual|(?:can't|cannot|can not) do anywhere else)\b",
}
# Strong cues describe how to spend the day; subjects/activities require the values question.
_VALUE_STRONG_CUES = {
    "view": r"景色を(?:見[たにる]|眺め|ながめ|楽し)|風景を(?:見[たにる]|眺め|楽し)|眺[めむ]|ながめ|見渡|絶景|五感|自然を感じ|\b(?:scenery|views?|vistas?|soak in)\b(?!\s+hotel\b)",
    "learn": r"知りたい|学[ぶびべばん]|まな[ぶびべばん]|解説を聞|ガイドの話を聞|仕組み|成り立ちを知|由来を知|なるほど|\b(?:learn\w*|discover\w*|stories behind|understand\w*|how .{0,30}formed)\b",
    "move": r"運動したい|思い切り|汗をか|達成感|(?:体|からだ)を動か|アクティブ|思いっきり|歩きごたえ|やり[き切]|\b(?:get active|active day|challenge\w*|work ?out|work up a sweat|get(?:ting)? moving|keep moving|stay active|move (?:around|my body))\b",
    "rest": r"^気分転換(?:したい)?$|まったり|ゆったり|のんびり|くつろ|寛[ぐぎげ]|癒|ほっと|疲れを[と取]|予定を詰めず|ひと息|ひといき|ひと(?:休|やす)み|ぼ[ーお]+っと|ぼんやり|ゆっくり(?!歩)|静かに(?:過ご|自然を感じ)|リラックス|\b(?:peaceful day|quieter day|rest(?:ing|ful)?|relax\w*|laid[- ]back|slow pace|chill\w*|take it easy|unwind\w*|slow down)\b",
    "local": r"地元の(?:暮らし|人|食|味|文化|生活|行事|お?祭)|地元ならでは|郷土|暮らしに[ふ触]れ|土地の|信仰に[ふ触]れ|人と[ふ触]れあ|\b(?:local (?:life|culture|way of life)|meet locals|way of life|people used to live)\b",
    "unique": r"ここだけ|ここでしか|ここならでは|(?:ほか|他)では.{0,12}ない|この(?:時期|季節)(?:にしか|だけ)|珍しい体験|\b(?:unique to|one[- ]of[- ]a[- ]kind|only here|(?:can|could) only (?:do|see|find|experience|have) (?:\w+ ){0,2}here|(?:can't|cannot|can not) do anywhere else|once[- ]in[- ]a[- ]lifetime)\b",
}
_VALUE_STRAIN = re.compile(r"疲れ[るた]|きつ[いく]|しんど|\b(?:strenuous|tiring|exhausting)\b", re.I)
_VALUE_NEG_AFTER = re.compile(
    r"^(?:(?:を|が|は|も|する|の|こと|したり|し|た|み|び|き|り|す|く|め|る|たい|たく|するの|したい|はしたく|はし|はする|はするの)|\s){0,8}"
    r"(?:ない|な[いく]|ません|苦手|避けたい|嫌|いや|したくない|たくない|いらない|要らない|結構です|興味[がは]ない|ちょっと)")
_VALUE_NEG_BEFORE_EN = re.compile(
    r"\b(?:not interested in|nothing too|not too|nothing|not|no|don't|do not|never|avoid|hate|dislike)\s+(?:(?:\w+|to)\s+){0,4}$")
_VALUE_FACT_QUESTION = re.compile(
    r"とは|意味|何ですか|どんな意味|\bwhat (?:does|is|are)\b|\bdefine\b", re.I)

_OMAKASE_VALUES = re.compile(r"おまかせ|お任せ|任せ|なんでも|何でも|surprise me|up to you|leave it to you", re.I)


def _mask_value_names(text, data=None):
    text = mask_place_names(unicodedata.normalize("NFKC", text or "").lower())
    data = data or get_planning_data()
    names = {a.title for a in data.activities.values()} | {s.name for s in data.sites.values()}
    names.update(a.name("en") for a in data.activities.values())
    names.update(s.display_name("en") for s in data.sites.values())
    names.update(alias for a in data.activities.values() for alias in (a.raw.get("aliases") or []))
    for name in sorted(names, key=lambda n: (-len(n), n)):
        term = unicodedata.normalize("NFKC", name).lower()
        if len(term) >= 2:
            text = text.replace(term, " " * len(term))
    return text


def value_mentions(text: str, lang: str = "ja", broad: bool = False) -> tuple[list[ValueId], list[ValueId]]:
    """Extract explicit values; broad topics are valid only as values-question answers."""
    text = _mask_value_names(text).replace("’", "'")
    # Pace wishes are already observed together with effort (計画31).
    text = re.sub(r"しっかり歩(?:きたい|きたくない)?|体を動かしたい|ゆっくり歩きたい", "", text)
    cues = ({v: f"(?:{cue})|(?:{_VALUE_BROAD_CUES[v]})"
             for v, cue in _VALUE_STRONG_CUES.items()} if broad else _VALUE_STRONG_CUES)
    likes, dislikes = [], []
    # Scope negation to a clause, so "don't relax, learn instead" stays positive for learn.
    for clause in re.split(r"[。.!、,;\n]|\bbut\b|けど|ですが", text):
        if (_VALUE_FACT_QUESTION.search(clause) or is_question(clause)
                or re.search(r"一人暮らし|ひとり暮らし", clause)) and not re.search(r"知りたい", clause):
            continue
        # A bare compound describes a subject rather than a travel preference.
        if re.fullmatch(r"\s*solo climb(?:er|ing)?\s*", clause):
            continue
        hits = sorted((m.start(), v, m) for v, cue in cues.items()
                      for m in re.finditer(cue, clause, re.I))
        for _, value, match in hits:
            before, after = clause[:match.start()], clause[match.end():]
            neg = (_VALUE_NEG_AFTER.search(after) or _VALUE_NEG_BEFORE_EN.search(before)
                   or re.search(r"^.{0,18}(?:興味[がは]ない|いらない|要らない|結構です|したくない|たくない)", after)
                   or re.search(r"^\s*(?:is |are )?(?:not for me|doesn't interest me|isn't for me)", after))
            # Walking aversion is clear; walking difficulty alone is an effort constraint.
            dest = dislikes if neg else likes
            if value not in dest:
                dest.append(value)
        for strain in _VALUE_STRAIN.finditer(clause):
            if (_VALUE_NEG_BEFORE_EN.search(clause[:strain.start()])
                    or re.search(r"^(?:の|こと|は|が|のは|のが|は |が )*(?:ちょっと|嫌|いや|苦手|避けたい|無理)", clause[strain.end():])):
                if "move" not in dislikes:
                    dislikes.append("move")
        if re.search(r"歩(?:く|き)(?:の)?(?:は|が)?(?:嫌|いや|苦手|避けたい|たくない)", clause):
            if "move" not in dislikes:
                dislikes.append("move")
    return [v for v in likes if v not in dislikes], dislikes


def pending_values_answer_guard(turn: PlanTurn) -> bool:
    """Only a short answer to the displayed values question, without other intake facts."""
    shown = turn.plan_payload
    if not (shown and shown.status == "need_question" and shown.question
            and shown.question.key == "values"):
        return False
    from app.usecases.pending_reply import pending_answer
    if not pending_answer(shown, turn.user_text, turn.lang, (turn.now or datetime.now(JST)).date(), get_planning_data()):
        return False
    from app.usecases.planning.origin import stated_origin
    if stated_origin(turn.user_text, get_planning_data(), turn.lang):
        return False
    text = unicodedata.normalize("NFKC", turn.user_text or "").lower()
    today = (turn.now or datetime.now(JST)).date()
    # A shortcut must not swallow other requests or intake facts.
    # 価値の問いへの答えでは「〜を知りたい」は問いではない（learn の答え）。疑問の形・疑問詞だけを問いとみる
    asks = bool(re.search(r"[?？]|どこ|いつ|なに|何|どう|どれ|いくら|ですか|ますか|でしょうか|教えて|\b(?:what|where|when|which|how (?:much|long|far|do|can)|is there|are there|can i|can we)\b", text))
    if (len(text) > 160 or asks or re.search(r"\d", text)
            or find_date_phrases(text, today) or safety_mentions(text) or car_mention(text)
            or re.search(r"雨が心配|\bworried about rain\b", text)
            or _CHILD_JA.search(text) or _COMPANIONS.search(text) or _COMPANIONS_EN.search(text)
            or re.search(r"(?<!自転)車|ペット|犬|猫|同行|二人|三人|夫婦|午前|午後|朝|昼|夜|夕方|時刻|週|曜日|今日|明日|来月|今月|今度|\b(?:car|children|kids?|party|friends?|family|couple|two|three|morning|afternoon|evening|night|noon|hours?|time|week|month|today|tomorrow)\b", text)
            or _mask_value_names(re.sub(r"鳥海山|鳥海|mt\.? ?chokai|chokai", "", text)) != re.sub(r"鳥海山|鳥海|mt\.? ?chokai|chokai", "", text)):
        return False  # 公園そのもの（鳥海山）は場所の指定ではない。ほかの地名・体験名は LLM の道すじへ
    return bool(text.strip())


def pending_values_action(turn: PlanTurn) -> PlanAction | None:
    """Recognized free text answers the latest values question just like a tap."""
    if not pending_values_answer_guard(turn):
        return None
    text = turn.user_text
    likes, _ = value_mentions(text, turn.lang, broad=True)
    if likes:
        return PlanAction(kind="set_condition", key="values", value=",".join(likes[:2]))
    if _OMAKASE_VALUES.search(turn.user_text):
        return PlanAction(kind="set_condition", key="values", value="omakase")
    return None


async def answer_pending_values(turn: PlanTurn, settings: Settings) -> PlanPayload | None:
    action = pending_values_action(turn)
    if action is None:
        return None
    _, dislikes = value_mentions(turn.user_text, turn.lang, broad=True)
    return await apply_pending_values_answer(turn, settings, action, dislikes)


async def apply_pending_values_answer(
    turn: PlanTurn, settings: Settings, action: PlanAction, dislikes: list[ValueId],
) -> PlanPayload:
    """Shared tap-equivalent application; router persists observations and transcript."""
    now = turn.now or datetime.now(JST)
    state = turn.current_state()
    apply_value_words(state, [], dislikes, source="text")
    if turn.weather is not None:
        payload = plan(state, now, turn.weather, action, data=get_planning_data(settings), lang=turn.lang)
    else:
        payload = await build_plan(state, action, now=now, settings=settings, lang=turn.lang)
    # 計画61：価値の札に話題の語で答えたときも、受け止めではその語を映す。
    if payload.question and not any(value_mentions(turn.user_text, turn.lang)):
        topic = re.search(r'紅葉|温泉|滝|autumn leaves|fall colors|hot springs?|waterfalls?', turn.user_text, re.I)
        if topic:
            ack = tr('intake.topic', turn.lang, topic=topic[0])
            payload.question.lead = ack + (' ' if turn.lang == 'en' else '')
            payload.question.text = payload.question.lead + tr('values.cards_after_ack', turn.lang)
    payload = await finalize_turn_question(payload, turn, settings)
    shown = turn.plan_payload
    if payload.status == "need_experience":
        payload.notes, payload.date_chips = list(shown.notes), list(shown.date_chips)
    else:
        carry_period(shown, payload, turn.lang)
    turn.payloads.append(payload)
    return payload


def _apply_values(args, out, state, text, lang, data, *, explicit):
    likes, dislikes = value_mentions(text, lang)
    for item in args.values:
        evidence = _mask_value_names(item.evidence, data).strip()
        if _OMAKASE_VALUES.search(item.evidence or ""):
            # 「おまかせで」から価値を推さない（計画32 の対話の台本 EXP-003：「景色を大事にしますね」と出た）
            out.dropped.append("values:" + item.value)
            continue
        if (item.value in (likes if item.direction == "like" else dislikes) or item.value in value_mentions(item.evidence, lang)[item.direction != "like"]) and evidence_ok(item.evidence, text) and evidence and evidence_ok(evidence, _mask_value_names(text, data)):
            dest = likes if item.direction == "like" else dislikes
            if item.value not in dest:
                dest.append(item.value)
        else:
            out.dropped.append("values:" + item.value)
    if explicit and (likes or _OMAKASE_VALUES.search(text)):
        out.state.chosen_values = []
        if likes:
            choose_values(out.state, likes[:2], source="text")
        if "values" not in out.state.asked:
            out.state.asked.append("values")
        _push_history(out.state, "choose", ",".join(likes[:2]) or "omakase", "values", None)
        if dislikes:
            apply_value_words(out.state, [], dislikes, source="text")
    else:
        recent = [h for h in out.state.history if h.seq > max((h.seq for h in state.history), default=0) and h.kind == "value" and h.reason == "refine"]
        observed = {h.target for h in recent}
        apply_value_words(out.state, [v for v in likes if v not in observed],
                          [v for v in dislikes if v not in observed], source="refine")
        for value in likes:
            if value not in out.state.chosen_values and len(out.state.chosen_values) < 2:
                out.state.chosen_values.append(value)


def day_shape_request(text: str) -> bool:
    return bool(_day_shape_actions(text))


def _day_shape_actions(text: str, data=None, state=None, current_slots=None) -> list[tuple[str, object]]:
    text = unicodedata.normalize("NFKC", text).lower()
    if is_question(text) or re.search(r"しなくていい|なくていい|入れない|追加しない|増やさない|減らさない|don't|do not|\bnot\b", text):
        return []
    actions = []
    period = "morning" if re.search(r"午前|morning", text) else "afternoon" if re.search(r"午後|afternoon", text) else None
    lunch = bool(re.search(r"お昼|昼食|lunch", text))
    if lunch:
        if re.search(r"午前の(?:体験の)?近く|near.*morning", text):
            return [("lunch_position", "morning")]
        if re.search(r"午後の(?:体験の)?近く|near.*afternoon", text):
            return [("lunch_position", "afternoon")]
        if re.search(r"途中|中間|between|halfway|on the way", text):
            return [("lunch_position", "between")]
        if data is None:
            return [("lunch_near", None)] if re.search(r"近く|near|で|\bat\b", text) else []
        if re.search(r"近く|near", text):
            matches = []
            from app.usecases.caveats import EN_PLACE_ALIASES
            for alias, name in sorted(EN_PLACE_ALIASES.items(), key=lambda x: -len(x[0])):
                if re.search(r"\b" + re.escape(alias) + r"\b", text):
                    text = text.replace(alias, name)
            for a in data.activities.values():
                ja, en = _mention_terms(a, data)
                en.add(a.name("en"))
                for term in ja | en:
                    if len(term) >= 2 and term.lower() in text:
                        matches.append((len(term), a.id))
            for spot in data.lunch_spots.values():
                for name in spot.name.values():
                    if name.lower() in text:
                        matches.append((len(name), spot.id))
            if matches:
                return [("lunch_near", max(matches)[1])]
            for sid, site in data.sites.items():
                if site.name.lower() in text or site.display_name("en").lower() in text or any(alias.lower() in text for alias in _place_aliases().get(site.name, [])):
                    return [("lunch_near", sid)]
        kinds = {"farm": r"牧場|farm", "michinoeki": r"道の駅|roadside station", "visitor_center": r"ビジターセンター|visitor cent(?:er|re)", "lodge": r"山荘|小屋|lodge|hut", "onsen": r"温泉|onsen|hot spring", "food_experience": r"そば|soba"}
        spots = [x for x in data.lunch_spots.values() if any(n.lower() in text for n in x.name.values()) or re.search(kinds.get(x.kind, r"(?!)"), text)]
        if spots:
            from app.usecases.planning.travel import travel_minutes
            rows = current_slots or {}
            before = [a for k, a in rows.items() if k.split("#")[0] == "morning" and a in data.activities]
            after = [a for k, a in rows.items() if k.split("#")[0] == "afternoon" and a in data.activities]
            sites = [data.activities[a].first_site for a in before[-1:] + after[:1]]
            named = [x for x in spots if any(n.lower() in text for n in x.name.values())]
            spots = named or spots
            spot = min(spots, key=lambda x: (sum(travel_minutes(data, x.site_id, site)[0] for site in sites), x.id))
            return [("lunch_spot", spot.id)]
        return []
    if period and re.search(r"だけ|\bonly\b", text):
        for tag, patterns in _INTEREST_WORDS.items():
            if any(re.search(p, text, re.I) for p in patterns):
                return [("period_tag", period+":"+tag), ("count_"+period, 1)]
    if re.search(r"もう(?:1|一)つ|もっと入れ|詰め込|(?:add|one more|another).*?(?:stop|morning|afternoon)|one more", text):
        actions.append(("count_"+(period or "total"), "+1"))
        if "詰め込" in text or "pack" in text:
            actions.append(("pace", "full"))
    elif re.search(r"もっと少なく|減らして|少なめ|fewer stops|less stops|remove.*stop", text):
        actions.append(("count_"+(period or "total"), "-1"))
        if re.search(r"ゆっくり|のんびり|relax|slow|easy", text):
            actions.append(("pace", "slow"))
    return actions


def apply_args(args: PlanDayArgs, state: PlanState, user_text: str, today: Date, data,
               now_minutes: int | None = None, date_from_text: bool = True,
               time_from_text: bool = False, lang: str = "ja",
               shown_status: str | None = None, shown_activity_names: tuple[str, ...] = (),
               explicit_values: bool = False, current_slots: dict | None = None,
               values_card: bool = False, origin_answer: bool = False) -> Applied:
    """§6.5 の検査をして状態に当てる（元の state は変えない）。

    now_minutes は今の時刻（JST の0時からの分）。「今から」を今日の出発にするのに使う。
    time_from_text は、start_text・end_text が無いとき発話の時刻の語句を読むか（聞き返しへの打ち込みの答え：
    設計書 2026-10-17 §5.2・§5.3。「午後からで」）。
    lang は注記・チップ・警告の文の言語だけ（設計書 2026-10-17 §7）。
    """
    from app.usecases.planning.intake_read import correction, interest_text
    preference_scope = interest_text(user_text) if state.intake and correction(user_text) else user_text
    if state.intake and correction(user_text):
        state = state.model_copy(deep=True)
        state.interests.clear()
        state.focus = None
        args = args.model_copy(update={'interest_changes': [c for c in args.interest_changes if evidence_ok(c.evidence, preference_scope)]})
    # Mask only the lunch clause, preserving independent wishes in other clauses.
    lunch_pattern = r"(?:お昼|昼食|\blunch\b)[^。、,.;；!！\n]*?(?=[。、,.;；!！\n]|\s+\b(?:and|but)\b|$)"
    lunch_matches = list(re.finditer(lunch_pattern, user_text, re.I)) if any(k.startswith('lunch_') for k, _ in _day_shape_actions(user_text, data, state, current_slots)) else []
    preference_text = preference_scope
    if lunch_matches:
        def outside(item):
            return not any(item.evidence and item.evidence.lower() in m.group().lower() for m in lunch_matches)
        args = args.model_copy(update={k: [x for x in getattr(args, k) if outside(x)] for k in ('interest_changes', 'values', 'avoid')})
        preference_text = re.sub(lunch_pattern, '', preference_scope, flags=re.I)
    shape = _day_shape_actions(user_text, data, state, current_slots)
    if shape and not any(k == "period_tag" for k, _ in shape) and not explicit_interest_mentions(user_text, lang) \
            and args.interest_changes:
        # 「午前にもう1つ入れたい」「Add one more stop in the morning」に LLM が関心を付けた（実機：More wetlands…）。
        # 一日の形の言葉で、関心の語が無ければ関心は変えない（計画33）
        out_dropped = [f"interest:{x.tag}" for x in args.interest_changes]
        args = args.model_copy(update={"interest_changes": []})
    else:
        out_dropped = []
    out = Applied(state=state.model_copy(deep=True))
    out.dropped.extend(out_dropped)
    if _DAY_TRIP_ONLY.search(unicodedata.normalize("NFKC", user_text).lower()) and not re.search(r"泊まってる|泊まっている|ホテルから|旅館から|staying at|from (?:the |my )?(?:hotel|inn)", user_text, re.I):
        out.hints.append(tr("answer.day_trip_only", lang))

    def lab(tag: str) -> str:
        return tag_label(data, tag, lang)

    def act(key: str, value) -> bool:
        before = out.state.model_copy(deep=True)
        try:
            res = apply_action(out.state, PlanAction(kind="set_condition", key=key, value=value),
                               today=today, data=data, current_area=None, current_slots={}, lang=lang)
        except ActionError as e:
            out.dropped.append(f"{key}:{e}")
            return False
        old = getattr(before.conditions, key).value
        out.state = res.state
        if str(old) != str(value) and res.change_note:
            out.notes.append(res.change_note)
        return True

    # date_from_text=False（表示中のプランがある）なら、date_text の無い発話の日付の語句は日付にしない
    # （設計書 2026-10-17 §5.3：「明日は雨ですか？」「10月25日の駐車場は？」は質問。明日で組み直さない）
    d = resolve_date(args.date_text, user_text, today) if args.date_text or date_from_text else None
    choices = ambiguous_date_choices(user_text, today) if (date_from_text or args.date_text or _proposes_date(user_text, today)) else []
    if choices:
        out.state.pending_date_choices = choices
        out.changed = True
    if args.date_text and d is None:
        out.dropped.append(f"date_text:{args.date_text}")
    if d is not None:
        out.state.pending_date_choices = []
    if d is not None and (d != out.state.conditions.visit_date.value
                          or out.state.conditions.visit_date.status != "confirmed"):
        act("visit_date", d.isoformat())
    elif (d is None and shown_status == "ok" and out.state.conditions.visit_date.value is not None
            and not is_question(user_text)):
        # 「やっぱり来週」「11月中旬にしたい」：表示中のプランの日付と重ならない幅のある期間が言われ、1日に解けない
        # ときは、日付を未定に戻して聞き直す（期間の候補のチップと会話の中のカレンダー。実機 2026-10-21）。
        # 質問（「来週は雨ですか？」）は対象外
        period = find_period(user_text, today) or find_period(args.date_text, today)
        current = out.state.conditions.visit_date.value
        if period is not None and not (period.start <= current <= period.end):
            out.state.conditions.visit_date = DateCond()
            out.state.pinned = {}
            out.changed = True
            out.notes.append(tr("change.date_period", lang, label=period.label))
    if _bare_number_while_asking(user_text, shown_status) and (args.start_text or args.end_text):
        # 聞き返しへの裸の数字（"2"）に LLM が補った時刻（"2 pm"）は発話に無いので採らない。
        # チップで選んでもらい、§4.6 の1行を出す（設計書 2026-10-18 §4.2）
        out.dropped.extend(f"{k}:{v}" for k, v in (("start_text", args.start_text),
                                                   ("end_text", args.end_text)) if v)
        args = args.model_copy(update={"start_text": None, "end_text": None})
    # 最新発話に時刻の根拠が無ければ、LLM の補った時刻を確定しない。
    parsed_utterance = parse_time_text(user_text, sun_times(out.state.conditions.visit_date.value or today))
    updates = {}
    for key in ("start_text", "end_text"):
        value = getattr(args, key)
        if value and not parsed_utterance and value not in user_text:
            out.dropped.append(f"{key}:{value}")
            updates[key] = None
    if updates:
        args = args.model_copy(update=updates)
    time_resolved = _apply_time_texts(args, out, today, now_minutes, act,
                                      user_text if time_from_text or args.start_text or args.end_text else None, lang)
    # 本文を読んだが日付・時刻・期間のどれにも解けない場合だけ案内する（設計書 2026-10-18 §4.6）。
    if ((date_from_text or time_from_text) and (looks_like_datetime(user_text)
            or _bare_number_while_asking(user_text, shown_status))
            and d is None and not choices and not time_resolved
            and find_period(user_text, today) is None and find_period(args.date_text, today) is None
            # 宿泊・複数日の案内が出る手では、数字（2泊3日）の説明はその案内に任せる（対話試験 2026-10-19）
            and tr("answer.day_trip_only", lang) not in out.hints):
        out.hints.append(tr("answer.unparsed_datetime", lang))

    # Pace wishes only: 「ゆっくり休める温泉」 describes a facility, not pace.
    # Explicit model effort wins. Questions and negated wishes never infer effort.
    # 価値の移り（rest↔move）は LLM が体力を渡したときも同じに当てる（計画32 の実機：「もっとゆっくりしたい」で move が下がらなかった）
    if not is_question(user_text):
        pace_text = unicodedata.normalize("NFKC", user_text).lower()
        # 計画57：条件の語（画面の「体力」の値）をそのまま言ったときは、LLM が体力を渡さなくても当てる
        # （実機の評価：「Change the activity level to Active」で effort が渡らず、プランが変わらなかった）
        named = _named_effort(pace_text)
        if named:
            # 文の名指しが LLM の値より優先（LLM が「normal」を渡して変わらなかった）
            args = args.model_copy(update={"effort": None})
            act("effort", named)
        elif re.search(r'(?:ゆったり|らく|楽|ふつう|普通|しっかり|\b(?:easy|normal|moderate|active|hard)\b)', pace_text) and re.search(r'じゃなく|ではなく|じゃない|ではない|でなく|\b(?:not|no|rather than|instead of)\b', pace_text):
            args = args.model_copy(update={"effort": None})
        negated = re.search(r"ない|なく|ません|ではなく|じゃなく|not\b|don't\b|do not\b|no\b", pace_text.replace("無理なく", "").replace("疲れない", ""))
        if not negated:
            easy = r"ゆっくり(?:したい|歩きたい|回りたい|過ごしたい|め)|のんびり(?:したい|過ごしたい|歩きたい)|楽に|らくに|無理なく|疲れない|\b(?:take it easy|slower pace|more relaxed|less walking|easier)\b"
            hard = r"しっかり歩きたい|がっつり|きつくても|\b(?:more hiking|harder|challenging)\b"
            if re.search(easy, pace_text) or (re.search(r"少なく|減らして|少なめ|fewer|less stops", pace_text) and re.search(r"ゆっくり|のんびり", pace_text)):
                if args.effort is None and not named:
                    act("effort", "easy")
                if not explicit_values:
                    observe_value(out.state, "rest", 2, 1, source="refine")
                    observe_value(out.state, "move", -1, 1, source="refine")
            elif re.search(hard, pace_text):
                if args.effort is None and not named:
                    act("effort", "hard")
                if not explicit_values:
                    observe_value(out.state, "move", 2, 1, source="refine")
                    observe_value(out.state, "rest", -1, 1, source="refine")

    if shown_status == 'no_plan':
        if re.search(r'温泉(?:よりたい|寄りたい)|(?:add|want).*hot spring', user_text, re.I):
            res = apply_action(out.state, PlanAction(kind='chip', chip_id='more:onsen'), today=today, data=data, current_area=None, current_slots={}, lang=lang)
            out.state = res.state
        if re.search(r'弁当|\b(?:bring|take|pack)\w* (?:a |my )?(?:packed )?lunch', user_text, re.I):
            out.state.day.lunch_packed = True
            out.state.day.lunch_skip = False
        if re.search(r'温泉(?:なし|は要らない)|no hot springs?', user_text, re.I):
            res = apply_action(out.state, PlanAction(kind='chip', chip_id='avoid:onsen'), today=today, data=data, current_area=None, current_slots={}, lang=lang)
            out.state = res.state
    if shown_status in ("ok", "no_plan"):
        for key, value in _day_shape_actions(user_text, data, out.state, current_slots):
            result = apply_action(out.state, PlanAction(kind="set_condition", key=key, value=value),
                today=today, data=data, current_area=None, current_slots=current_slots or {}, lang=lang)
            out.state = result.state
            for h in out.state.history[-1:]:
                if h.kind == "lunch":
                    h.reason = "text"
            out.changed = True
            if result.change_note:
                out.notes.insert(0, result.change_note)

    mentions = safety_mentions(user_text)
    # 75歳以上・車椅子は LLM の経路から外す（E1' の適合率 0.67：「70代」「ベビーカー」を取り違えた）。
    # この2つは safety_mentions（語の照合）だけで決める
    for key in ("party_size", "youngest", "has_car", "pets", "effort"):
        arg = getattr(args, key)
        if arg is None:
            continue
        if not evidence_ok(arg.evidence, user_text):
            out.dropped.append(f"{key}:{arg.evidence}")
            continue
        # 計画67：子どもの人数から大人の人数をモデルが補わないよう、明示の人数だけ受ける。
        if key == "party_size" and re.search(r"子ども|子供|子連れ|\b(?:kids?|children|son|daughter)\b", user_text, re.I):
            if not re.search(r"大人\s*\d+人|(?<!子ども)(?<!子供)\b\d+ (?:adults?|people)\b|家族\d+人|family of", user_text, re.I):
                out.dropped.append(f"party_size:children_only:{arg.evidence}")
                continue
        if key == "youngest" and arg.value == "none" and re.search(r"家族|\bfamily\b", user_text, re.I) and not re.search(r"大人のみ|大人だけ|adults? only", user_text, re.I):
            out.dropped.append("youngest:family_unknown")
            continue
        cond = getattr(out.state.conditions, key)
        if key in SAFETY_BOOLS and cond.value is True and arg.value is False and cond.status == "confirmed" \
                and mentions.get(key, (None,))[0] is not False:
            # 利用者が確かめた安全の条件は、発話に明示の否定が無ければ下げない
            out.dropped.append(f"{key}:lower_without_negation")
            continue
        if cond.value == arg.value and cond.status == "confirmed":
            continue
        act(key, arg.value)
        if key == "youngest" and arg.value != "none" and not _AGE_WORDS.search(normalize(arg.evidence)):
            # 「子ども」だけでは年齢の区分が決まらない。値は使うが推定（前提の1行で(仮)）にする
            out.state.conditions.youngest.status = "inferred"

    # 安全に関わる条件は LLM が引数を埋めなくてもコードが拾う（LLM の値のあとに当てる）
    for key, (value, ev) in mentions.items():
        cond = getattr(out.state.conditions, key)
        if cond.value == value and cond.status == "confirmed":
            continue
        if key == "youngest" and cond.value == "preschool":
            cond.status = "confirmed"
            continue
        logger.debug("plan_day: 発話の語から %s=%s（%s）", key, value, ev)
        act(key, value)

    if intake_active(state):
        count = re.search(r"(?:大人)?(\d+)人|\b(\d+) (?:adults?|people)\b",
                          _CHILD_COUNT_JA.sub("", unicodedata.normalize("NFKC", user_text)), re.I)
        if count:
            size = int(count.group(1) or count.group(2))
            if 1 <= size <= 50:
                act("party_size", size)
                if not re.search(r"家族|\bfamily\b", user_text, re.I) and not _CHILD_JA.search(user_text) and not re.search(r"\b(?:kids?|children|son|daughter)\b", user_text, re.I):
                    act("youngest", "none")

    if intake_active(state):
        party_text = _CHILD_COUNT_JA.sub("", unicodedata.normalize("NFKC", user_text)).casefold()
        size = None
        if re.search(r"妻と二人|夫と二人|夫婦|ふたり|二人|\b(?:my wife and i|my husband and i|me and my (?:wife|husband)|a couple)\b", party_text):
            size = 2
        if re.fullmatch(r"(?:やっぱり|今日は|実は)?(?:一人|ひとり)(?:で|です|で行きます)?[。.!]*|(?:actually[, ]*)?(?:just me|alone|solo|by myself)[.!]*", party_text):
            size = 1
        elif (re.search(r"(?:^|[、,。\s])(?:一人|ひとり|独り)(?:で|です|だけ)?(?=$|[、,。.!！\s]|車|くるま|クルマ|電車|レンタカー)", party_text)
              and not _COMPANIONS.search(party_text)):
            size = 1  # 「一人、車」「ひとり 車で」（計画71 R2）
        else:
            of_us = re.search(r"\b(?:the\s+)?(\d+|one|two|three|four|five|six) of us\b", party_text)
            if of_us:
                word = of_us[1]
                size = int(word) if word.isdigit() else ('one', 'two', 'three', 'four', 'five', 'six').index(word) + 1
        count = re.search(r"(?:家族|友達)([1-9]\d*)人|\bfamily of (one|two|three|four|five|six|\d+)\b", party_text)
        if count:
            word = count[1] or count[2]
            size = int(word) if word.isdigit() else ('one','two','three','four','five','six').index(word) + 1
        if size and size <= 50:
            act("party_size", size)
            if not re.search(r"家族|子ども|子供|\b(?:family|children|kids?|youngest)\b", party_text):
                act("youngest", "none")

    car = car_mention(user_text)
    if car is not None and not (out.state.conditions.has_car.value == car[0]
                                and out.state.conditions.has_car.status == "confirmed"):
        logger.debug("plan_day: 発話の語から has_car=%s（%s）", car[0], car[1])
        act("has_car", car[0])

    child = re.search(r"\b(?:kids?|children|son|daughter)\b", user_text, re.I)
    child_guess: str | None = None
    if (child
            and not _NEG_BEFORE_EN.search(" ".join(user_text[:child.start()].lower().split()[-5:]))
            and not _NEG_AFTER_EN.search(" ".join(user_text[child.end():].lower().split()[:5]))):
        child_guess = "elementary_low"
    # 日本語の子どもの語（実機 2026-10-21：「子どもと」で LLM が年齢を渡さない回に「大人のみ」になった）。
    # 否定（「子ども抜きで」「子どもは留守番」「大人だけ」）は推定しない。年齢の区分は語から（小学生→小1〜3、中学生→中学生以上、幼児→未就学）
    t_ja = re.sub(r"\s+", "", unicodedata.normalize("NFKC", user_text or ""))
    m_ja = _CHILD_JA.search(t_ja)
    if (m_ja and child_guess is None
            and not _CHILD_NEG_JA.search(t_ja[m_ja.end():m_ja.end() + 8])
            and not _CHILD_NEG_JA.search(t_ja[max(0, m_ja.start() - 6):m_ja.start()])):
        word = m_ja.group(0)
        child_guess = ("junior_high_plus" if "中学" in word or "高校" in word
                       else "preschool" if re.search(r"幼|園|赤ちゃん|乳児|未就学", word)
                       else "elementary_low")
    # 計画61：年齢・学年の明示はモデルの引数がなくても確定する。
    ages = []
    for age in re.finditer(r"(?<!\d)(\d{1,2})(?:歳|才|さい)|(?:中学(?:校)?|高校|高等学校)(?:[1-3一二三]年生|生)|(?:小学校|小学|小)?([1-6一二三四五六])年生|小([1-6一二三四五六])|年[少中長]", t_ja):
        if _CHILD_NEG_JA.search(t_ja[age.end():age.end() + 8]):
            continue
        if age[1]:
            n = int(age[1])
            value = "preschool" if n < 6 else "elementary_low" if n < 9 else "elementary_high" if n < 12 else "junior_high_plus" if n < 18 else None
        elif age[0].startswith(("中学", "高校", "高等学校")):
            value = "junior_high_plus"
        elif age[2] or age[3]:
            grade = age[2] or age[3]
            n = int(grade) if grade.isdigit() else "一二三四五六".index(grade) + 1
            value = "elementary_low" if n <= 3 else "elementary_high"
        else:
            value = "preschool"
        if value:
            ages.append(value)
    for age in re.finditer(r"\b(\d{1,2})[ -](?:years? old|year-old)|\b(?:age[ds]?\s+)(\d{1,2})|\b(first|second|third|fourth|fifth|sixth|[1-6](?:st|nd|rd|th)) grade\b", user_text, re.I):
        if age[3]:
            ages.append("elementary_low" if age[3].lower() in ('first', 'second', 'third', '1st', '2nd', '3rd') else "elementary_high")
        else:
            n = int(age[1] or age[2])
            if n < 18:
                ages.append("preschool" if n < 6 else "elementary_low" if n < 9 else "elementary_high" if n < 12 else "junior_high_plus")
    en_ages = re.search(r"\b(?:kids?|children)(?: are| aged| ages)?\s+(\d{1,2})\s+and\s+(\d{1,2})\b", user_text, re.I)
    if en_ages:
        for n in map(int, en_ages.groups()):
            if n < 18:
                ages.append("preschool" if n < 6 else "elementary_low" if n < 9 else "elementary_high" if n < 12 else "junior_high_plus")
    if ages and intake_active(state):
        child_guess = min(ages, key=("preschool", "elementary_low", "elementary_high", "junior_high_plus").index)
        act("youngest", child_guess)
    if child_guess is not None:
        if out.state.conditions.youngest.value == "none" and (args.youngest is None or args.youngest.value == "none"):
            act("youngest", child_guess)
            out.state.conditions.youngest.status = "inferred"
        if "party_children" not in out.state.asked:
            out.state.asked.append("party_children")
        count = (_CHILD_COUNT_JA.search(unicodedata.normalize("NFKC", user_text))
                 or re.search(r"\b(one|two|three|four|\d+) (?:kids?|children)\b", user_text, re.I))
        if count:
            word = count[1].lower()
            if word in ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十"):
                n = "一二三四五六七八九十".index(word) + 1
            elif word.isdigit():
                n = int(word)
            elif word in ("one", "two", "three", "four"):
                n = ("one", "two", "three", "four").index(word) + 1
            else:
                n = 51  # 読めない人数は補わない
            if n <= 50:
                out.state.child_count = n

    if intake_active(state):
        adult = re.search(r"大人\s*(\d+)(?:人)?|\b(\d+) adults?\b", user_text, re.I)
        children = re.search(r"子(?:ども|供)\s*(\d+)(?:人)?|\b(\d+) (?:kids?|children)\b", user_text, re.I)
        if adult and children:
            total = int(adult[1] or adult[2]) + int(children[1] or children[2])
            if 1 <= total <= 50:
                act("party_size", total)
                out.state.child_count = int(children[1] or children[2])
        friends = re.search(r"(?:ともだち|友だち|友達)\s*(\d+)(?:人|にん)", user_text)
        if friends and int(friends[1]) < 50:
            act("party_size", int(friends[1]) + 1)
        senior = re.search(r"(?:父|母|祖父|祖母)(?:が|は)?\s*(7[5-9]|[89]\d)|\b(?:father|mother|dad|mom)(?: is| aged)?\s+(7[5-9]|[89]\d)\b", user_text, re.I)
        if senior:
            act("has_75plus", True)

    if args.weather_mode is not None and args.weather_mode.value == "fair":
        # 「晴れの日版」の指定は E1' で 1/7 しか正しくなかった。雨だけを受ける
        out.dropped.append(f"weather_mode:fair:{args.weather_mode.evidence}")
    elif args.weather_mode is not None:
        if evidence_ok(args.weather_mode.evidence, user_text):
            if out.state.weather_mode != args.weather_mode.value:
                out.state.weather_mode = args.weather_mode.value
                out.notes.append(tr("change.rain_mode" if args.weather_mode.value == "rain" else "change.fair_mode", lang))
        else:
            out.dropped.append(f"weather_mode:{args.weather_mode.evidence}")

    if args.area_hint is not None:
        # 地域の指定は E1' の適合率 0.60（「象潟の方」を鉾立にした）。LLM の経路から外し、下の地名の照合で決める
        out.dropped.append(f"area_hint:{args.area_hint.value}:{args.area_hint.evidence}")
    # 到着地の言い方（「到着を〜駅に」）の地名は一日の終わりの場所で、巡りたい地域ではない（出発地の答えと同じ）
    from app.usecases.planning.origin import stated_destination
    areas = [] if origin_answer or stated_destination(preference_text, data, lang) else area_mentions(preference_text, data)
    clear_areas = bool(re.search(r"エリア(?:は|を)?(?:外して|解除)|どこでもいい|anywhere|(?:clear|remove|reset).{0,15}areas?", preference_text, re.I))
    if areas or clear_areas:
        out.state.conditions.areas.value = [] if clear_areas else areas
        out.state.conditions.areas.status = "default" if clear_areas else "confirmed"
        out.state.excluded_areas = []
        out.state.day.edit_area = None

    # 関心（嗜好）。1回に2つまで。嫌い・苦手の向きは、根拠の語句に否定・嫌いの言葉があるときだけ
    # （「車がない」から「ドライブ・自転車を控える」を作った実例。車が無いことは嫌いの表明ではない）
    changes = [c for c in args.interest_changes if c.direction == "like" or has_negative_cue(c.evidence)]
    out.dropped += [f"interest:{c.tag}:no_negative_cue" for c in args.interest_changes if c not in changes]
    args = args.model_copy(update={"interest_changes": changes})
    # confirmed を逆向きに動かす提案はチップにする（§6.5）
    changes = [c for c in args.interest_changes if evidence_ok(c.evidence, user_text)]
    out.dropped += [f"interest:{c.tag}:{c.evidence}" for c in args.interest_changes if c not in changes]
    applied_tags: list[str] = []
    for c in changes:
        ev = unicodedata.normalize("NFKC", c.evidence)
        ja, en = _INTEREST_WORDS[c.tag]
        if not re.search(ja + "|" + _en_word(en), mask_place_names(ev), re.I):
            out.dropped.append(f"interest:{c.tag}:" + ("place_name" if _PLACE_NAMES.search(ev) else "no_interest_word"))
            continue
        if c.tag in applied_tags:
            continue
        if len(applied_tags) >= MAX_INTEREST_CHANGES:
            out.dropped.append(f"interest:{c.tag}:over_limit")
            continue
        cur = out.state.interests.get(c.tag)
        if cur is not None and cur.status == "confirmed":
            liked = cur.mean > 0 and not cur.avoid
            disliked = cur.avoid or cur.mean < 0
            if c.direction == "dislike" and liked:
                out.chips.append(Chip(id=f"avoid:{c.tag}", label=tr("chip.avoid", lang, tag=lab(c.tag))))
                continue
            if c.direction == "like" and disliked:
                out.chips.append(Chip(id=f"more:{c.tag}", label=tr("chip.more", lang, tag=lab(c.tag))))
                continue
        if c.direction == "dislike":
            # 嫌いの向きは E1' の適合率 0.64（「人混みは苦手」を食にした）。適用せず、確かめるチップにする
            out.chips.append(Chip(id=f"avoid:{c.tag}", label=tr("chip.avoid", lang, tag=lab(c.tag))))
            continue
        w = W_STRONG if c.strength == "strong" else W_WEAK
        observe(out.state, c.tag, V_LIKE if c.direction == "like" else V_DISLIKE, w, status="inferred")
        if c.direction == "like" and out.state.interests[c.tag].avoid and \
                out.state.interests[c.tag].status != "confirmed":
            out.state.interests[c.tag] = out.state.interests[c.tag].model_copy(update={"avoid": False})
        out.state.interests[c.tag].evidence = interest_evidence(c.evidence, user_text)
        applied_tags.append(c.tag)
        out.notes.append(tr("change.more" if c.direction == "like" else "change.less", lang, tag=lab(c.tag)))

    for a in args.avoid[:MAX_INTEREST_CHANGES]:
        if not evidence_ok(a.evidence, user_text) or not has_negative_cue(a.evidence):
            out.dropped.append(f"avoid:{a.tag}:{a.evidence}")
            continue
        # 同上。苦手の除外は利用者がチップで確かめてから（確定の除外は強いので、取り違えの害が大きい）
        out.chips.append(Chip(id=f"avoid:{a.tag}", label=tr("chip.avoid", lang, tag=lab(a.tag))))
    # 対話試験 2026-10-19 追加ラウンド：LLM が空引数でも明示の要望を反映する。
    raw = unicodedata.normalize("NFKC", preference_text).lower()
    stripped = mask_place_names(raw)
    for name in sorted(shown_activity_names, key=len, reverse=True):
        stripped = re.sub(re.escape(unicodedata.normalize("NFKC", name)), "", stripped, flags=re.I)
    mentions = ([] if _QUESTION.search(raw) or _DAY_TRIP_ONLY.search(raw) or "日帰り" in raw
                else explicit_interest_mentions(stripped, lang))
    for tag, direction in mentions:
        if tag in applied_tags:
            # LLM が同じ関心を推定で入れた回でも、明示の好み（「温泉が好き」）は確定にして本人の言葉を残す
            # （観測は二重にしない。実機の指摘 2026-10-21：引用が出ず「関心がありそう」になっていた）
            phrase = explicit_preference_phrase(tag, user_text, lang) if direction == "like" else ""
            cur = out.state.interests.get(tag)
            if phrase and cur is not None and not cur.avoid:
                out.state.interests[tag] = cur.model_copy(
                    update={"status": "confirmed", "evidence": interest_evidence(phrase, user_text)})
            continue
        if len(applied_tags) >= MAX_INTEREST_CHANGES:
            continue
        res = apply_action(out.state, PlanAction(kind="chip", chip_id=f"{'more' if direction == 'like' else 'avoid'}:{tag}"),
                           today=today, data=data, current_area=None, current_slots={}, lang=lang)
        out.state = res.state
        if direction == "like":
            phrase = explicit_preference_phrase(tag, user_text, lang)
            if phrase:
                out.state.interests[tag].evidence = interest_evidence(phrase, user_text)
        if res.change_note:
            out.notes.append(res.change_note)
        applied_tags.append(tag)
    for tag in ([] if _QUESTION.search(raw) or _DAY_TRIP_ONLY.search(raw) or "日帰り" in raw
                else wish_interest_mentions(stripped, lang)):
        # 願望（「子どもと滝を見たい」）：LLM が入れていなければ推定の重みで観測し、言葉は残す（確定にはしない）
        phrase = explicit_preference_phrase(tag, user_text, lang, wish=True)
        if tag not in applied_tags and len(applied_tags) < MAX_INTEREST_CHANGES:
            observe(out.state, tag, V_LIKE, W_STRONG, status="inferred")
            applied_tags.append(tag)
            out.notes.append(tr("change.more", lang, tag=lab(tag)))
        cur = out.state.interests.get(tag)
        if phrase and cur is not None and not cur.avoid and not cur.evidence:
            cur.evidence = interest_evidence(phrase, user_text)

    # 条件・嗜好・時刻・日付（と雨の日版）のどれかが変わったか（設計書 2026-10-17 §5.3。変わらなければ
    # 質問のターンになりうる）。地域は数えない：地名の照合は発話の地名から地域を決めるので、「元滝の駐車場は？」
    # のような場所の事実の問いでも地域が替わってしまう（質問で組み直さない）
    _apply_values(args, out, state, preference_text, lang, data, explicit=explicit_values)
    from app.usecases.planning.intake_read import observe as observe_intake
    if values_card:
        observe_intake(out.state, preference_text)
    from app.usecases.planning.condition_phrases import apply_conditions
    if not is_question(user_text):
        out.state = apply_conditions(out.state, user_text, today, data, lang)
    out.changed = _without_area(out.state) != _without_area(state)
    return out


def _without_area(state: PlanState) -> dict:
    d = state.model_dump(mode="json")
    d.pop("excluded_areas", None)
    # 地名の照合だけでは変更扱いにしない（例: 「元滝の駐車場は？」）。
    # 地域を移動する処理は状態全体の差分を見る。従来の excluded_areas と同じ扱い。
    d["conditions"].pop("areas", None)
    return d


def _apply_time_texts(args: PlanDayArgs, out: Applied, today: Date, now_minutes: int | None, act,
                      user_text: str | None = None, lang: str = "ja") -> bool:
    """出発・終了の語句をコードが解いて条件にする（設計書 2026-10-17 §5.2。LLM に計算させない）。

    start_text・end_text のどちらに書かれていても、出発は出発、終了は終了として読む
    （「14時に出て夕方まで」を start_text に入れることがある）。解けない語句は捨てる。
    遅すぎる出発（ActionError）は条件にせず dropped に入れ、ターンは続ける。プランを組めたときは
    warnings の注記（「18:00 の出発では…」）で伝える（黙って 9:00 で組まない）。
    日付・時刻の未解決の案内用に、採否によらず時刻が解けたかを返す（設計書 2026-10-18 §4.6）。
    """
    texts = [("start_text", args.start_text), ("end_text", args.end_text)]
    if not args.start_text and not args.end_text:
        if not user_text:
            return False
        # 聞き返し（need_time など）に打ち込みで答え、LLM が start_text を入れなかった（「午後からで」）。
        # 発話の時刻の語句を読む。解けなければ何もしない（捨てた項目にも入れない）
        texts = [("user_text", user_text)]
    elif user_text:
        # LLM の語句が解けない回（start_text「午前」）の保険に、発話そのものも最後に読む（実機 2026-10-21）
        texts.append(("user_text", user_text))
    day = out.state.conditions.visit_date.value
    sun = sun_times(day or today)
    if user_text:
        parsed = parse_time_text(user_text, sun)
        if parsed and any(v is not None for v in parsed):
            for name, text in texts:
                if name != "user_text" and text and parse_time_text(text, sun) is None:
                    out.dropped.append(f"{name}:{text}")
            texts = [("user_text", user_text)]
    start = end = None
    for name, text in texts:
        parsed = parse_time_text(text, sun) if text else None
        if text and parsed is None:
            if name != "user_text":
                out.dropped.append(f"{name}:{text}")
            continue
        if parsed is not None:
            start = parsed[0] if start is None else start
            end = parsed[1] if end is None else end
    resolved = start is not None or end is not None
    if start == NOW:
        start = now_minutes if day == today and now_minutes is not None else DAY_START
    if start is not None:
        if start < EARLIEST_START:
            out.warnings.append(tr("err.start_early", lang))
            out.dropped.append(f"start_time:{start}")
            return resolved
        cap = day_end_of(day)
        if not act("start_time", start) and start > cap - DAY_OVER_MARGIN_MIN:
            # 遅すぎる出発は条件にしない（前の出発のまま）。黙って 9:00 で組まず、注記で伝える
            out.warnings.append(tr("note.late_start", lang, start=hm(start), end=hm(cap)))
    if end is not None:
        act("end_time", end)
    return resolved


def _slot_titles(p: PlanPayload) -> dict[str, list[str]]:
    """枠ごとの体験名（1つの枠に2件入ることがある：order_in_slot）。"""
    out: dict[str, list[str]] = {}
    for s in p.slots:
        if s.activity_id:
            out.setdefault(s.slot, []).append(s.title)
    return out


def _grouped_slots(p: PlanPayload) -> str:
    groups: dict[str, list[str]] = {}
    for s in p.slots:
        title = (s.start + " " if s.start else "") + s.title
        if s.lunch and s.lunch.experience:
            title += "（" + s.lunch.experience + "）"
        groups.setdefault(s.slot, []).append(title)
    return "／".join(f"{SLOT_JA.get(k, k)}: {'・'.join(v)}" for k, v in groups.items())


def _diff_note(before: PlanPayload | None, after: PlanPayload, lang: str = "ja") -> str:
    """表示中のプランから替わった枠（§6.6 の後半）。"""
    if before is None or before.status != "ok" or after.status != "ok" or before.date != after.date:
        return ""
    from app.usecases.planning.change_notes import classified_diff
    old_order = [s.activity_id for s in before.slots if s.activity_id]
    new_order = [s.activity_id for s in after.slots if s.activity_id]
    if old_order == new_order and [s.title for s in before.slots if s.activity_id] == [s.title for s in after.slots if s.activity_id]:
        if [(s.activity_id, s.start) for s in before.slots] != [(s.activity_id, s.start) for s in after.slots]:
            return '(Updated the times)' if lang == 'en' else '（時刻を調整しました）'
        return tr('diff.unchanged', lang)
    note = classified_diff(_slot_titles(before), _slot_titles(after), lang)
    if note == tr('diff.unchanged', lang) and [(s.activity_id, s.start) for s in before.slots] != [(s.activity_id, s.start) for s in after.slots]:
        return '(Updated the times)' if lang == 'en' else '（時刻を調整しました）'
    return note


def _aversion_request(text: str) -> bool:
    return bool(re.search(r'嫌|いや|苦手|興味[がは]?ない|関心[がは]?ない|避けたい|人が多い|\b(?:dislike|don.t like|not into|crowds)\b', text, re.I))


_LUNCH_REQUEST = re.compile(
    r"(?:昼食|お昼|ランチ|昼ごはん|昼ご飯)[^。？?]*(?:決めて|選んで|考えて|探して)"
    r"|\b(?:pick|choose|decide on|find)\s+(?:us\s+|for us\s+)?(?:a|the|one|our)?\s*(?:lunch|place to eat|restaurant|place for lunch)"
    r"|\b(?:pick|choose|decide|find)\b[^.?!]*\b(?:lunch|place to eat|restaurant)\b[^.?!]*\b(?:for us|one)\b"
    r"|\blunch\b[^.?!]*\b(?:pick|choose|decide)\s+(?:one|for us|it)\b"
    r"|\blunch spot please\b", re.I)


def lunch_request(text: str) -> bool:
    """お昼の場所を決める依頼（「お昼を決めて」「Pick a lunch place for us」）。依頼の動詞の無い問い
    （「お昼はどこで食べればいい？」）は問いのまま（L2-JA-Q-003）。"""
    t = unicodedata.normalize("NFKC", text)
    if _LUNCH_REQUEST.search(t):
        return True
    # 「Where should we eat lunch? Pick one for us.」：お昼の問いのあとの「1つ選んで」も依頼
    return bool(re.search(r"\blunch\b|\beat\b", t, re.I)
                and re.search(r"\b(?:pick|choose|decide on)\s+(?:one|a place|a spot)\b", t, re.I))


def normal_plan_readers(turn: PlanTurn) -> bool:
    """操作の形では保持できない既存の読み取りは通常の計画経路へ渡す。"""
    if safety_question(turn.user_text) or (question_not_plan(turn.user_text, turn.lang) and not (turn.plan_payload and turn.plan_payload.status == 'ok')):
        return False
    if explicit_plan_request(turn.user_text) and not (turn.plan_payload and turn.plan_payload.status == 'ok'):
        return True
    from app.usecases.planning.previous_plan import reuse_requested
    if reuse_requested(turn.user_text):
        return True
    from app.usecases.planning.directions import requested
    if requested(turn.user_text):
        return True
    text = turn.user_text
    today = (turn.now or datetime.now(JST)).date()
    from app.usecases.planning.condition_phrases import condition_only
    if condition_only(text, today) and not is_question(text):
        return True
    from app.usecases.planning.edit_ops import ops_from_text
    from app.usecases.planning.edit_parse import is_plan_question
    from app.usecases.planning.origin import explicit_origin, stated_destination
    if stated_destination(text, get_planning_data(), turn.lang):
        return True
    if explicit_origin(text, get_planning_data(), turn.lang):
        return True
    if turn.ask_only or is_plan_question(text):
        return True
    from app.usecases.planning.edit_ops import boundary_request, absent_kind_removal
    # 計画71 第5周：種類を最後・最初へ置く依頼、プランに無い種類を外す依頼は、関心の語を含んでも好みの経路にしない
    if ((boundary_request(text, get_planning_data()) and any(o.op == 'move' for o in ops_from_text(text, turn)))
            or absent_kind_removal(text, turn.latest or turn.plan_payload, get_planning_data())):
        return False
    if any(o.op == 'set_lunch' and o.target or o.kind in ('relaxed', 'one', 'scenic', 'short_walk', 'water_break', 'longer', 'earlier', 'local', 'indoor')
           or o.op == 'fewer' and '詰め込みすぎ' in text
           for o in ops_from_text(text, turn)):
        return False
    if asks_fact_beyond_plan(text):
        return True
    if is_question(text):
        # 「自然体験を組み込めないですか」は問いの形の直し。
        from app.usecases.planning.edit_ops import ops_from_text
        return not (edit_turn_requested(turn) or any(o.op in ('fewer', 'more', 'set_start', 'set_end') or o.op == 'set_lunch' and lunch_request(text)
                                                     for o in ops_from_text(text, turn)))
    if (find_date_phrases(text, today) or _proposes_date(text, today)
            or safety_mentions(text) or car_mention(text)
            or explicit_interest_mentions(text, turn.lang) or wish_interest_mentions(text, turn.lang)
            or any(value_mentions(text, turn.lang))):
        return True
    if _aversion_request(text):
        return True
    shape = _day_shape_actions(text)
    if any(key != 'count_total' for key, _ in shape):
        return True
    # 午後からは既存の13時という意味を維持し、行程の固定による拒否を避ける。
    return bool(re.search(r'午後から|early afternoon|時間.*歩け|hours?.*walk', text, re.I))


def recognized_plan_request(turn: PlanTurn) -> bool:
    """既存の判定か操作の読み取りが認識した依頼。"""
    if safety_question(turn.user_text) or (question_not_plan(turn.user_text, turn.lang) and not (turn.plan_payload and turn.plan_payload.status == 'ok')):
        return False
    if explicit_plan_request(turn.user_text) and not (turn.plan_payload and turn.plan_payload.status == 'ok'):
        return True
    from app.usecases.planning.previous_plan import reuse_requested
    if reuse_requested(turn.user_text):
        return True
    from app.usecases.planning.directions import requested
    if requested(turn.user_text):
        return True
    from app.usecases.planning.edit_ops import ops_from_text
    from app.usecases.planning.edit_parse import is_plan_question
    if turn.ask_only or is_plan_question(turn.user_text):
        return False
    if is_question(turn.user_text) and not (edit_turn_requested(turn)
            or has_question_clause_after_request(turn.user_text)
            or (find_date_phrases(turn.user_text, (turn.now or datetime.now(JST)).date())
                and (_proposes_date(turn.user_text, (turn.now or datetime.now(JST)).date())
                     or re.search(r"\b(?:go|make|change|switch)\b", turn.user_text, re.I)))
            or wants_another_plan(turn.user_text, date_changed=True)):
        if not ops_from_text(turn.user_text, turn):
            return False
    return (edit_turn_requested(turn) or day_shape_request(turn.user_text) or bool(_named_effort(turn.user_text))
            or normal_plan_readers(turn) or bool(ops_from_text(turn.user_text, turn)))


async def run_plan_day(args: PlanDayArgs, turn: PlanTurn, settings: Settings | None = None) -> PlanPayload:
    from app.usecases.planning.feedback import read_preferences, rebuild_preferences
    shown = turn.latest or turn.plan_payload
    keys = read_preferences(turn.user_text) if shown and shown.status == "ok" and not turn.ask_only else []
    if keys:
        return rebuild_preferences(turn, keys, get_planning_data(settings))
    first = turn.plan_payload is None and not turn.payloads
    payload = await _run_plan_day(args, turn, settings)
    # Before acknowledging an unchanged interest-only turn, give the intent reader
    # the opportunity to recognize a disclosure outside the small rule vocabulary.
    from app.usecases.planning.feedback import eligible
    if (shown and shown.status == payload.status == 'ok' and not turn.ask_only
            and not turn.question and eligible(turn.user_text)
            and (args.interest_changes or payload.change_note and ('More ' in payload.change_note or '多め' in payload.change_note))
            and [(s.activity_id, s.start, s.end) for s in shown.slots] ==
                [(s.activity_id, s.start, s.end) for s in payload.slots]
            and 'preference' not in [e.kind for e in payload.plan_state.history[len(shown.plan_state.history):]]):
        from app.usecases.intent_router import classify_intent
        result = await classify_intent(turn.user_text, {'state': 'shown_plan', 'question': None}, settings=settings)
        if result and result.preference != 'none' and result.confidence >= .7 and result.intent == 'feedback':
            turn.payloads.pop()
            return rebuild_preferences(turn, [result.preference], get_planning_data(settings))
    if first and not turn.question:
        from app.usecases.planning.intake import safety_prefix
        prefix = safety_prefix(turn.user_text, turn.now or datetime.now(JST), get_planning_data(settings),
                               turn.lang, solo_time=True, answer=plan_answer_text(payload, lang=turn.lang))
        if prefix:
            sep = " " if turn.lang == "en" else ""
            if payload.question and payload.status in ("need_question", "need_experience", "need_date", "need_time"):
                payload.question.lead = prefix + sep + (payload.question.lead or "")
                payload.question.text = prefix + sep + payload.question.text
            else:
                payload.safety_lead = prefix
                payload.notes.insert(0, prefix)
    return payload


async def _run_plan_day(args: PlanDayArgs, turn: PlanTurn, settings: Settings | None = None) -> PlanPayload:
    """引数を照合して状態に当て、計画エンジンで組む。結果は turn.payloads に積む。

    表示中のプランがあるとき（設計書 2026-10-17 §5.3）:
    - ask_only が真で表示中のプランが ok → 条件・嗜好を更新せず、質問として表示中のプランを返す。
    - 日付の変更（date_text が別の日。「やっぱり明日にする」）→ 条件の変更として組み直す（日が変われば固定を
      外す：preferences の visit_date。変化の1行「日付を…にしました。固定を外しました」）。
    - 新しい相談（「別の日のプランも作って」：wants_another_plan の追加の合図）→ 組み直さず、表示中のプランの
      写しに suggest_new_conversation を立てて積む。
    - 条件・嗜好・時刻・日付が何も変わらず、発話が個別の事実を聞いている → 質問のターン。組み直さず積まず
      （turn.question を立てる）、表示中のプランを返す。
    表示中のプランが無ければ（保存済みの payload が無いか、need_date・need_time・day_over の聞き返し）、
    いつもどおり組む。聞き返しへの打ち込みの答え（「10月20日でお願いします」「午後からで」）は、date_text・
    start_text が無くても発話の日付・時刻の語句から読む。
    """
    s = settings or get_settings()
    # Place information questions restrict tool selection, but an actual plan_day
    # call keeps the existing planning contract. Topic questions must never start intake.
    if question_not_plan(turn.user_text, turn.lang, include_place=False) and not conditional_consultation(turn.user_text) and not (turn.plan_payload and turn.plan_payload.status == 'ok'):
        turn.question = True
        return turn.latest or turn.plan_payload or PlanPayload(status='no_plan', plan_state=turn.current_state().model_copy(deep=True))
    if not args.avoid and _aversion_request(turn.user_text) and has_negative_cue(turn.user_text) and not is_question(turn.user_text):
        from app.usecases.planning.edit_parse import _tags
        args = args.model_copy(update={'avoid': [AvoidArg(tag=tag, evidence=turn.user_text) for tag in _tags(turn.user_text)]})
    shortcut = await answer_pending_intake(turn, s)
    if shortcut is not None:
        return shortcut
    if turn.intake_question and turn.plan_payload is not None:
        turn.question = True
        return turn.plan_payload
    now = (turn.now or datetime.now(JST)).astimezone(JST)
    data = get_planning_data(s)
    prev = turn.current_state()
    if turn.plan_payload is None and not turn.payloads and turn.intake_questions:
        prev.intake = True
        if turn.intake_agent_questions and 'agentq' not in prev.asked:
            prev.asked.append('agentq')
        if turn.intake_voi and "voi" not in prev.asked:
            prev.asked.append("voi")  # Flow marker, like intake_done.
    # 表示中のプラン（status ok）があるときは、日付・時刻は date_text・start_text（明示の語句）からだけ取る
    # （§5.3）。最初のプランと聞き返し（need_date・need_time・day_over）の答えは発話の語句も読む
    asking = turn.plan_payload is not None and turn.plan_payload.status != "ok"
    lang = turn.lang
    shown = turn.latest if turn.latest is not None else turn.plan_payload
    from app.usecases.question_intent import area_change_request
    from app.usecases.planning.origin import stated_destination
    selected_areas = None if stated_destination(turn.user_text, data, lang) else area_change_request(turn.user_text, data)
    if shown is not None and shown.status == 'ok' and selected_areas is not None:
        from app.usecases.consultation_answers import rebuild_areas
        return rebuild_areas(turn, selected_areas, data)
    from app.usecases.planning import directions
    if shown is not None and (shown.status == 'ok' and directions.requested(turn.user_text)
            or shown.question and shown.question.key == 'proposal_direction'):
        selected = directions.direction(turn.user_text)
        if selected:
            weather = turn.weather if turn.weather is not None else await fetch_weather_context(settings=s)
            payload = directions.rebuild(shown, selected, now, weather, data, lang)
            turn.payloads.append(payload)
            return payload
        from app.usecases.planning.edit_parse import mentioned_activities
        if (not directions.direction(turn.user_text) and not mentioned_activities(turn.user_text, data)
                and not car_mention(turn.user_text) and not find_date_phrases(turn.user_text, now.date())
                and not _named_effort(turn.user_text)):
            payload = shown.model_copy(deep=True)
            payload.status = 'need_question'
            payload.question = directions.question(shown, data, lang)
            payload.change_note = None
            payload.notes = []
            turn.payloads.append(payload)
            return payload
    from app.usecases.planning.edit_parse import is_plan_question
    if (turn.ask_only or is_plan_question(turn.user_text) or is_question(turn.user_text) and not recognized_plan_request(turn)) and shown is not None and shown.status == "ok":
        turn.question = True
        if _DAY_TRIP_ONLY.search(unicodedata.normalize("NFKC", turn.user_text).lower()):
            turn.hints.append(tr("answer.day_trip_only", lang))
        return shown
    from app.usecases.planning.edit_parse import EditContext, parse_edit
    from app.usecases.planning.edits import run_edit, activities
    spec = None
    from app.usecases.planning.edit_ops import ops_from_text
    from app.usecases.planning.edit_ops import boundary_request, absent_kind_removal
    from app.usecases.planning.condition_phrases import condition_only
    from app.usecases.planning.origin import stated_destination
    condition_turn = bool(stated_destination(turn.user_text, data, lang)) or (condition_only(turn.user_text, now.date()) and not is_question(turn.user_text))
    direct_ops = [] if condition_turn else ops_from_text(turn.user_text, turn)
    from app.usecases.planning.condition_phrases import read_conditions
    mixed_conditions = bool(direct_ops and read_conditions(turn.user_text))
    # 計画52：表示中の場所を名指しした入れ替え・移動（「温泉の代わりに滝や湧き水を」「温泉は最後にして」）は、
    # 関心の語を含んでも好みの経路にしない（好みとして組み直すと「多めにしました」の記録だけが残った）。
    direct_edit = any(o.kind in ('sea', 'other', 'indoor', 'scenic', 'short_walk', 'water_break', 'relaxed', 'one', 'longer', 'earlier', 'local', 'none', 'shorter') or o.op == 'set_lunch' and '景色' in turn.user_text
                      or o.op in ('replace', 'move') and o.target
                      or o.op in ('add', 'remove') and o.kind and not o.target and (boundary_request(turn.user_text, data) or absent_kind_removal(turn.user_text, shown, data))
                      or o.op == 'set_lunch' and (o.target or lunch_request(turn.user_text))
                      or o.op == 'more' and o.when in ('morning', 'afternoon') and not o.kind
                      or o.op == 'fewer' and re.search(r'ゆったり|詰まっている', turn.user_text) for o in direct_ops)
    # 別の日の語句（発話にあり、表示中と別の日に解ける）があるときだけ直しにしない。LLM が表示中の日付を
    # date_text に写しただけの回（実機の対話試験：「入浴の他に自然体験を…」）は直しのまま
    if not args.date_text and _proposes_date(turn.user_text, now.date()):
        args = args.model_copy(update={'date_text': turn.user_text})
    other_date = bool(args.date_text and args.date_text in turn.user_text and shown is not None
                      and resolve_date(args.date_text, turn.user_text, now.date()) not in (None, shown.date))
    # 計画71 R6：行程が組めなかった（no_plan）ときの発話は、直す行程が無いので、条件の変更として読んで組み直す
    if (shown is not None and shown.status == 'ok' and (not other_date or mixed_conditions)
            and not wants_another_plan(turn.user_text, date_changed=False)
            and not condition_turn
            and (mixed_conditions or direct_edit or not normal_plan_readers(turn))):
        # 計画52：表示中の行程への操作は同じ検証・返答の入口を通す。
        from app.usecases.planning.edit_ops import ops_from_text, run_plan_edit
        edit_ops = ops_from_text(turn.user_text, turn)
        if not edit_ops:
            from app.usecases.planning.edit_ops import PlanEditOp
            for name in ('start', 'end'):
                phrase = getattr(args, name + '_text')
                if phrase and evidence_ok(phrase, turn.user_text):
                    edit_ops.append(PlanEditOp(op='set_' + name, time=phrase))
        if edit_ops and edit_answer(shown, turn.user_text) is None:
            if turn.weather is None:
                turn.weather = await fetch_weather_context(settings=s)
            return run_plan_edit(edit_ops, turn, s, user_text=turn.user_text)
        if shown.question and shown.question.kind == 'edit' and _short_reply(turn.user_text) in _NO:
            from app.usecases.planning.edits import EditOutcome
            from app.schemas.plan import HistoryEntry
            payload = shown.model_copy(deep=True)
            payload.question = None
            payload.first_ok = False
            payload.change_note = 'OK, keeping the plan as it is.' if lang == 'en' else 'では、このままにします。'
            from app.usecases.planning.edits import push_edit
            push_edit(payload.plan_state, 'keep:', 'applied', {}, payload.change_note)
            turn.edit = EditOutcome('applied', payload, payload.change_note, 'already', [])
            turn.payloads.append(payload)
            return payload
        spec = edit_answer(shown, turn.user_text)
        if spec is None:
            from app.usecases.planning.edit_ops import _context as edit_context
            spec = parse_edit(turn.user_text, edit_context(shown, turn), data, lang,
                llm=args.edit.model_dump() if args.edit else None)
        if spec is None and ('移しましょうか？' in turn.prev_assistant or 'Shall I move it to the evening?' in turn.prev_assistant) and _short_reply(turn.user_text) in _YES:
            from app.usecases.planning.edit_parse import EditSpec, resolve_reference
            target = resolve_reference('', EditContext(shown_ids=list(activities(shown)), shown_titles={}, prev_assistant=turn.prev_assistant), data)
            if target:
                spec = EditSpec(op='move', target=target, when='evening')
        if spec is None:
            counts = _day_shape_actions(turn.user_text, data, prev, {f'{x.slot}#{i}': x.activity_id for i, x in enumerate(shown.slots) if x.activity_id})
            more = next((key for key, value in counts if key.startswith('count_') and value == '+1'), None)
            if more:
                from app.usecases.planning.edit_parse import EditSpec
                spec = EditSpec(op='add_one', when=more[6:] if more[6:] in ('morning', 'afternoon') else None)
        if spec is not None:
            args = args.model_copy(update={'interest_changes': []})
    # 対話試験 2026-10-19 追加ラウンド：表示名・別名・場所名の中だけのタグ語は好みにしない。
    shown_names: list[str] = []
    for slot in shown.slots if shown else ():
        activity = data.activities.get(slot.activity_id)
        if activity is not None:
            shown_names.extend([slot.title, activity.title, activity.name("en"), *(activity.raw.get("aliases") or [])])
            shown_names.extend(data.sites[sid].name for sid in activity.site_ids if sid in data.sites)
    if shown is not None and shown.status == "need_experience" and shown.question:
        for option in shown.question.options:
            activity = data.activities.get(option.activity_id)
            if activity is not None:
                title_terms, site_terms = _mention_terms(activity, data)
                shown_names.extend(title_terms | site_terms)
    # 時刻の提案（「from 2 pm」「14時から」）は、表示中のプランがあっても発話から読む（LLM の start_text が無い回の保険）
    time_proposal = (turn.plan_payload is not None and not asking
                     and _looks_like_time_proposal(turn.user_text, sun_times(prev.conditions.visit_date.value or now.date())))
    # 計画39 の対話試験：「Let's start early afternoon」「やっぱり10時から」で LLM が start_text を入れない回がある。
    # 表示中のプランへの問いでない発話に、出発・終了の語句が解けて、LLM の時刻が無ければ発話を読む
    if (not time_proposal and turn.plan_payload is not None and not asking and spec is None
            and not args.start_text and not args.end_text and not is_question(turn.user_text)
            and re.search(r"から|出たい|出発|\b(?:start|leave|depart|set off|from)\b", turn.user_text, re.I)
            and (parse_time_text(turn.user_text, sun_times(prev.conditions.visit_date.value or now.date())) or (None,))[0] is not None):
        # 出発の語句だけ（「We'll be back by 4 pm」のような終わりの言い方は今までどおり LLM の end_text だけ。§5.3）
        time_proposal = True
    # 最初のプランの発話（「明日、夫婦で、from 10 am」）も、LLM が start_text を入れなければ発話の時刻の語句を読む
    # （実機 2026-10-21：「from 10 am」が落ちて聞き返しになった）。数え名詞（3人・2時間）は parse_time_text が時刻にしない
    if bare_recommendation(turn.user_text) and (args.interest_changes or args.avoid):
        # 「おすすめは？」には関心の手がかりが無い。LLM の推した関心（実機：湿原を「おすすめは」から）は捨て、段で聞く（計画30）
        turn.dropped += [f"interest:{c.tag}:bare_recommendation" for c in args.interest_changes]
        args = args.model_copy(update={"interest_changes": [], "avoid": []})
    request_text = turn.user_text
    lunch_answer = bool(shown and shown.question and shown.question.kind == "lunch"
        and not is_question(request_text) and re.search(r"午前|午後|中間|途中|morning|afternoon|between", request_text, re.I))
    if lunch_answer and not re.search(r"お昼|昼食|lunch", request_text, re.I):
        request_text = "lunch " + request_text
    rain_concern = bool(re.search(r'雨が心配|\bworried about rain\b', turn.user_text, re.I))
    if rain_concern and not re.search(r'屋内|室内|外を歩|indoors?|outdoors?', turn.user_text, re.I):
        args = args.model_copy(update={'weather_mode': None})
    applied = apply_args(args, prev, request_text, now.date(), data, now_minutes=now.hour * 60 + now.minute,
                         date_from_text=turn.plan_payload is None or asking,
                         time_from_text=asking or time_proposal or turn.plan_payload is None, lang=lang,
                         shown_status=shown.status if shown is not None else None,
                         shown_activity_names=tuple(shown_names),
                         current_slots={f"{x.slot}#{i}": x.activity_id for i, x in enumerate(shown.slots) if x.activity_id} if shown else {},
                         explicit_values=(turn.plan_payload is None and not turn.payloads) or bool(
                             shown and shown.status == "need_question" and shown.question and shown.question.key == "values"),
                         values_card=bool(shown and shown.status == "need_question" and shown.question and shown.question.key == "values"),
                         origin_answer=bool(shown and shown.question and shown.question.key == "origin"))
    if rain_concern and 'rain_concern' not in applied.state.asked:
        applied.state.asked.append('rain_concern')
    if shown is None and not is_question(request_text) and re.search(r'主な体験|main activities', request_text, re.I):
        # 最初に名指しされた主な体験は、出発地などを聞いている間も保持する。
        from app.usecases.planning.edit_parse import _mentions
        requested = _mentions(request_text, data)
        if requested:
            applied.state.day.include.update(dict.fromkeys(requested, 'any'))
            for aid in requested:
                _push_history(applied.state, 'named', aid, 'text', None)
    from app.usecases.planning.origin import stated_origin, stated_destination, destination_phrase, same_point
    origin = stated_origin(turn.user_text, data, lang)
    if origin:
        applied.state.origin = origin
    destination = stated_destination(turn.user_text, data, lang)
    phrase = destination_phrase(turn.user_text)
    if phrase and destination is None and shown:
        from app.usecases.planning.edits import EditOutcome
        payload = shown.model_copy(deep=True)
        text = (f"I couldn't find the destination '{phrase}'. Please give a station or roadside station name." if lang == 'en' else
                f'到着地の「{phrase}」が見つかりませんでした。駅や道の駅の名前で教えてください。')
        payload.change_note = text
        turn.edit = EditOutcome('applied', payload, text, 'destination', [])
        turn.question = False
        turn.payloads.append(payload)
        return payload
    if destination:
        applied.state.destination = None if same_point(destination, applied.state.origin) else destination
        if applied.state.origin:
            applied.state.origin.return_trip = True
        _push_history(applied.state, 'destination', destination.ref, 'chat', None)
        if shown and shown.status in ('ok', 'no_plan'):
            # 表示中の行程への到着地変更は、直しと同じ短い返答にする。
            from app.usecases.planning.edits import push_edit, EditOutcome
            weather = turn.weather if turn.weather is not None else await fetch_weather_context(settings=s)
            # 計画59：到着地の専用経路でも表示中の体験だけを組み直す。
            stable = shown.status == 'ok' and shown.date == applied.state.conditions.visit_date.value
            if stable:
                applied.state.day.keep_only = [s.activity_id for s in shown.slots if s.activity_id]
            payload = plan(applied.state, now, weather, PlanAction(kind='set_condition', key='destination', value=destination.ref or destination.label), data=data, lang=lang)
            arrival = payload.return_leg.time if payload.return_leg else None
            text = (f'Set the return destination to {destination.label}' if lang == 'en' else f'帰りは{destination.label}までにしました')
            text += (f' (arrival {arrival}).' if lang == 'en' else f'（帰着 {arrival}）。') if arrival else ('.' if lang == 'en' else '。')
            if payload.status != 'ok':
                text += ' I could not fit an itinerary within these conditions.' if lang == 'en' else 'この条件に収まる行程は見つかりませんでした。'
            if stable and payload.status == 'ok':
                from app.usecases.planning.change_notes import logistics_note
                keys = ['destination' if applied.state.destination else 'destination_same']
                text = logistics_note(shown, payload, keys, data, lang)
            payload.change_note = text
            push_edit(payload.plan_state, 'destination', 'applied', {}, text)
            turn.edit = EditOutcome('applied', payload, text, 'destination', [])
            turn.question = False
            turn.payloads.append(payload)
            return payload
    if spec is not None:
        turn.question = False
        # 好みの観測は直しの依頼には当てない。条件の変更は維持する。
        applied.state.interests = prev.model_copy(deep=True).interests
        applied.state.values = prev.model_copy(deep=True).values
        applied.state.chosen_values = list(prev.chosen_values)
        # 一日の形（件数・お昼）の言葉も直しの側で当てる（案を出すだけのターンで件数を変えない）
        applied.state.day = prev.day.model_copy(deep=True)
        edit_weather = turn.weather if turn.weather is not None else await fetch_weather_context(settings=s)
        from app.usecases.planning.edit_ops import run_plan_edit, _from_spec
        turn.weather = edit_weather
        return run_plan_edit([_from_spec(spec)], turn, s, user_text=turn.user_text)
    if lunch_answer:
        for h in applied.state.history:
            if h.kind == "lunch" and h.seq > max((x.seq for x in prev.history), default=0):
                h.reason = "question"
    first = turn.plan_payload is None and not turn.payloads
    answering_values = bool(shown and shown.status == "need_question" and shown.question and shown.question.key == "values")
    applied.changed = applied.changed or _without_area(applied.state) != _without_area(prev)
    turn.hints = list(applied.hints)
    turn.dropped += applied.dropped
    logger.debug("plan_day: args %s user_text=%r", args.model_dump(exclude_none=True), turn.user_text[:80])
    if applied.dropped:
        logger.debug("plan_day: 照合で捨てた項目 %s", applied.dropped)

    if shown and shown.status.startswith("need_") and shown.status != "need_experience":
        remember_intake_names(applied.state, turn.user_text, data)
    normalized = unicodedata.normalize("NFKC", turn.user_text).casefold()
    masked = mask_place_names(normalized)
    # 発話に関心の語がある関心だけを「この発話で言った体験」と数える（LLM が「おすすめ」から滝を推した回を除く。計画30 の実機）
    added_tags = [tag for tag, i in applied.state.interests.items()
                  if (i.mean > prev.interests.get(tag, Interest()).mean or i.n > prev.interests.get(tag, Interest()).n)
                  and re.search(_INTEREST_WORDS[tag][0] + "|" + _en_word(_INTEREST_WORDS[tag][1]), masked, re.I)]

    def mentioned(act):
        titles, sites = _mention_terms(act, data)
        # 体験名の切れ端（「から鳥海山」）や地名だけの語は体験の名指しに数えない
        terms = [term for term in titles | sites if len(mask_place_names(term.casefold()).strip(" ・から")) >= 2]
        return any(_kana(_mention_fold(term)) in _kana(_mention_fold(normalized)) for term in terms)

    if shown is not None and shown.status == "need_experience":
        choice = next((data.activities[o.activity_id] for o in shown.question.options
                       if o.activity_id in data.activities and mentioned(data.activities[o.activity_id])), None) if shown.question else None
        if choice is None:
            from app.usecases.planning.edit_parse import mentioned_activities
            names = mentioned_activities(turn.user_text, data)
            choice = data.activities[names[0]] if len(names) == 1 else None
        if choice is not None:
            applied.state.focus = choice.id
            observe(applied.state, choice.primary_tag, 2.0, W_CHIP)
            applied.state.interests[choice.primary_tag].avoid = False
            target = choice.id
        elif re.search(r"おまかせ|お任せ|任せ|どれでも|なんでも|何でも|\b(?:surprise me|you choose|up to you|anything|whatever)\b", normalized, re.I):
            target = "omakase"
        else:
            target = added_tags[0] if added_tags else "skip"
        _push_history(applied.state, "choose", target, "text", None)

    # 計画61：別の条件を読んでも、まだ答えていないカードを勝手に進めない。
    if shown and shown.status.startswith('need_') and ('voi' in applied.state.asked or rain_concern and shown.status in ('need_time', 'need_date')) and not applied.warnings and not applied.hints:
        from app.usecases.pending_reply import with_pending_card, clarification_payload
        current = with_pending_card(shown)
        key = current.question.key if current.question else None
        c = applied.state.conditions
        unresolved = {
            'values': 'values' not in applied.state.asked and not applied.state.chosen_values and not any(h.kind == 'choose' and h.reason == 'values' and h.seq > max((x.seq for x in prev.history), default=0) for h in applied.state.history),
            'visit_date': c.visit_date.value is None,
            'start_time': c.start_time.status in ('default', 'unknown'),
            'stay': c.start_time.status in ('default', 'unknown'),
            'origin': applied.state.origin is None,
            'party': c.party_size.status in ('default', 'unknown'),
            'youngest': c.youngest.status in ('default', 'unknown', 'inferred'),
            'has_car': c.has_car.status in ('default', 'unknown'),
        }.get(key, False)
        child_age_due = key != 'youngest' and c.youngest.status == 'inferred' and c.youngest != prev.conditions.youngest
        if unresolved and not child_age_due and not is_question(turn.user_text) and not asks_fact_beyond_plan(turn.user_text):
            payload = current.model_copy(deep=True)
            payload.plan_state = applied.state
            from app.usecases.planning.intake_read import remarks
            if applied.changed or applied.state != prev or re.search(r'雨が心配|\bworried about rain\b', turn.user_text, re.I) or remarks(turn.user_text):
                from app.usecases.planning.intake import utterance
                body = _bare_question(current, lang)
                utterance(payload, prev, now, turn.weather, data, lang, question_text=body, user_text=turn.user_text)
            else:
                payload = clarification_payload(payload, turn.user_text, lang, kind='choose')
            turn.payloads.append(payload)
            return payload

    decision_weather = turn.weather
    from app.usecases.planning import experience
    eligible = experience.allowed(applied.state, offer_options=turn.offer_options, first=first,
        added_tags=added_tags, named=any(mentioned(a) for a in data.activities.values()),
        fact=bool(FACT_WORDS.search(turn.user_text) or asks_fact_beyond_plan(turn.user_text)),
        warnings=applied.warnings, hints=applied.hints)
    if first and intake_active(applied.state) and not eligible and "experience" not in applied.state.asked:
        applied.state.asked.append("experience")
    if first and intake_active(applied.state) and not FACT_WORDS.search(turn.user_text) and not asks_fact_beyond_plan(turn.user_text):
        # 読み取れない語句・日帰りだけ等の案内があるターンは、先にその問い（日付など）へ。価値は条件の前に聞く（安全網）
        # （計画32 の対話の台本 DATE-005・ROB-001：案内が価値の問いのあとで消えた）
        if "values" not in applied.state.asked and not applied.warnings and not applied.hints:
            from app.usecases.planning.intake import values_question
            payload = PlanPayload(status="need_question", plan_state=applied.state,
                                  question=values_question(applied.state, data, lang))
            probe = PlanPayload(status="need_date", plan_state=applied.state, notes=[tr("note.need_date", lang)],
                                date_chips=render.date_chips(now.date(), from_tomorrow=True, lang=lang))
            apply_period_chips(probe, turn.user_text, args.date_text, now.date(), lang)
            if probe.notes != [tr("note.need_date", lang)]:
                payload.notes, payload.date_chips = probe.notes, probe.date_chips
            from app.usecases.planning.intake import utterance
            utterance(payload, prev, now, decision_weather, data, lang, question_text=payload.question.text, user_text=turn.user_text)
            turn.payloads.append(payload)
            return payload
    if eligible or (answering_values and intake_active(applied.state) and "experience" not in applied.state.asked):
        st = applied.state
        if st.conditions.visit_date.value is not None and decision_weather is None:
            decision_weather = await fetch_weather_context(settings=s)
        # 計画71 第5周：場所の名は、利用者がこの発話で地域を言ったときだけ入れる（言っていない「鳥海山なら」を出さない）
        said_area = area_mention(turn.user_text, data, allow_origin=False)
        said_label = re.split(r'[（(]', data.areas[said_area])[0].strip() if lang != 'en' and said_area in data.areas else None
        payload = experience.payload(st, prev, now, decision_weather, data, lang, place_label=said_label or None)
        if payload is not None:
            day = st.conditions.visit_date.value
            if day is None:
                # 期間の相談（「来月上旬に行きたい」）は、体験を選んだあとの日付の候補に期間を引き継ぐ（carry_period）。
                # 画面は need_experience の notes・date_chips を出さない
                probe = PlanPayload(status="need_date", plan_state=st, notes=[tr("note.need_date", lang)],
                                    date_chips=render.date_chips(now.date(), from_tomorrow=True, lang=lang))
                apply_period_chips(probe, turn.user_text, args.date_text, now.date(), lang)
                if probe.notes != [tr("note.need_date", lang)]:
                    payload.date_chips, payload.notes = probe.date_chips, probe.notes
            if answering_values and shown.notes and not payload.notes:
                payload.notes, payload.date_chips = list(shown.notes), list(shown.date_chips)
            from app.usecases.planning.intake import utterance
            utterance(payload, prev, now, decision_weather, data, lang, question_text=payload.question.text, user_text=turn.user_text)
            turn.payloads.append(payload)
            return payload

    turn.question = False
    if turn.plan_payload is not None and shown is not None:
        new_day = applied.state.conditions.visit_date.value
        other_day = (bool(args.date_text) and new_day is not None and new_day != shown.date) or (
            # 幅のある別の期間で日付を未定に戻した（「来週のプランも作って」は追加の相談になる）
            shown.date is not None and new_day is None and prev.conditions.visit_date.value is not None)
        if (shown.status == "ok" and shown.date is not None
                and wants_another_plan(turn.user_text, date_changed=other_day)):
            # 新しい相談（§5.3「別の日のプランも作って」）：組み直さず、新しい相談を勧める。プランは変えない
            # （router は変わっていない payload を保存しない：conversations.same_plan）。追加の合図の無い
            # 日付の変更（「やっぱり明日にする」）は下の通常の経路で組み直す
            payload = shown.model_copy(deep=True, update={"suggest_new_conversation": True, "change_note": None})
            turn.payloads.append(payload)
            return payload
        if (shown.status not in ("need_experience", "need_question") and not applied.changed and not applied.chips and not applied.warnings and not args.date_text
                and (asks_about_shown_plan(turn.user_text, now.date()) or is_question(turn.user_text))):
            # 表示中のプランへの質問・変更のない事実質問（21編 §21.4）：何も変わらない plan_day は組み直さず、積まない
            # （plan イベントが出ない＝保存もされない）。ツールは今のプランの要約と検索の指示を返す
            turn.question = True
            return shown
        if (shown.status == "ok" and args.date_text and asks_about_shown_plan(turn.user_text, now.date())
                and not _proposes_date(turn.user_text, now.date())
                and _only_date_changed(args, prev, turn.user_text, now, data)):
            # 日付の語句のある質問（「明日も晴れますか」）で LLM が date_text を埋めても、日付の変更として
            # 組み直さない（固定・時刻を外さない）。日付のほかに何も変わらないときだけ。「明日はどう？」
            # 「明日にできますか」のような日付の提案は上の通常の経路で組み直す（計画4 リベースの guard）
            turn.question = True
            return shown

    # 未解決の時刻への答えでは既定の9時へ進めず、もう一度尋ねる（設計書 2026-10-18 §4.6）。
    if (tr("answer.unparsed_datetime", lang) in applied.hints
            and shown is not None and shown.status == "need_time"):
        applied.state.prompted_time = False

    weather = decision_weather
    if weather is None:
        weather = await fetch_weather_context(settings=s)
    # 変化の1行の基準：このターンで組んだプランがあればそれ、無ければ保存済み snapshot の payload
    # （§4.3：参加者が見たカードと比べる。天気・時刻で組み直さない）。どちらも無ければ表示中のプランは無い
    before = turn.latest if turn.latest is not None else turn.plan_payload
    from app.usecases.planning.change_notes import logistics_only, logistics_note
    stable = bool(shown and shown.status == 'ok' and shown.date == applied.state.conditions.visit_date.value
                  and logistics_only(prev, applied.state) and not added_tags
                  and not _day_shape_actions(request_text, data, prev))
    if stable:
        applied.state.day.keep_only = [s.activity_id for s in shown.slots if s.activity_id]
    if weather is not None:
        payload = attach_dismissed(plan(applied.state, now, weather, data=data, lang=lang), data, lang)
    else:
        payload = await build_plan(applied.state, now=now, settings=s, lang=lang)
    # 条件変更の失敗で、利用者が見ている成立済み行程を消さない。
    from app.usecases.planning.edits import guard_rebuild
    guarded = guard_rebuild(shown, payload, applied.state, now, weather, data, lang,
                            allow_reset=other_date or applied.state.conditions.visit_date.value != prev.conditions.visit_date.value
                            or prev.conditions.party_size.value != applied.state.conditions.party_size.value
                            or any(getattr(prev.conditions, key).value != getattr(applied.state.conditions, key).value
                                   for key in ('youngest', 'has_75plus', 'pets', 'wheelchair'))
                            or prev.excluded_areas != applied.state.excluded_areas)
    if guarded is not None:
        turn.edit = guarded
        turn.payloads.append(guarded.payload)
        return guarded.payload
    # 時間帯の件数を先に試し、入らないときだけ従来の検証済み代案を返す。
    count_period = next((key[6:] for key, value in _day_shape_actions(request_text)
                         if key in ('count_morning', 'count_afternoon') and value == '+1'), None)
    if shown and shown.status == 'ok' and count_period and (
            payload.status != 'ok' or sum(x.slot == count_period for x in activities(payload).values())
            <= sum(x.slot == count_period for x in activities(shown).values())):
        from app.usecases.planning.edit_parse import EditSpec
        turn.edit = run_edit(EditSpec(op='add_one', when=count_period), prev, shown, now, weather, data, lang)
        turn.payloads.append(turn.edit.payload)
        return turn.edit.payload
    gathering = intake_active(payload.plan_state)
    if gathering and payload.status == "need_date" and not payload.plan_state.pending_date_choices:
        payload.notes = [tr("note.past_date" if payload.plan_state.conditions.visit_date.value else "note.need_date", lang)]
    if payload.status in ("need_date", "day_over"):
        apply_period_chips(payload, turn.user_text, args.date_text, now.date(), lang)
    if shown is not None:
        carry_period(shown, payload, lang)
    extra_notes = [*applied.warnings, *applied.hints]
    if gathering and payload.status in ("need_date", "need_time", "need_question") and not payload.plan_state.pending_date_choices:
        from app.usecases.planning.intake import utterance
        if "focus_duration" not in prev.asked:
            payload.plan_state.asked = [k for k in payload.plan_state.asked if k != "focus_duration"]
        question_text = payload.notes[0] if payload.status == "need_date" else None
        if payload.question and payload.question.candidate_id:
            question_text = next(c.text for c in payload.question_candidates if c.id == payload.question.candidate_id)
        elif payload.question and payload.question.key == "stay":
            from app.usecases.planning.stay import stay_question
            question_text = stay_question(payload.plan_state, PlanContext.build(data,payload.plan_state,now,weather),lang).text
        elif payload.question and payload.question.key in ("origin", "start_past"):
            # Engine already composed these questions; preserve their localized text.
            question_text = payload.question.text
            bare = "Where will you set off from?" if lang == "en" else "どこから出発しますか？"
            if payload.question.key == "origin" and question_text.endswith(bare):
                # 計画36：エンジンの受け答えは会話の前の状態を知らない（「では、そのまま進めます」）。
                # 問いだけを渡し、受け答えはここで前の状態と比べて作る（「13時から、いいですね。」）
                question_text = bare
        utterance(payload, prev, now, weather, data, lang, hints=extra_notes, question_text=question_text, user_text=turn.user_text)
    elif gathering and payload.status == "need_experience" and payload.question:
        from app.usecases.planning.intake import utterance
        body = payload.question.text.removeprefix(payload.question.lead).lstrip()
        utterance(payload, prev, now, weather, data, lang, question_text=body, user_text=turn.user_text)
    elif payload.status != "need_question":
        payload.notes = [*applied.warnings, *[n for n in payload.notes if n not in extra_notes], *applied.hints]

    payload = await finalize_turn_question(payload, turn, s)
    # 計画60追補：日付チップにも問いの本文を持たせ、行き止まり救済と同じカードを返す。
    if payload.status == 'need_date' and payload.question is None:
        payload.question = Question(key='visit_date', text=plan_answer_text(payload, lang=lang),
            options=[QuestionOption(label=c.label, action=PlanAction(
                kind='set_condition', key='visit_date', value=c.date.isoformat())) for c in payload.date_chips])

    # 最初のプラン（表示中のプランが無い）では「◯◯にしました」は出さない。嗜好だけの state は
    # 表示中のプランではない（§4.3。表示中かは保存済み snapshot の payload で決める）
    first = (turn.plan_payload is None or turn.plan_payload.status != "ok") and not turn.payloads
    requests = _day_shape_actions(request_text, data, prev, {f"{x.slot}#{i}": x.activity_id for i, x in enumerate(before.slots) if x.activity_id} if before else {})
    targets = dict(applied.state.day.counts)
    outcome = outcome_notes(before, payload, requests, targets, data, lang) if before and requests else ''
    if outcome:
        generic = {tr('change.day.' + key, lang) for key, _ in requests}
        generic.update(tr('change.day.count', lang, period=tr('slot.'+p, lang), count=targets.get(p, 0)) for p in ('morning', 'afternoon'))
        generic.update(tr('change.day.lunch_position_to', lang, position=tr('lunch.position.'+p, lang)) for p in ('morning','afternoon','between'))
        applied.notes = [n for n in applied.notes if n not in generic]
        applied.notes.insert(0, outcome)
    note = "" if first else join_notes(applied.notes, lang)
    diff = _diff_note(before, payload, lang) if not (first and intake_active(prev)) and (applied.notes or before is not None) else ""
    parts = [x for x in (note, payload.change_note) if x]
    joined = join_notes(parts, lang, tr("sep.sentence", lang))
    joined = join_diff(joined, "" if outcome else diff, lang)
    payload.change_note = joined or None
    if stable and payload.status == 'ok':
        point = lambda origin: origin.model_dump(exclude={'return_trip'}) if origin else None
        keys = ['origin'] if point(prev.origin) != point(applied.state.origin) else []
        if prev.destination != applied.state.destination:
            keys.append('destination' if applied.state.destination else 'destination_same')
        keys += [k for k in ('start_time', 'end_time') if getattr(prev.conditions, k) != getattr(applied.state.conditions, k)]
        if prev.origin and applied.state.origin and prev.origin.return_trip != applied.state.origin.return_trip:
            keys.append('return_trip')
        payload.change_note = logistics_note(shown, payload, keys, data, lang)
    from app.usecases.planning.condition_phrases import read_conditions, condition_only
    if shown and shown.status == 'ok' and condition_only(turn.user_text, now.date()) and not is_question(turn.user_text):
        from app.usecases.planning.condition_request import natural_condition_note
        payload.change_note = natural_condition_note(payload, shown, read_conditions(turn.user_text, now.date()), data, lang)
    if intake_active(prev) and payload.plan_state.intake:
        payload.change_note = None
    if applied.chips and payload.status != "need_question":
        ids = {c.id for c in applied.chips}
        payload.chips = [*applied.chips, *[c for c in payload.chips if c.id not in ids]][:4]
    payload.first_ok = payload.status == 'ok' and (turn.plan_payload is None or turn.plan_payload.status != 'ok')
    if shown and shown.status == 'ok' and added_tags and not args.date_text and not args.start_text and not args.end_text:
        from app.usecases.planning.edits import describe_change, activities, title
        from app.usecases.planning.edit_parse import EditSpec
        # 言った関心（LLM の interest_changes にあるもの）を先に。「hot springs」が滝・湧水（spring）にも当たる
        focus_tag = next((c.tag for c in args.interest_changes if c.tag in added_tags), added_tags[0])
        if [(x.activity_id, x.start) for x in shown.slots] != [(x.activity_id, x.start) for x in payload.slots]:
            # 何を優先して何が変わったか（「温泉・ひと休みを優先して、元滝伏流水をあぽん西浜に替えました（帰着 16:40）。」）
            label = tag_label(data, focus_tag, lang)
            text = (f'Prioritising {label.lower()}: ' if lang == 'en' else f'{label}を優先して、') + describe_change(shown, payload, data, lang)
        else:
            matched = [x for a, x in activities(payload).items() if focus_tag in {data.activities[a].primary_tag, data.activities[a].secondary_tag}]
            if not matched:
                turn.edit = run_edit(EditSpec(op='add_one', tags=[focus_tag]), applied.state, shown, now, weather, data, lang)
                turn.payloads.append(turn.edit.payload)
                return turn.edit.payload
            names = (', ' if lang == 'en' else '、').join(title(x, data, lang) for x in matched)
            label = tag_label(data, focus_tag, lang)
            text = f'{label[:1].upper() + label[1:]} is already in your plan ({names}).' if lang == 'en' else f'{label}の体験はもうプランに入っています（{names}）。'
        payload.change_note = text
        from app.schemas.plan import HistoryEntry
        from app.usecases.planning.edits import push_edit
        push_edit(payload.plan_state, 'add_one:' + ','.join(added_tags), 'applied', {}, text)
    if shown and shown.status == 'ok' and payload.status == 'ok' and shown.date == payload.date and requests:
        # 計画52：件数やペースなどの従来の入口も、カードの行程を本文で言い直さない。
        from app.usecases.planning.edits import describe_change, push_edit
        text = outcome or describe_change(shown, payload, data, lang)
        payload.change_note = text
        payload.addon_offer = None
        push_edit(payload.plan_state, 'day_shape', 'applied', {}, text)
        from app.usecases.planning.edits import EditOutcome
        turn.edit = EditOutcome('applied', payload, text, 'day_shape', [])
    turn.payloads.append(payload)
    return payload


# 日付の提案（「明日はどう？」「明日にできますか」「明日にして」）。質問の形でも日付の変更として組み直す
# 英語（設計書 2026-10-18 §4.4）は大文字小文字を問わず語の境界で当てる。"Is tomorrow sunny?" は提案ではない
_DATE_PROPOSAL = re.compile(
    r"どう|変更|に(?:する|して|しよ|した|変え|かえ|でき|ずら)|で(?:お願い|いい|いけ|組)|でも(?:いい|いけ|大丈夫)|がいい"
    r"|(?i:\b(?:how\s+about|what\s+about|can\s+we\s+change|change\s+(?:it\s+)?to|let['’]?s\s+make\s+it"
    r"|let['’]?s\s+do|instead|switch\s+to|move\s+(?:it\s+)?to|make\s+it)\b)"
)
# 範囲の合図（is … ok / would … work / 'd rather …）は日付の語句がその範囲の中にあるときだけ（§4.4）。
# "Is it OK to bring a dog tomorrow?" "Will it rain rather than snow tomorrow?" は提案ではない
_DATE_SPAN_PROPOSAL_EN = (
    r"\bis\s+{p}\s+(?:ok|okay)\b|\bwould\s+{p}\s+work\b"
    r"|(?:['’]d|\bwould)\s+rather\s+(?!not\b|than\b)(?:[a-z]+\s+){{0,2}}?{p}\b"
)
# 日付の語句だけの問い（「日曜日は？」「明日なら？」）も日付の提案
_BARE_DATE_TAIL = re.compile(r"日?(?:は|なら|では|だと|だったら)?")  # 「日曜」の後ろの「日」も許す
# 英語の日付の語句だけの発話（"Sunday?" "Sunday then" "Tomorrow instead?" "Saturday, please"。§4.4）
_BARE_DATE_TAIL_EN = re.compile(r"[\s,]*(?:(?:then|instead|please|ok|okay)[\s,]*)?[?.!]*\s*")


_TIME_PROPOSAL_FILLER = re.compile(
    r"\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.|o'clock|時(?:半|\d{1,2}分)?|:\d{2})?"
    r"|午前|午後|朝(?:イチ|一|から)?|お?昼(?:過ぎ|から)?|夕方|日没|日の入り|今から|いまから|今日|明日"
    r"|から|まで|に|で|出発|スタート|頃|ごろ|くらい|ぐらい|お願いします|お願い|します|したい|です|ます|ね|よ|の"
    r"|\b(?:from|at|to|until|till|by|start(?:ing)?|leave|leaving|depart(?:ing)?|onwards?|then|ok|okay|please|let's|lets"
    r"|we|i|will|would|like|want|go|set|off|in|the|morning|afternoon|evening|noon|midday|sunset|dusk|now|today|tomorrow)\b"
    r"|[\s、。,.!！?？〜~\-–]"
)


def _looks_like_time_proposal(user_text: str, sun) -> bool:
    """発話が出発・終了の時刻の提案か（「14時から」「午後2時に出発」「from 2 pm」）。

    表示中のプランがあるときは時刻を LLM の start_text からだけ読むが、LLM が入れない回があり
    「from 2 pm」が無視された（対話試験 2026-10-21）。質問でなく、時刻が解け、時刻と決まり文句を除いた
    残りがほぼ無い発話だけを提案と見る（「14時のバスは何時ですか？」「14時に着く電車で行きたい」は違う）。
    """
    t = unicodedata.normalize("NFKC", user_text or "")
    if not t or is_question(t) or parse_time_text(t, sun) is None:
        return False
    rest = _TIME_PROPOSAL_FILLER.sub("", t.lower())
    return len(rest.strip()) <= 2


def _proposes_date(user_text: str, today: Date) -> bool:
    """発話が日付の提案か（「明日はどう？」「明日に変更できますか？」「日曜日は？」）。事実の問いは False。

    英語（設計書 2026-10-18 §4.4）は日付の語句があり、提案の合図（"How about tomorrow?"）があるか、
    日付の語句だけの発話（"Sunday?"）のとき。英語は語の境界（空白）が要るので normalize 前の文に当てる。
    """
    t = normalize(user_text)
    if _DATE_PROPOSAL.search(t):
        return True
    phrases = find_date_phrases(user_text, today)
    rest = t
    for phrase, _ in phrases:
        rest = rest.replace(normalize(phrase), "", 1)
    if bool(t) and rest != t and _BARE_DATE_TAIL.fullmatch(rest) is not None:
        return True
    raw = unicodedata.normalize("NFKC", user_text or "").lower()  # 英語の語句は小文字で返る
    if not phrases or not raw.strip():
        return False
    if _DATE_PROPOSAL.search(raw):
        return True
    for phrase, _ in phrases:
        if re.search(_DATE_SPAN_PROPOSAL_EN.format(p=re.escape(phrase)), raw):
            return True
    rest_raw = raw
    for phrase, _ in phrases:
        rest_raw = rest_raw.replace(phrase, "", 1)
    return rest_raw != raw and _BARE_DATE_TAIL_EN.fullmatch(rest_raw) is not None


def _only_date_changed(args: PlanDayArgs, prev: PlanState, user_text: str, now: datetime, data) -> bool:
    """date_text を除いた引数で、表示中のプランの状態が何も変わらないか（条件・嗜好・時刻・チップ・注記）。"""
    rest = apply_args(args.model_copy(update={"date_text": None}), prev, user_text, now.date(), data,
                      now_minutes=now.hour * 60 + now.minute, date_from_text=False, time_from_text=False)
    return not rest.changed and not rest.chips and not rest.warnings


ASK_DATE_NOTE = tr("note.need_date")
_ASK_DATE_NOTES = {tr("note.need_date", x) for x in ("ja", "en")}
_ASK_TIME_NOTES = {tr("note.ask_time", x) for x in ("ja", "en")}


def apply_period_chips(payload: PlanPayload, user_text: str, date_text: str | None, today: Date,
                       lang: str = "ja") -> None:
    """日付が要るとき、発話に「1月中旬」「来月」「年末」のような期間があれば、その期間の候補日を
    日付のチップにする（既定の「明日・今度の土曜…」の代わり）。期間が無ければ何もしない。"""
    if payload.plan_state.pending_date_choices:
        return
    period = find_period(user_text, today) or find_period(date_text, today)
    if period is None:
        return
    # 既定のチップに今日が無い＝今日の行程の時間は過ぎた（engine と同じ判断を、結果から読む）
    from_tomorrow = payload.status == "day_over" or all(c.date != today for c in payload.date_chips)
    chips = render.period_date_chips(period, today, from_tomorrow=from_tomorrow, lang=lang)
    if not chips:
        return
    payload.date_chips = chips
    if len(payload.notes) == 1 and payload.notes[0] in _ASK_DATE_NOTES:
        # 例の日付は期間の中の候補から（「25日」が期間の外にならないように。実機 2026-10-21）
        first = chips[0].date
        example = f"{first.day}日" if lang == "ja" else f"{first.month}/{first.day}"
        payload.notes = [tr("note.period", lang, label=period.label, example=example)]


# ---------------------------------------------------------------------------
# LLM に返す要約（§7.3。1,500字以内）
# ---------------------------------------------------------------------------

# 本文（プランの説明）はコードが書く（plan_answer_text）。LLM がこの要約を読むのは、プランと一緒に
# 個別の事実を聞かれたターン（検索1回）だけ。そのときもプランについては書かせない
INSTRUCTION_OK = "プランの説明文はシステムが書いて表示済み。あなたはプラン・理由・注意・天気について書かない。ただし案の違いを聞かれたときは、案の番号と体験一覧を使って答えてよい"
INSTRUCTION_NEED_DATE = "行く日が未定。日付を聞く文と候補のチップはシステムが表示済み。あなたは書かない"
INSTRUCTION_NEED_TIME = "出発時刻が未定。出発時刻を聞く1つの問いと候補のチップはシステムが表示済み。あなたはプランを作らず、書かない"
INSTRUCTION_DAY_OVER = "今日の行程の時間は過ぎた。別の日を聞く文と候補のチップはシステムが表示済み。あなたは書かない"
INSTRUCTION_DAY_OVER_LATE = "その日は出発が遅く組めない。出発か日を聞く文と候補のチップはシステムが表示済み。あなたは書かない"


def carry_period(prev: PlanPayload, payload: PlanPayload, lang: str = "ja") -> None:
    """体験を選ぶ段（need_experience）の前に言われた期間（「来月上旬」）を、選んだあとの日付の聞き返しに引き継ぐ（計画30）。"""
    if prev.status not in ("need_experience", "need_question") or not prev.notes or payload.status != "need_date" or not payload.notes:
        return
    generic = tr("note.need_date", lang)
    head = payload.notes[0].rstrip("。.")  # 聞き取りの文は句点で終わる（計画31）
    if head.endswith(generic):
        payload.date_chips = list(prev.date_chips)
        payload.notes = [head[:-len(generic)] + prev.notes[0], *payload.notes[1:]]


def day_over_is_today(p: PlanPayload) -> bool:
    """day_over が今日の時間切れか（今日でない日は出発が遅すぎる。engine の注記で見分ける。どちらの言語でも）。"""
    return DAY_OVER_NOTE_LATE not in p.notes and tr("note.day_over_late", "en") not in p.notes


NEGATIVE_CUES = ("嫌", "苦手", "いらな", "要らな", "外し", "はず", "やめ", "止め", "興味な", "興味がな", "関心な",
                 "しない", "したくな", "行かな", "避け", "控え", "不要", "なしで", "抜き", "パス", "飽き",
                 "もういい", "十分", "しません", "以外", "なくてもいい", "なくていい")


def has_negative_cue(evidence: str) -> bool:
    """嫌い・控えるの根拠になる言葉があるか。「車がない」「時間がない」のような事実だけでは嫌いとみなさない。"""
    t = normalize(evidence)
    return any(c in t for c in NEGATIVE_CUES)


INSTRUCTION_NEED_EXPERIENCE = "体験の候補の札はシステムが表示済み。あなたは書かない"


def summarize_payload(p: PlanPayload, limit: int = SUMMARY_MAX_CHARS, lang: str = "ja",
                      previous: PlanPayload | None = None) -> str:
    """LLM に返す要約。カードの全体は送らない（文脈の予算）。

    本文はコードが書くので、ここに載せるのは「何を組んだか」の骨組みだけ（日付・地域・枠の体験名・
    前提）。入れなかった体験の理由は載せない（LLM が言い換えて誤った：ライブ試験）。
    """
    if previous is not None and previous.status == "ok" and p.status == "ok":
        # Tools return their summary before the router persists the snapshot.
        # Use the same activity-set rule so the LLM sees the upcoming number.
        p.other_proposals = list(previous.other_proposals)
        ids = lambda plan: {s.activity_id for s in plan.slots if s.activity_id}
        if ids(p) == ids(previous):
            p.proposal_no = previous.proposal_no
        else:
            p.proposal_no = max([previous.proposal_no, *[r["proposal_no"] for r in p.other_proposals]]) + 1
            p.other_proposals.append({"proposal_no": previous.proposal_no,
                                      "activities": [s.title for s in previous.slots if s.activity_id]})
    if lang == "en":
        rows = []
        for row in sorted(p.slots, key=lambda x: tuple(map(int, x.start.split(":"))) if x.start else (99, 99)):
            title = row.title
            if re.search(r"[ぁ-ゖァ-ヺ一-龯]", title):
                title = row.experience or row.activity_id or "Lunch and rest"
            detail = row.lunch.experience if row.lunch else None
            rows.append([row.start, row.slot, title, detail])
        out = {"status": p.status, "proposal_no": p.proposal_no, "other_proposals": p.other_proposals, "date": str(p.date) if p.date else None, "rows": rows,
               "instruction": "The system displays the itinerary. Answer only the requested facts."}
        text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
        while len(text) > limit and any(len(r[2]) > 12 or len(r[3] or "") > 12 for r in rows):
            longest = max(((r, i) for r in rows for i in (2, 3)), key=lambda x: len(x[0][x[1]] or ""))
            row, index = longest
            row[index] = row[index][:-8]
            text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
        return text[:limit]
    if p.status in ("need_experience", "need_question"):
        return json.dumps({"status": p.status, "options": [o.label for o in p.question.options] if p.question else [],
                           "instruction": INSTRUCTION_NEED_EXPERIENCE}, ensure_ascii=False)[:limit]
    if p.status == "need_time":
        out = {"status": p.status, "date": md_label(p.date) if p.date else None,
               "time_chips": [c.label for c in p.time_chips], "instruction": INSTRUCTION_NEED_TIME}
        return json.dumps(out, ensure_ascii=False)[:limit]
    if p.status in ("need_date", "day_over"):
        out = {"status": p.status, "date_chips": [c.label for c in p.date_chips],
               "instruction": INSTRUCTION_NEED_DATE if p.status == "need_date"
               else INSTRUCTION_DAY_OVER if day_over_is_today(p) else INSTRUCTION_DAY_OVER_LATE}
        return json.dumps(out, ensure_ascii=False)[:limit]
    assumptions = [f"{a.label}:{a.value_label}{'(仮)' if a.inferred else ''}"
                   for a in p.assumptions if a.key != "visit_date"]
    out: dict = {
        "status": p.status,
        "date": f"{md_label(p.date)}" if p.date else None,
        "area": p.area.name if p.area else None,
        "assumptions": assumptions,
        "slots": [{"slot": SLOT_JA.get(s.slot, s.slot), "title": s.title, "start": s.start, "kind": s.kind, **({"experience": s.lunch.experience} if s.lunch and s.lunch.experience else {})} for s in p.slots],
        # 画面には出さない（2026-11-03）。聞かれたときに理由を答えられるよう、理由も渡す
        "excluded": [{"title": e.title, "reason": e.reason.text} for e in p.excluded],
        "proposal_no": p.proposal_no,
        "other_proposals": p.other_proposals,
        "instruction": INSTRUCTION_OK,
    }
    text = json.dumps(out, ensure_ascii=False)
    for cut in ("excluded", "assumptions"):
        if len(text) <= limit:
            break
        out.pop(cut, None)
        text = json.dumps(out, ensure_ascii=False)
    return text[:limit]


# ---------------------------------------------------------------------------
# システムプロンプトに足す「現在のプラン」（§7.1。600字以内）
# ---------------------------------------------------------------------------


INSTRUCTION_QUESTION = ("プランは変えていない（画面のまま）。案の違いは案の番号と体験一覧から答えてよい。それ以外のプランについては書かない。聞かれた事実を "
                        "search_knowledge か grep_knowledge で調べ、出典（編名 > 見出し）を添えて答える")


def question_summary(p: PlanPayload, data=None, lang: str = "ja", user_text: str = "") -> str:
    """質問のターンで plan_day が返す結果（§5.3）：保存済みのプランの要約と、検索して答える指示。"""
    from app.usecases.travel_estimate import travel_estimate_answer
    answer = travel_estimate_answer(user_text, lang)
    if answer:
        return json.dumps({"status": "unchanged", "answer": answer}, ensure_ascii=False)
    data = data if data is not None else get_planning_data()
    from app.usecases.planning.why_plan import why_plan_answer
    explanation = why_plan_answer(user_text, p, lang)
    if explanation:
        return json.dumps({"status": "unchanged", "answer": explanation}, ensure_ascii=False)
    from app.usecases.proposals import comparison_answer
    comparison = comparison_answer(user_text, p.comparison_proposals, p.proposal_no, lang)
    if comparison:
        return json.dumps({"status": "unchanged", "answer": comparison}, ensure_ascii=False)
    out = {"status": "unchanged", "proposal_no": p.proposal_no, "other_proposals": p.other_proposals, "current_plan": plan_block_text(p, p.plan_state, data, lang),
           "instruction": INSTRUCTION_QUESTION}
    return json.dumps(out, ensure_ascii=False)


def plan_block_text(p: PlanPayload, state: PlanState, data, lang: str = "ja") -> str:
    if p.status == "ok":
        # The conversation summary is also used before any tool is called.
        context = json.dumps({"proposal_no": p.proposal_no, "other_proposals": p.other_proposals}, ensure_ascii=False, separators=(",", ":"))
    else:
        context = ""
    if p.status in ("need_experience", "need_question"):
        return tr("experience.block", lang, options=(" / " if lang == "en" else "／").join(
            o.label for o in p.question.options) if p.question else "")
    if lang == "en":
        lines = [f"Current plan: {p.status}; {p.date}", context]
        if p.change_note:
            lines.append(p.change_note)
        lines.extend(_slot_sentences(p, lang))
        return "\n".join(lines)[:PLAN_BLOCK_MAX_CHARS]
    lines = ["## 現在のプラン（利用者の画面に表示中）", context]
    if p.status == "day_over" and day_over_is_today(p):
        lines.append("- 日付: 今日（行程の時間は過ぎた。プランは無い。別の日が要る）")
    elif p.status == "day_over":
        lines.append(f"- 日付: {md_label(p.date)}（その日は出発が遅く組めない。プランは無い。出発を早めるか別の日が要る）")
    elif p.status == "need_time" and p.date is not None:
        lines.append(f"- 日付: {md_label(p.date)}（出発時刻を聞いている。プランはまだ無い）")
    elif p.status != "ok":
        lines.append("- 日付: 未定（プランはまだ無い）")
    else:
        lines.append(f"- 日付: {md_label(p.date)}／地域: {p.area.name if p.area else 'なし'}")
    pre = [f"{a.label}:{a.value_label}{'(仮)' if a.inferred else ''}"
           for a in p.assumptions if a.key not in ("visit_date", "weather")]
    if pre:
        lines.append("- 前提: " + "・".join(pre))
    if p.slots:
        lines.append("- " + _grouped_slots(p))
    dismissed = [data.activities[d.id].name(lang) for d in state.dismissed if d.id in data.activities]
    if dismissed:
        lines.append("- 外した体験: " + "、".join(dismissed[-4:]))
    lines.append("「午後のやつ」等はこの枠を指す。プランを直す依頼は plan_day を変えたい点だけの引数で呼ぶ。")
    text = "\n".join(lines)
    if len(text) > PLAN_BLOCK_MAX_CHARS:
        text = text[: PLAN_BLOCK_MAX_CHARS - 1] + "…"
    return text


async def current_plan_block(state: PlanState, *, now: datetime | None = None,
                             weather: WeatherContext | None = None,
                             settings: Settings | None = None,
                             payload: PlanPayload | None = None, lang: str = "ja") -> str:
    """今のプランの要約。payload（保存済み snapshot の payload）があればそれを要約し、組み直さない
    （§4.3：参加者が見たものと一致させる。天気の再取得で変わらない）。

    payload が無いときだけ state から組み直す（eval の stage2 の抽出評価が使う。/chat は payload を渡す）。
    """
    s = settings or get_settings()
    data = get_planning_data(s)
    if payload is not None:
        return plan_block_text(payload, payload.plan_state, data, lang)
    now = (now or datetime.now(JST)).astimezone(JST)
    if weather is None:
        weather = await fetch_weather_context(settings=s)
    p = plan(state, now, weather, data=data)
    return plan_block_text(p, state, data)


# ---------------------------------------------------------------------------
# プランのターンの本文（コードが書く。LLM には理由を作らせない：17編 §3.5）
# ---------------------------------------------------------------------------
# ライブで LLM が入れなかった理由を言い換えて誤り（「営業期間が10月末〜11月上旬まで」）、確かめていない
# 性質（「いずれも屋内や屋根のある施設」）を足した。照合では捕まえきれないので、plan_day が走った
# ターンの本文はプランの JSON からコードが組み立てる。理由・注記の文は payload の文をそのまま使う。

NEED_DATE_TEXT = tr("answer.need_date")
DAY_OVER_TEXT = tr("answer.day_over_today")
DAY_OVER_LATE_TEXT = tr("answer.day_over_late")


def _join_sentences(parts: list[str], lang: str = "ja") -> str:
    """文をつなぐ（日本語は詰めて、英語は空白で）。"""
    return ("" if lang != "en" else " ").join(parts)


def need_time_text(p: PlanPayload, lang: str = "ja") -> str:
    """need_time の本文：出発時刻を質問する（時刻の選択肢はピッカーに表示）。

    遅すぎて採らなかった出発の注記（run_plan_day が notes の先に置く）があれば、その後に聞く。
    """
    if intake_active(p.plan_state) and p.notes:
        return p.notes[0]
    ask = tr("note.ask_time", lang)
    warm = next((n for n in p.notes if n.endswith(ask) and n != ask), None)
    if warm:
        return _join_sentences([*[_sentence(n, lang) for n in p.notes if n != warm and n not in _ASK_TIME_NOTES], warm], lang)
    pre = [_sentence(n, lang) for n in p.notes if n and n not in _ASK_TIME_NOTES]
    return _join_sentences([*pre, ask], lang)


def day_over_text(p: PlanPayload, lang: str = "ja") -> str:
    """day_over の本文。今日のときだけ「今日」と言う。"""
    text = tr("answer.day_over_today" if day_over_is_today(p) else "answer.day_over_late", lang)
    if p.change_note and p.plan_state.history and p.plan_state.history[-1].kind == "stay":
        return p.change_note + (" " if lang == "en" else "") + text
    return text


PLAN_CLOSING = tr("answer.plan_closing")
EMPTY_CLOSING = tr("answer.empty_closing")
MAX_EXCLUDED_MENTIONS = 2  # 理由の文の数（同じ理由の体験はまとめる）
_GENERIC_NOTES = set()  # Travel guidance is rendered once in payload.travel_note.
_NOT_FOUND = "見つかりませんでした"
_NOT_FOUND_EN = tr("note.none_found", "en").split(".")[0]  # "No experiences matching these conditions were found"
# 体験名・場所名の語のうち、それだけでは「その体験を名指しした」とみなさない語
_MENTION_GENERIC = {
    "鳥海山", "鳥海山麓", "鳥海", "日帰り", "日帰り登山", "散策", "周辺散策", "園地散策", "往復", "見学", "体験",
    "キャンプ場", "海水浴場", "道の駅", "ビジターセンター", "温泉", "湿原", "公園", "神社", "牧場", "山頂",
}
_MENTION_SPLIT = re.compile(r"[\s・／/（）()「」【】〜]+")
_CLIMB = re.compile(r"登[りるれろらっ山頂拝]")


def _is_not_found(note: str) -> bool:
    return _NOT_FOUND in note or note.startswith(_NOT_FOUND_EN)


def _sentence(text: str, lang: str = "ja") -> str:
    t = (text or "").strip()
    if lang == "en":
        return t if not t or t.endswith((".", "!", "?")) else t + "."
    return t if not t or t.endswith(("。", "！", "？")) else t + "。"


def _reason_clause(reason, lang: str = "ja") -> str:
    """理由の文（render.reason_for の定型）を「〜選びました」に続く形にする。語は変えない。"""
    text = reason.text.strip()
    if reason.code == "variety":
        return tr("answer.variety", lang)
    if lang == "en":  # "In season now (autumn leaves)" → "in season now (autumn leaves)"
        return text[:1].lower() + text[1:].rstrip(".")
    m = re.match(r"^(.*?)(なので|ので)（(.+)）$", text)
    if m:  # 「今が見ごろなので（紅葉）」→「今が見ごろ（紅葉）なので選びました」
        return f"{m.group(1)}（{m.group(3)}）{m.group(2)}選びました"
    if text.endswith(("ので", "かねて")):
        return f"{text}選びました"
    return text.rstrip("。")  # 「固定した予定です」


def _slot_sentences(p: PlanPayload, lang: str = "ja") -> list[str]:
    out = []
    for row in sorted(p.slots, key=lambda x: tuple(map(int, x.start.split(":"))) if x.start else (99,99)):
        if row.activity_id:
            where = {"morning": "Morning", "afternoon": "Afternoon"}.get(row.slot, "Day") if lang == "en" else SLOT_JA.get(row.slot, row.slot)
            title = row.title
            if lang == "en" and re.search(r"[ぁ-ゖァ-ヺ一-龯]", title):
                title = row.experience or f"Experience {row.activity_id}"
            shown_time = row.start
            if lang == "ja" and row.start:
                hour, minute = map(int, row.start.split(':'))
                where = '午前' if hour < 12 else '午後'
                shown_time = f'{hour % 12 or 12}:{minute:02d}'
            out.append(f"{where} at {row.start}: {title.rstrip(chr(46))}." if lang == "en" else f"{where}{shown_time}は「{row.title}」。")
        elif row.lunch:
            info = row.lunch
            if info.packed:
                out.append("Lunch is during the activity." if lang == "en" else "お昼は行程の途中で取ります。")
            elif info.spot_id:
                experience = (info.experience or "").rstrip("。.")
                out.append(f"Lunch at {row.title}" + (f" ({experience})" if experience else "") + "." if lang == "en" else f"お昼は{row.title}で" + (f"（{experience}）" if experience else "") + "。")
            else:
                out.append("Lunch and a break in the area; no suitable experience-linked lunch spot was found nearby." if lang == "en" else "お昼は地域内で自由に休憩します。この近くに体験と結びついたお昼の場所は見つかりませんでした。")
    return out


@lru_cache(maxsize=1)
def _place_aliases():
    from app.crud.knowledge_store import load_aliases
    return load_aliases()


def _mention_terms(act, data) -> tuple[set[str], set[str]]:
    """（体験名の語, 場所名の語）。3字以上で、一般的すぎる語を除く。"""
    def parts(name: str) -> set[str]:
        n = unicodedata.normalize("NFKC", name)
        bare = re.sub(r"(?:周辺散策|園地散策|日帰り入浴|散策|見学|往復|体験)$", "", n).strip()
        cands = {n, bare, _PAREN_RE.sub("", n).strip(), *_MENTION_SPLIT.split(n)}
        return {c.strip() for c in cands if len(c.strip()) >= 3 and c.strip() not in _MENTION_GENERIC}

    title_terms = parts(act.title)
    title_terms.add(unicodedata.normalize("NFKC", act.name("en")))
    for alias in act.raw.get("aliases") or []:
        title_terms |= parts(alias)
    site = data.sites.get(act.first_site) if act.site_ids else None
    site_terms = parts(site.name) if site is not None else set()
    if site is not None:  # 2字の場所名そのもの（「飛島」）も名指しとみなす
        whole = unicodedata.normalize("NFKC", site.name).strip()
        if len(whole) >= 2 and whole not in _MENTION_GENERIC:
            site_terms.add(whole)
    if site is not None:
        site_terms.add(unicodedata.normalize("NFKC", site.display_name("en")))
        for alias in _place_aliases().get(site.name, []):
            term = unicodedata.normalize("NFKC", alias).strip()
            if len(term) >= 2 and term not in _MENTION_GENERIC:
                site_terms.add(term)
    return title_terms, site_terms


_PAREN_RE = re.compile(r"[（(][^）)]*[）)]")


def named_excluded(p: PlanPayload, user_text: str, data) -> list:
    """発話が名指しした「入れなかった体験」（体験名・別称・場所名、または登山の希望と「登山」の体験）。"""
    t = _kana(_mention_fold(user_text or ""))
    remembered = set(p.named_exclusion_mentions)
    if not t.strip() and not remembered:
        return []
    placed = [data.activities[s.activity_id] for s in p.slots
              if s.activity_id and s.activity_id in data.activities]
    placed_sites = {a.first_site for a in placed if a.site_ids}
    placed_climb = any("登山" in a.title for a in placed)
    climb = bool(_CLIMB.search(t))
    out = []
    for e in p.excluded:
        act = data.activities.get(e.activity_id)
        if act is None:
            continue
        title_terms, site_terms = _mention_terms(act, data)
        if act.id in remembered or any(_kana(_mention_fold(term)) in t for term in title_terms):
            out.append(e)
        elif act.site_ids and act.first_site not in placed_sites and any(_kana(_mention_fold(term)) in t for term in site_terms):
            out.append(e)  # 場所を名指し（同じ場所の体験がプランに入っていれば言わない）
        elif climb and "登山" in act.title and not placed_climb:
            out.append(e)
    return out


def _excluded_sentences(items: list, lang: str = "ja") -> list[str]:
    """名指しされた入れなかった体験と理由（理由の文はそのまま）。同じ理由はまとめる。"""
    by_reason: dict[str, list[str]] = {}
    for e in items:
        by_reason.setdefault(e.reason.text, []).append(e.title)
    out = []
    for text, titles in list(by_reason.items())[:MAX_EXCLUDED_MENTIONS]:
        names = tr("diff.title_join", lang).join(titles[:3])
        out.append(tr("answer.excluded", lang, names=names, text=_sentence(text, lang)))
    return out


def _confirmed_conditions(p: PlanPayload, lang: str = "ja") -> str:
    """利用者が確かめた条件（日付・天気・関心を除く）。「ペット「あり」」の形で並べる。"""
    items = [tr("answer.cond_item", lang, label=a.label, value=a.value_label) for a in p.assumptions
             if not a.inferred and a.key not in ("visit_date", "weather", "interest")]
    return tr("answer.cond_sep", lang).join(items)


NEW_CONVERSATION_TEXT = tr("answer.new_conversation")


def new_conversation_text(p: PlanPayload, lang: str = "ja") -> str:
    """別の日のプランを求められたターンの本文（§5.3 の「新しい相談」。組み直していない）。"""
    text = tr("answer.new_conversation", lang)
    if p.date is None:
        return tr("answer.kept_plan_shown", lang, text=text)
    return tr("answer.kept_plan", lang, day=md_label(p.date, lang), text=text)


def _unwrap(note: str, lang: str = "ja") -> str:
    """括弧1組だけで包まれた変化の1行（「（プランは変わりませんでした）」）は括弧を外す。"""
    o, c = ("(", ")") if lang == "en" else ("（", "）")
    if note.startswith(o) and note.endswith(c) and note.count(o) == 1:
        return note[1:-1]
    return note


# 計画39：会話の返答に「変化の記録」の言い回しを出さない（研究者の実機：「温泉・ひと休みを多めにしました
# （プランは変わりませんでした）」）。括弧つき・括弧を外した形・en の形を消す
_CHANGE_LOG = {
    "ja": re.compile(r"[（(]?(?:この日の地域の候補では、)?プランは変わりませんでした[）)]?[。]?"
                     r"|[^。、\n]*を(?:多め|少なめ|控えめ)にしました[。、]?|指定の体験数では組めないため、時間内で最も近い数にしました。?"),
    "en": re.compile(r"\(?[Tt]he plan did not change(?: with this area's candidates for the day)?\)?\.?"
                     r"|(?:^|(?<=\. )|(?<=; ))(?:More|Less) [^.;(]*?(?=[.;(]|$)[.;]?|The requested count does not fit; this plan uses the closest feasible count\.?"),
}


def strip_change_log(text: str, lang: str = "ja") -> str:
    # 計画52：括弧内の変更ログを除くときも、前後の文を区切る句点を残す。
    def remove_log(match):
        if lang != 'en' and 'プランは変わりませんでした' in match.group() and match.group().endswith('。'):
            prefix = text[:match.start()].rstrip()
            if prefix and prefix[-1] not in '。！？\n':
                return '。'
        return ''
    out = _CHANGE_LOG["en" if lang == "en" else "ja"].sub(remove_log, text)
    out = re.sub(r"^[、。,.;\s]+", "", out)
    return re.sub(r"[ 　]{2,}", " ", out).strip()


def _kept_reason(text: str, p: PlanPayload, lang: str = "ja") -> str:
    """計画57：条件を変えたのに体験が同じだったとき、条件の文のすぐ後ろに「そのままにした理由」を足す
    （「体力の目安を「しっかり」にしました」だけで終わり、組み直したのか分からなかった）。"""
    note = p.change_note or ''
    if not _CHANGE_LOG["en" if lang == "en" else "ja"].search(note) or not re.search(r"プランは変わりませんでした|plan did not change", note):
        return text
    condition = strip_change_log(note, lang).rstrip("。. ")
    from app.usecases.planning.condition_request import kept_condition_reason
    keys = [k for k, patterns in {
        'effort': r'体力|Activity level', 'party_size': r'人数|Party size',
        'youngest': r'同行者|Youngest', 'has_car': r'車を|Car ',
        'wheelchair': r'車椅子|Wheelchair', 'pets': r'ペット|Pets',
        'has_75plus': r'75歳|75\+',
    }.items() if re.search(patterns, condition, re.I)]
    if lang == 'ja' and 'effort' in keys and hasattr(p, 'plan_state') and p.plan_state.conditions.effort.value == 'easy':
        prefix = 'ご高齢の方とご一緒ですね。' if p.plan_state.conditions.has_75plus.value else '体力の目安を「らく」にしました。'
        return prefix + '今の体験はどれも無理のない範囲なので、プランはそのままです。'
    reason = kept_condition_reason(p, keys, lang) if hasattr(p, 'plan_state') else tr("req.kept", lang)
    if not condition or condition not in text or reason in text:
        return text
    i = text.index(condition) + len(condition)
    while i < len(text) and text[i] in "。.":
        i += 1
    sep = "。" if lang != "en" else ". "
    head = text[:i] if text[:i].endswith(("。", ".")) else text[:i] + sep.strip()
    return head + (" " if lang == "en" else "") + reason + (("" if lang != "en" else " ") + text[i:].lstrip() if text[i:].strip() else "")


def unchanged_preference_text(p: PlanPayload, data, lang: str = "ja") -> str:
    """好みだけを覚えて行程が変わらなかったときの短い返事。
    「好みとして覚えました」「〜と言っていただければ」のような機械的な言い回しは使わない（研究者 2026-11-06）。
    覚えたことは次の案から効くので、そのことだけを人の言葉で一言。"""
    if lang == "en":
        return "Got it. I'll keep that in mind for the next plans."
    return "わかりました。この先の案に反映します。"


def _edit_turn(p: PlanPayload) -> bool:
    from app.usecases.planning.edits import is_edit_turn
    return is_edit_turn(p)


def plan_answer_text(p: PlanPayload, user_text: str = "", data=None, lang: str = "ja", *, first_ok: bool = True,
                     previous: PlanPayload | None = None) -> str:
    outside = next((d.text for d in p.decisions if d.key == 'out_of_area_origin'), None)
    if outside:
        return outside
    from app.usecases.planning.peak import append_answer
    if previous is not None:
        old = {e.activity_id: e.reason for e in previous.excluded}
        previous_seq = max((h.seq for h in previous.plan_state.history), default=0)
        fresh = {h.target for h in p.plan_state.history if h.kind in ("named", "choose") and h.seq > previous_seq}
        p = p.model_copy(update={"named_exclusion_mentions": [aid for aid in p.named_exclusion_mentions
                           if aid in fresh or next((e.reason for e in p.excluded if e.activity_id == aid), None) != old.get(aid)]})
    text = _base_plan_answer_text(p, user_text, data, lang, first_ok=first_ok)
    text = append_answer(text, p, previous, data if data is not None else get_planning_data(), lang)
    if p.safety_lead:
        text = p.safety_lead + (" " if lang == "en" else "") + text.replace(p.safety_lead, "").lstrip()
    return text


def _base_plan_answer_text(p: PlanPayload, user_text: str = "", data=None, lang: str = "ja", *, first_ok: bool = True) -> str:
    """既存の本文に未解決の案内を一行足す（設計書 2026-10-18 §4.6）。"""
    from app.usecases.answer_display import clean_english_answer

    if p.status == "ok" and _edit_turn(p):
        # 計画52：直しの文にも変更の記録（「…を多めにしました（プランは変わりませんでした）」）を出さない
        note = _kept_reason(strip_change_log(p.change_note or '', lang), p, lang)
        return clean_english_answer(note) if lang == 'en' else note
    hint = tr("answer.unparsed_datetime", lang)
    if hint in p.notes:
        base = p.model_copy(update={"notes": [n for n in p.notes if n != hint]})
        text = _plan_answer_text(base, user_text, data, lang, first_ok=first_ok)
        # カードの問いに既に含まれる案内は、末尾への一行にまとめる。
        text = text.replace(hint, "").rstrip() + "\n" + hint
    else:
        text = _plan_answer_text(p, user_text, data, lang, first_ok=first_ok)
    text = strip_change_log(text, lang)
    # 計画52：昼の仮置き行と注記に同じ文がある場合は一度だけ出す。
    seen = set()
    parts = re.split(r'(?<=。)|(?<=[.!?])(?=\s)', text)
    kept = []
    for sentence in parts:
        key = re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', sentence).casefold())
        if not key or key not in seen:
            kept.append(sentence)
            if key:
                seen.add(key)
    text = ''.join(kept)
    text = _kept_reason(text, p, lang)
    if p.addon_offer and p.addon_offer.sentence not in text:
        text += (" " if lang == "en" else "") + p.addon_offer.sentence
    return clean_english_answer(text) if lang == "en" else text


def _bare_question(card: PlanPayload, lang: str = "ja") -> str:
    """表示中の聞き返しから、問いだけを取り出す（前の受け止めを次の返事に持ち越さない。計画71 R3）。
    日付の聞き返しは、保存した文に受け止めが混じり lead も空になることがある。"""
    q = card.question
    if q is None:
        return ""
    if q.lead:
        return q.text.removeprefix(q.lead)
    if q.key == "visit_date" or card.status == "need_date":
        past = card.plan_state.conditions.visit_date.value is not None
        text = tr("note.past_date" if past else "note.need_date", lang) + ("." if lang == "en" else "。")
        if q.text.endswith(text):
            return text
    return q.text


def pending_question_text(p: PlanPayload, lang: str = "ja") -> str | None:
    if p.status in ("need_date", "need_time", "day_over"):
        return plan_answer_text(p, lang=lang)
    if p.status in ("ok", "need_experience", "need_question") and p.question:
        return p.question.text
    return None


def _plan_answer_text(p: PlanPayload, user_text: str = "", data=None, lang: str = "ja", *, first_ok: bool = True) -> str:
    """plan_day が走ったターンの本文（基本1〜2文に、変更・名指しの除外・未解決の案内を足す）。"""
    if p.status == "ok" and _edit_turn(p):
        return p.change_note or ''
    if p.status in ("need_experience", "need_question") or p.status in ("need_time", "need_date") and p.question:
        return p.question.text if p.question else ""
    if intake_active(p.plan_state) and p.status in ("need_date", "need_time") and p.notes:
        return p.notes[0]
    if p.suggest_new_conversation:
        return new_conversation_text(p, lang)
    if p.status == "day_over":
        return day_over_text(p, lang)
    if p.status == "need_time":
        return need_time_text(p, lang)
    if p.status not in ("ok", "no_plan") or p.date is None:
        note = next((n for n in p.notes if n and n not in _ASK_DATE_NOTES), None)
        return _sentence(note, lang) if note else tr("answer.need_date", lang)
    data = data if data is not None else get_planning_data()
    day = md_label(p.date, lang)
    out: list[str] = []
    stay_just_answered = bool(p.plan_state.history and p.plan_state.history[-1].kind == "stay")
    if p.change_note and (stay_just_answered or not (first_ok and p.plan_state.intake)):
        out.append(_sentence(_unwrap(p.change_note.strip(), lang), lang))
    if first_ok and p.theme:
        out.append(_sentence(p.theme.text, lang))
    n = sum(1 for s in p.slots if s.activity_id)
    notes = [x for x in p.notes if x and x not in _GENERIC_NOTES]
    if n == 0:
        direction = tr("note.none_in_areas", lang, names="").split("。" if lang == "ja" else ". ")[-1]
        notes = [x.removesuffix(direction).rstrip() for x in notes]
        found = next((x for x in notes if _is_not_found(x)), None)
        cond = _confirmed_conditions(p, lang)
        if found and not (found.startswith("この条件") or found == tr("note.none_found", "en")):
            found = found[:1].lower() + found[1:] if lang == "en" else found
            out.append(tr("answer.found", lang, day=day, found=_sentence(found, lang)))  # 「象潟・中島台では、この条件で…」
        elif cond:
            out.append(tr("answer.none_cond", lang, day=day, cond=cond))
        else:
            out.append(tr("answer.none", lang, day=day))
        notes = [x for x in notes if not _is_not_found(x)]
    else:
        where = tr("answer.made_where", lang, area=p.area.name) if p.area else ""
        if not first_ok:
            out.append(tr("answer.made", lang, day=day, where=where, n=n))
        if first_ok:
            choices = {h.target for h in p.plan_state.history if h.kind == "choose"}
            focused = next((s for s in p.slots if s.activity_id in choices and s.reason and s.reason.code == "pinned"), None)
            reasoned = [s for s in p.slots if s.reason and s.reason.code in ("interest", "interest_inferred") and s.reason.clauses]
            # 主タグが好みに合う体験を先に（「おいしいもの」で副タグだけ食のサケの遡上を挙げない）
            interested = next((s for s in reasoned if s.activity_id in data.activities and s.reason.fits
                               and data.activities[s.activity_id].primary_tag == s.reason.fits[0].key),
                              reasoned[0] if reasoned else None)
            unavailable = any(n.endswith(tr("note.focus_unavailable", lang, title="", reason=tr("experience.reason.conditions", lang))[-8:]) for n in p.notes)
            slot = None if unavailable else focused or interested
            time = p.plan_state.conditions.start_time
            start = ""
            if time.status == "confirmed" and time.value is not None:
                h, m = divmod(time.value, 60)
                start = f" from {h}:{m:02d}" if lang == "en" else f"{h}時" + (f"{m}分" if m else "") + "から"
            area = p.area.name if p.area else ""
            why = ""
            if slot is not None and slot is interested and not focused:
                clause = slot.reason.clauses[0]
                tag = slot.reason.fits[0].label if slot.reason.fits else ""
                if lang == "en":
                    quote = re.search('“(.+?)”', clause)
                    from app.usecases.planning.intake_read import has_interest_words
                    if quote and not has_interest_words(quote[1]):
                        tag = ''
                        quote = None
                    if not quote:
                        tag = ""
                    why = f'You mentioned “{quote[1]}”, so ' if quote else f"Since you like {tag}, " if tag else ""
                else:
                    quote = re.search('『(.+?)』', clause)
                    from app.usecases.planning.intake_read import has_interest_words
                    if quote and not has_interest_words(quote[1]):
                        tag = ''
                        quote = None
                    if not quote:
                        tag = ""
                    why = f'『{quote[1]}』とのことなので、' if quote else f"{tag}がお好きと伺ったので、" if tag else ""
            if lang == "en":
                noun = "experience" if n == 1 else "experiences"
                centre = ", built around the experience you chose" if slot is not None and slot is focused else ""
                sentence = (f"{why}I planned {n} {noun} in {area} for {day}{start}{centre}." if why
                            else f"For {day}{start}, I planned {n} {noun} in {area}{centre}.")
            else:
                centre = f'「{slot.title}」を中心に' if slot else ""
                sentence = f"{day}{start}、{why}{centre}{area}で {n} 件組みました。"
            out.append(sentence)
        if p.mode == "rain":
            out.append(tr("answer.made_rain", lang))
        elif not p.weather.available:
            out.append(tr("answer.made_no_forecast", lang))
        if first_ok and p.plan_state.conditions.has_car.value is False:
            # 計画71 第2周：車なしの移動は、タクシーなどを見込んでいることを1回だけ言う（待ち時間は含まない）
            station = bool(p.plan_state.origin and p.plan_state.origin.kind == "station")
            out.append("Since you are travelling without a car, I have assumed a taxi or similar for getting around." if lang == "en"
                       else ("車なしなので、駅からはタクシーなどの利用を見込んでいます。" if station else "車なしなので、移動はタクシーなどの利用を見込んでいます。"))
    if any(s.lunch and not s.lunch.spot_id and not s.lunch.packed for s in p.slots):
        # 計画52：昼の仮置き行で説明するので、同じ理由の注記は重ねない。
        notes = [note for note in notes if note.rstrip('。.') != tr('lunch.none_near', lang).rstrip('。.')]
    out += _slot_sentences(p, lang)
    excluded = named_excluded(p, user_text, data)
    for e in excluded:
        act = data.activities.get(e.activity_id)
        title = act.name(lang) if act else e.activity_id
        # 具体的な理由を言ったら、同じ体験の一般的な注記（固定を外した・この日は組めない）は重ねない（計画58 実機）
        for key in ("note.pin_dropped", "note.focus_unavailable"):
            prefix, suffix = tr(key, lang, title=title, reason="__reason__").split("__reason__")
            notes = [note for note in notes if not (note.startswith(prefix) and note.endswith(suffix))]
    out += _excluded_sentences(excluded, lang)
    out += [_sentence(x, lang) for x in notes]
    if not n and p.excluded and p.chips:
        out.append(tr("answer.empty_closing", lang))
    if n and p.question is None:
        present = {tag for s in p.slots if s.activity_id in data.activities
                   for tag in (data.activities[s.activity_id].primary_tag, data.activities[s.activity_id].secondary_tag)}
        liked = sorted((tag for tag, i in p.plan_state.interests.items() if i.mean >= 1.0 and not i.avoid),
                       key=lambda tag: (-p.plan_state.interests[tag].mean, tag))
        follow = next((tag for tag in liked if tag not in present and any(c.id == f"more:{tag}" for c in p.chips)), None)
        if follow:
            out.append(tr("answer.follow_more", lang, word=tr(f"follow.{follow}", lang)))
    return _join_sentences(out, lang)


# ---------------------------------------------------------------------------
# プランと一緒に聞かれた個別の事実（plan_day のあとに検索を1回だけ許す。21編 §17）
# ---------------------------------------------------------------------------

FACT_WORDS = re.compile(
    r"駐車場|トイレ|電話|連絡先|問い?合わせ|営業時間|開館|休館|定休|料金|入館料|入場料|運賃|いくら|何台|何時|何分"
    r"|何円|何人|予約|売店|自販機|自動販売機|水場|シャワー|更衣室|授乳|おむつ|レンタル|貸し?出し|バス|タクシー"
    r"|時刻|標高|距離|何キロ|何km|所要|混雑|携帯|電波"
    # 英語（設計書 2026-10-18 §4.3）。大文字小文字を問わず語の境界で当てる（"waterfall" は water に当たらない）
    r"|(?i:\b(?:parking|toilets?|restrooms?|bathrooms?|phone|contact|hours|opens?|clos(?:e|es|ed|ing)|until"
    r"|fees?|price|cost|how\s+much|how\s+many|tickets?|admission|fare|reservations?|reserve|booking|book|shops?"
    r"|stores?|vending|water|showers?|changing\s+rooms?|nursing|diapers?|rental|rent|bus|taxi|train|timetable"
    r"|schedule|altitude|elevation|distance|how\s+far|how\s+long|crowded|busy|signal|reception|cell|wifi)\b)"
)
# 英語は「?」か、文頭・文の区切りのあとの疑問語に限る（"I want to…" や "make the afternoon an onsen" は要望。§4.3）
_QUESTION = re.compile(
    r"[？?]|(?:です|ます|ある|あります|でしょう)か|教えて|知りたい|わかる|分かる"
    r"|(?i:(?:^|[.!;])\s*(?:what|when|where|which|why|how|is\s+there|are\s+there|do\s+they|does\s+it|can\s+i"
    r"|can\s+we|could\s+you|should|tell\s+me|let\s+me\s+know|i'd\s+like\s+to\s+know|wondering)\b)"
)


# 新しい相談の合図（設計書 2026-10-17 §5.3「別の日のプランも作って」。LLM に判断させない）。
# - _OTHER_DAY_CUE：それだけで別の日の追加の相談（「別の日のプラン」「他の日も」「ほかの日の分」「もう1日」）
# - _ADDITIVE_CUE：date_text が別の日のときだけ追加の相談（「10月25日のプランも作って」「明日のもお願い」
#   「明日の分も組んで」「もう一つ」）。「〜も」の前が日・曜・週・末・の・分・プランのときに限る（「温泉も見たい」は要望）
# 英語（設計書 2026-10-18 §4.4）は語の境界で当てるため、空白を消す normalize 前の文にも当てる
_OTHER_DAY_CUE = re.compile(
    r"(?:別|他|ほか)の日(?:のプラン|の分|も)|もう(?:一|1)日"
    r"|(?i:\b(?:another|other|a\s+different|one\s+more|an\s+extra|a\s+second)\s+day\b)"
)
_ADDITIVE_CUE = re.compile(
    r"(?:日|曜|週|末|の|分|プラン)も(?:作|つく|組|くん|考|欲し|ほし|お願い|頼|見たい|出し)|もう(?:一|1)つ"
    r"|(?i:\b(?:also|as\s+well|another\s+plan|one\s+more\s+plan)\b|\btoo\b(?=\s*[.!?,;:]*\s*$))"
)


def wants_another_plan(user_text: str, date_changed: bool) -> bool:
    """表示中のプランに加えて別の日のプランを求める発話か（§5.3 の「新しい相談」。単純な規則）。

    英語の too は文末だけ、instead は追加より日付変更を優先する（設計書 2026-10-18 §4.4）。
    date_changed は date_text が表示中のプランと別の日に解けたか。合図の無い日付の変更（「やっぱり明日に
    する」「10月25日はどう？」）は False（条件の変更として組み直す）。
    """
    t = normalize(user_text)
    raw = unicodedata.normalize("NFKC", user_text or "")  # 英語の語の境界（空白）を残した文
    # 21編 §21.4：日本語の追加の合図より質問を優先する。
    if re.search(r"[日曜週末]も", t) and is_question(raw):
        return False
    return (bool(_OTHER_DAY_CUE.search(t) or _OTHER_DAY_CUE.search(raw))
            or (date_changed and not re.search(r"\binstead\b", raw, re.I)
                and bool(_ADDITIVE_CUE.search(t) or _ADDITIVE_CUE.search(raw))))


def safety_question(text: str) -> bool:
    return bool(re.search(r'危な|危険|安全|クマ|熊|単独行', text) and
                re.search(r'[？?]|ないか|大丈夫|教えて|注意|危なくない', text))


def is_question(user_text: str) -> bool:
    """英語設計 §4.3 の既存の疑問表現を照合する。"""
    return bool(_QUESTION.search(user_text or ""))


def asks_about_shown_plan(user_text: str, today: Date) -> bool:
    """表示中のプランがあり何も変わらない plan_day の発話が、質問か（設計書 2026-10-17 §5.3）。

    個別の事実の問い（asks_fact_beyond_plan）に加え、日付の語句のある問い（「明日は雨ですか？」）も質問とする
    （表示中のプランがあるときは date_text の無い日付の語句で組み直さないので、組み直しても同じプランになる）。
    """
    t = user_text or ""
    return asks_fact_beyond_plan(t) or (bool(_QUESTION.search(t)) and bool(find_date_phrases(t, today)))


def asks_fact_beyond_plan(user_text: str) -> bool:
    """発話がプランの相談に加えて個別の事実を聞いているか（単純な規則。21編 §17）。"""
    return bool(FACT_WORDS.search(user_text or "")) and bool(_QUESTION.search(user_text or ""))


_TRIP_REQUEST = re.compile(
    r"プラン|日帰り|行きたい|行こう|行ける|行って|出かけ|過ごし|コース|組んで|予定"
    r"|\b(?:go|going|visit|trip|travel|head|plan|itinerary|day out)\b", re.IGNORECASE,
)
_WEATHER_REQUEST = re.compile(r"天気|予報|雨|\b(?:weather|forecast|rain)\b", re.IGNORECASE)


def wants_plan_first(user_text: str) -> bool:
    """日時付き旅行相談と、計画55の条件なしの企画依頼を初回 plan_day に送る。

    placeless._PLAN_REQUEST の日付だけの語は旅行意図に含めず、事実・天気の問いを除く。
    日付解析の基準日は固定し、現在時刻や外部サービスに依存しない純粋判定とする。
    """
    from app.usecases.pending_reply import _PLAN_REQUEST, _STRONG_PLAN, _DESTINATION_ONLY, _TRIP_REFLECTION, _text
    if _TRIP_REFLECTION.fullmatch(_text(user_text)):
        return False
    if _PLAN_REQUEST.search(_text(user_text)) or _DESTINATION_ONLY.fullmatch(_text(user_text)):
        return True
    if (_STRONG_PLAN.search(_text(user_text)) and not asks_fact_beyond_plan(user_text)
            and not FACT_WORDS.search(user_text) and not _WEATHER_REQUEST.search(user_text)):
        return True
    return bool(
        _TRIP_REQUEST.search(user_text)
        and not asks_fact_beyond_plan(user_text)
        and not FACT_WORDS.search(user_text)
        and not _WEATHER_REQUEST.search(user_text)
        and (looks_like_datetime(user_text)
             or any(d is not None for _, d in find_date_phrases(user_text, Date(2000, 1, 1))))
    )


_BARE_RECOMMENDATION = re.compile(
    r"^\s*(?:何か|なにか)?(?:おすすめ|オススメ|お勧め)(?:は|って|ある|ありますか|を教えて(?:ください)?)?\s*[？?！!。]*\s*$"
    r"|^\s*(?:any\s+)?(?:recommendations?|suggestions?)\s*\??\s*$"
    r"|^\s*what\s+(?:do|would)\s+you\s+(?:recommend|suggest)\s*\??\s*$", re.I)


def bare_recommendation(text: str) -> bool:
    text = text.strip().rstrip('．。！!….?？').strip()
    return bool(_BARE_RECOMMENDATION.fullmatch(text) or re.fullmatch(
        r'(?:おすすめで(?:組んで|お願い(?:したい|します)?)?|お任せで|おまかせ(?:で)?|任せます|任せる|適当に|いい感じに)'
        r'|(?:whatever you recommend|surprise me|up to you|your pick|just recommend something)',
        text, re.I))


_STOP_QUESTIONS = re.compile(
    r'(?:聞き取りを|質問を)?やめて[、。\s]*進めて|もう(?:組んで|作って|プランを)|早く(?:組|作)|とりあえず(?:組|作|プラン)|'
    r'\bjust (?:make|build|plan)\b|\bplan it now\b|\bthat[\']?s enough questions\b|\bstop asking\b', re.I)


def stop_questions_requested(text):
    return bool(_STOP_QUESTIONS.search(text))


async def finalize_turn_question(payload, turn, settings):
    from app.usecases.question_writer import write_question
    now = turn.now or datetime.now(JST)
    async def replan(state):
        if turn.weather is not None:
            return plan(state, now, turn.weather, data=get_planning_data(settings), lang=turn.lang)
        return await build_plan(state, now=now, settings=settings, lang=turn.lang)
    return await write_question(payload, settings, turn.lang, replan)


_SITUATIONAL_WORDS = {
    'rain': (('屋内', 'indoors', 'indoor'), ('外', 'outside', 'outdoor')),
    'peak': (('優先', 'prioritize'), ('こだわらない', 'こだわりません', 'not important', 'no need')),
    'booking': (('予約', 'keep', 'book'), ('替え', 'replace')),
    'bear': (('続け', 'keep'), ('避け', 'avoid')),
    'walk': (('少なめ', '短く', 'less', 'short'), ('そのまま', 'usual')),
    'repeat': (('別の', 'different'), ('同じ', 'same')),
    'has_car': (('車あり', 'drive'), ('車なし', 'no car')),
    'effort': (('らく', 'easy'), ('ふつう', 'moderate'), ('しっかり', 'active')),
}


_NAMED_EFFORT = re.compile(
    r"体力(?:の目安)?(?:を|は|が)?\s*[「『\"]?(ゆったり|らく|楽|ふつう|普通|しっかり)"
    r"|\b(?:activity level|fitness(?: level)?|stamina)\s*(?:to|=|:|set to|at|as|of)?\s*[\"“'']?(easy|normal|moderate|active|hard)\b")
_EFFORT_WORD = {"ゆったり": "easy", "らく": "easy", "楽": "easy", "ふつう": "normal", "普通": "normal", "しっかり": "hard",
                "easy": "easy", "normal": "normal", "moderate": "normal", "active": "hard", "hard": "hard"}


# 体力の値の語。「楽しい」「楽しみ」の「楽」、「普通の」は値にしない。「しっかりめ」は「しっかり」。
_EFFORT_VALUE = re.compile(r"(ゆったり|らく(?!しい|しく|しみ)|楽(?!し|しい|しく|しみ|天)|ふつう|普通(?!の)|しっかり)(?:め|目)?"
                           r"|\b(easy|normal|moderate|active|hard)\b")
_EFFORT_NEG_BEFORE = re.compile(r"\b(?:not|no|rather than|instead of)\s+(?:(?:too|very|so|that|really|super|overly)\s+)?[「『\"']?$")
_EFFORT_NEG_AFTER = re.compile(r"[」』\"'\s]*(?:に|で)?(?:は)?(?:じゃなく|ではなく|じゃない|ではない|でなく|でない)")


def _named_effort(text):
    """「体力をしっかりに」「activity level to Active」のように、体力の値を名指ししたときだけ値を返す。
    否定した値（「しっかりじゃなくて」「not (too) active」）は採らず、最後に肯定した値を採る（計画62）。
    肯定の値が無ければ None（今の値のまま）。"""
    text = unicodedata.normalize("NFKC", text).lower()
    # 体力の句から後ろだけを見る（「楽しい場所で、体力は普通」の前半を拾わない）
    m0 = re.search(r"体力|\bactivity level\b|\bfitness\b|\bstamina\b", text)
    scope = text[m0.start():] if m0 else text
    affirmed, negated = [], False
    for m in _EFFORT_VALUE.finditer(scope):
        if _EFFORT_NEG_BEFORE.search(scope[:m.start()]) or _EFFORT_NEG_AFTER.match(scope, m.end()):
            negated = True
            continue
        affirmed.append(_EFFORT_WORD[m.group(1) or m.group(2)])
    # 「体力」の語が無いときは、名指しの形か「AじゃなくてB」「not A, B」の形だけを体力の言い方と読む
    if not (m0 or _NAMED_EFFORT.search(text) or negated):
        return None
    return affirmed[-1] if affirmed else None


def pending_intake_action(shown, text, lang='ja', today=None):
    text = re.sub(r"^[。.!！?？\s]+|[。.!！?？\s]+$", "", text)
    if not (shown and shown.status == 'need_question' and shown.question and len(text.strip()) <= 160):
        return None
    from app.usecases.pending_reply import pending_answer
    if not pending_answer(shown, text, lang, today or Date(2000, 1, 1), get_planning_data()):
        return None
    key = shown.question.key
    from app.usecases.planning.intake import skip_requested
    if skip_requested(text):
        return next((o.action.model_copy(deep=True) for o in shown.question.options if o.skip), None)
    if key in _SITUATIONAL_WORDS:
        options = [o for o in shown.question.options if not o.skip]
        word = _short_reply(text)
        index = 0 if word in _YES else 1 if word in _NO else None
        if index is None:
            # 計画58-D：否定の文も、曖昧な語の部分一致より発話の一致を先に読む。
            def answer_text(value):
                return re.sub(r"^[。.!！?？\s]+|[。.!！?？\s]+$", "", value.casefold())
            matches = [i for i, o in enumerate(options) if o.answer and answer_text(o.answer) == answer_text(text)]
            if not matches and key == "booking" and re.search(r"予約(?:なし|しない)|\b(?:without booking|no booking)\b", text, re.I):
                matches = [1]
            if not matches:
                matches = [i for i, o in enumerate(options) if o.label.casefold() in text.casefold()]
            if not matches:
                matches = [i for i, words in enumerate(_SITUATIONAL_WORDS[key]) if any(w in text.casefold() for w in words)]
            if len(matches) == 1:
                index = matches[0]
        if index is not None and index < len(options):
            return options[index].action.model_copy(deep=True)
    if key == 'stay':
        from app.usecases.planning.stay import parse_stay
        parsed = parse_stay(text,lang,today=shown.plan_state.conditions.visit_date.value == today)
        if parsed:
            return PlanAction(kind='set_condition',key='stay',value=text)
    if key == 'origin':
        from app.usecases.planning.edit_parse import is_edit_request, mentioned_activities
        if is_edit_request(text) and mentioned_activities(text, get_planning_data()):
            # 「湿原も入れたい」を出発地そのものにしない。通常経路で答えと名指しを別々に読む。計画58
            return None
        if (re.search(r'[?？]|どこ|いつ|何|どう|ですか|ますか|教えて|\b(?:what|where|when|how|can|is|are)\b',text,re.I)
                or find_date_phrases(text,today or datetime.now(JST).date())):
            return None
        from app.usecases.pending_reply import condition_change
        from app.usecases.planning.origin import resolve_place, stated_origin
        if condition_change(text, today or Date(2000, 1, 1)) and not (resolve_place(text, get_planning_data(), lang) or stated_origin(text, get_planning_data(), lang)):
            return None
        found = stated_origin(text, get_planning_data(), lang)
        if found:
            return None  # Read the original phrase so representative labels survive.
        return PlanAction(kind='set_condition',key='origin',value=text.strip())
    return None


def remember_intake_names(state, text, data):
    """計画58：問いの答えとは別に、明示された体験を覚える（会話545）。"""
    from app.usecases.planning.edit_parse import _ADD, mentioned_activities, edit_clauses
    for clause in edit_clauses(text):
        # 日本語の読点も操作の境界。外す依頼は引き続き扱わない。
        for body in re.split(r"[、,]", clause):
            if (not re.search(_ADD + r"|\b(?:add|include|put|fit in)\b", body, re.I)
                    or re.search(r"外して|やめ|入れない|入れません|\b(?:not|without|don't|no|remove|drop|skip)\b", body, re.I)):
                continue
            for aid in mentioned_activities(body, data):
                if state.focus is None or state.focus == aid:
                    state.focus = aid
                elif aid not in state.day.include and len(state.day.include) < 4:
                    state.day.include[aid] = "any"
                _push_history(state, "named", aid, "text", None)


def _ack_intake_names(payload, before_names, data, lang):
    """決定的な回答経路でも、名指しを覚えたことを一文で返す。計画58"""
    names = [h.target for h in payload.plan_state.history if h.kind == "named" and h.seq > before_names]
    ack = (" " if lang == "en" else "").join(tr("intake.named_add", lang, title=data.activities[aid].name(lang)) for aid in dict.fromkeys(names))
    if ack:
        if payload.question:
            prefix = ack + (" " if lang == "en" else "")
            payload.question.text = prefix + payload.question.text
            payload.question.lead = prefix + payload.question.lead
        elif payload.notes:
            payload.notes[0] = ack + (" " if lang == "en" else "") + payload.notes[0]
        else:
            payload.notes.insert(0, ack)


def _drop_intake_ack(text, lang):
    """先頭の定型の受け止め（intake.ack*／intake.skip*）を1つ外す。"""
    for key in ('intake.ack0', 'intake.ack1', 'intake.ack2', 'intake.skip0', 'intake.skip1', 'intake.skip2'):
        head = re.escape(tr(key, lang, value='\x00')).replace('\x00', r'[^。.!?]+?')
        m = re.match(head + r'\s*', text)
        if m:
            return text[m.end():]
    return text


async def answer_pending_intake(turn, settings):
    if safety_question(turn.user_text):
        shown = turn.plan_payload
        if shown and shown.status in ("need_question", "need_date", "need_time", "need_experience") and intake_active(shown.plan_state):
            turn.intake_question = True
        return None
    if turn.intake_reading or question_not_plan(turn.user_text, turn.lang):
        return None
    family = re.search(r'家族\s*([1-9]\d*)人', unicodedata.normalize('NFKC', turn.user_text))
    if (family and int(family[1]) <= 50 and not safety_mentions(turn.user_text).get("youngest")
            and not re.search(r"大人のみ|大人だけ", turn.user_text)
            and not (turn.plan_payload and turn.plan_payload.status == "ok")):
        from app.schemas.plan import QuestionOption
        state = turn.current_state().model_copy(deep=True)
        now = turn.now or datetime.now(JST)
        state = apply_args(PlanDayArgs(), state, turn.user_text, now.date(), get_planning_data(settings), time_from_text=True).state
        state.conditions.party_size.value = int(family[1])
        state.conditions.party_size.status = 'confirmed'
        if state.conditions.youngest.status != 'confirmed':
            from app.usecases.i18n import t
            state.conditions.youngest.status = 'default'
            state.intake = True
            if 'party' not in state.asked:
                state.asked.append('party')
            question = Question(key='party', text='お子さんも一緒ですか？', options=[
                QuestionOption(label='大人のみ', answer='大人のみです', action=PlanAction(kind='set_condition', key='youngest', value='none')),
                QuestionOption(label='子どもも一緒', answer='子どもも一緒です', action=PlanAction(kind='set_condition', key='party_children', value=True)),
            ])
            question.lead = f'ご家族{family[1]}人ですね。'
            question.text = question.lead + question.text
            payload = PlanPayload(status='need_question', plan_state=state, question=question)
            turn.payloads.append(payload)
            return payload
    now = turn.now or datetime.now(JST)
    shown = turn.plan_payload
    data = get_planning_data(settings)
    from app.usecases.planning.out_of_area import outside_origin, refusal
    pending_origin = bool(shown and shown.question and shown.question.key == 'origin')
    outside = outside_origin(turn.user_text, data, bare=pending_origin or bool(shown and shown.status.startswith('need_') and intake_active(shown.plan_state)))
    if outside:
        if shown and shown.status == 'ok':
            from app.usecases.planning.out_of_area import rejected_plan
            payload = rejected_plan(shown, outside, turn.lang)
        else:
            from app.usecases.planning.origin import origin_question, origin_context
            state = turn.current_state().model_copy(deep=True)
            payload = PlanPayload(status='need_question', plan_state=state,
                                  question=origin_question(state, data, turn.lang, unknown=outside,
                                                           ctx=origin_context(data, state, now, turn.weather)))
        turn.payloads.append(payload)
        return payload
    if shown and shown.question and shown.question.key == 'proposal_direction':
        return None
    if shown and shown.status == 'no_plan':
        from app.usecases.planning.intake_read import no_plan_change
        if no_plan_change(turn.user_text, now.date(), data, turn.lang):
            turn.intake_reading = True
            try:
                return await run_plan_day(PlanDayArgs(), turn, settings)
            finally:
                turn.intake_reading = False
    if shown and shown.status == "need_experience" and shown.question and shown.question.kind == "experience":
        from app.usecases.pending_reply import more_experiences
        from app.usecases.planning.experience import more_payload
        from app.usecases.planning.edit_parse import mentioned_activities
        if more_experiences(turn.user_text) and not mentioned_activities(turn.user_text, data):
            payload = more_payload(shown, now, turn.weather, data, turn.lang)
            turn.payloads.append(payload)
            return payload
    if shown and intake_active(shown.plan_state) and shown.status.startswith('need_') and stop_questions_requested(turn.user_text):
        from app.usecases.planning import situational
        state = turn.current_state()
        before_names = max((h.seq for h in state.history), default=0)
        remember_intake_names(state, turn.user_text, data)
        from app.usecases.planning.origin import remember_origin
        remember_origin(state, [turn.user_text], data, turn.lang)
        situational.stop_asking(state)
        # 体験の札も任意。日付・時間・出発地・同行者と成立条件は残す。
        if 'experience' not in state.asked:
            state.asked.append('experience')
        if 'agentq_stop_requested' not in state.asked:
            state.asked.append('agentq_stop_requested')
        key = shown.question.key if shown.question else None
        candidate = next((c for c in shown.question_candidates if c.id == shown.question.candidate_id), None) if shown.question else None
        action = PlanAction(kind='skip_question', key=key) if key in ('values', 'interest') or key in _SITUATIONAL_WORDS and candidate and candidate.kind == 'preference' else None
        if shown.status == 'need_experience':
            action = PlanAction(kind='chip', chip_id='omakase')
        if turn.weather is not None:
            payload = plan(state, now, turn.weather, action, data=get_planning_data(settings), lang=turn.lang)
        else:
            payload = await build_plan(state, action, now=now, settings=settings, lang=turn.lang)
        _ack_intake_names(payload, before_names, data, turn.lang)
        payload = await finalize_turn_question(payload, turn, settings)
        turn.payloads.append(payload)
        return payload
    from app.usecases.pending_reply import omakase_reply, omakase_action, proceed_reply, DELEGATION, with_pending_card, clarification_payload
    proceeding = bool(shown and shown.status.startswith("need_") and proceed_reply(turn.user_text))
    if proceeding:
        current = with_pending_card(shown)
        if current.question and DELEGATION.get(current.question.key) == "skip":
            payload = clarification_payload(shown, turn.user_text, turn.lang, kind="choose")
            turn.payloads.append(payload)
            return payload
    delegated = bool(shown and intake_active(shown.plan_state) and shown.status.startswith('need_') and (omakase_reply(turn.user_text) or proceeding))
    action = omakase_action(shown) if delegated else pending_intake_action(turn.plan_payload,turn.user_text,turn.lang,now.date())
    if action is None:
        from app.usecases.planning.intake_read import read_pending
        payload = await read_pending(turn, settings)
        if payload is None and shown and intake_active(shown.plan_state):
            # 質問と条件が別の句なら、読めた答えを優先して反映する。
            from app.usecases.planning.intake_read import fully_read
            from app.usecases.planning.edit_parse import is_plan_question
            clauses = re.split(r'[?？。!！]', turn.user_text)
            # 句のどれかが質問のときだけ分ける（「写真を撮りたい。元滝伏流水へ」のような希望の文は従来どおり）
            asked = any(c.strip() and is_plan_question(c.strip(), intake=True) for c in clauses)
            answers = [c.strip() for c in clauses if c.strip() and fully_read(c.strip(), now.date(), data, turn.lang)]
            if asked and len(clauses) > 1 and answers:
                original = turn.user_text
                turn.user_text = '、'.join(answers)
                try:
                    payload = await read_pending(turn, settings)
                finally:
                    turn.user_text = original
        if payload is None and shown and shown.status in ('need_question', 'need_date', 'need_time', 'need_experience') and intake_active(shown.plan_state):
            from app.usecases.planning.edit_parse import is_plan_question
            from app.usecases.pending_reply import pending_clarification
            if pending_clarification(shown, turn.user_text) != 'explain' and is_plan_question(turn.user_text, intake=True):
                turn.intake_question = True
        return payload
    state = turn.current_state()
    before_names = max((h.seq for h in state.history), default=0)
    remember_intake_names(state, turn.user_text, data)
    from app.usecases.planning.origin import remember_origin
    remember_origin(state, [turn.user_text], data, turn.lang)
    if turn.weather is not None:
        payload = plan(state,now,turn.weather,action,data=get_planning_data(settings),lang=turn.lang)
    else:
        payload = await build_plan(state,action,now=now,settings=settings,lang=turn.lang)
    _ack_intake_names(payload, before_names, data, turn.lang)
    if delegated:
        if payload.status == 'need_experience':
            payload.notes, payload.date_chips = list(shown.notes), list(shown.date_chips)
        else:
            carry_period(shown, payload, turn.lang)
        chosen = next((o.label for o in shown.question.options if o.action == action), '') if shown.question else ''
        if action.key == 'visit_date':
            chosen = next((c.label for c in shown.date_chips if c.date.isoformat() == action.value), str(action.value))
            if turn.lang == 'en' and action.value == now.date().isoformat():
                chosen = f"today, {now.strftime('%b')} {now.day}"
        if chosen and action.kind != "skip_question" and action.value != "omakase" and action.chip_id != "omakase":
            ack = f"I'll use {chosen}. " if turn.lang == 'en' else f"では、{chosen}で進めますね。"
            # 選んだ値の受け止め（「日の入りまでですね。」）は ack と同じことなので重ねない。
            if payload.question:
                payload.question.text = ack + _drop_intake_ack(payload.question.text, turn.lang)
                payload.question.lead = ack + _drop_intake_ack(payload.question.lead, turn.lang)
            else:
                payload.notes = [_drop_intake_ack(x, turn.lang) for x in payload.notes]
                payload.notes.insert(0, ack.strip())
    payload = await finalize_turn_question(payload, turn, settings)
    turn.payloads.append(payload)
    return payload


_YES = ('はい', 'うん', 'ええ', '延ばして', '延ばす', '伸ばして', 'お願い', 'そうして', 'そうする', 'それで', 'それでいい', 'いいよ', 'いいです',
        'これでいい', 'いいね', '決まり', "that's fine", 'sounds good', 'perfect', 'お願いします', 'おねがいします', 'yes', 'ok', 'okay', 'sure', 'please', 'extend', 'extend it', 'go ahead', 'yes please')
_NO = ('このままで', 'このまま', 'このままでいい', 'このままがいい', 'そのままで', 'いいえ', 'やめておく', 'やめて', 'やめます', 'いらない', '結構です', 'no', 'keep as is', 'no thanks')


def _short_reply(text: str) -> str:
    """短い返事を比べやすくする（「延ばしてください」「はい、お願いします」→「延ばして」「はい」）。"""
    w = unicodedata.normalize("NFKC", text).strip().casefold()
    w = re.sub(r"[。.!！?？、,\s]+$", "", w)
    base = w
    w = re.sub(r"(?:ください|下さい|ほしい|欲しい|もらえますか|くれますか|お願いします|おねがいします|します|です)$", "", w) or base
    w = re.sub(r"^(はい|yes|ok|okay)[、,\s].*$", r"\1", w)
    return w.strip("、, ")


def edit_answer(shown, text):
    """表示中の案への短い返事を、保存された操作へ戻す。"""
    from app.usecases.planning.edit_parse import EditSpec
    q = shown.question
    if not q or q.kind != 'edit':
        return None
    word = _short_reply(text)
    yes = word in _YES
    for i, option in enumerate(q.options):
        if option.action.kind == 'edit' and (word == option.label.casefold() or yes and i == 0):
            return EditSpec.loads(option.action.value)
    return None


def edit_turn_requested(turn):
    from app.usecases.planning.edit_parse import is_edit_request
    return is_edit_request(turn.user_text) or bool(turn.plan_payload and turn.plan_payload.question and turn.plan_payload.question.kind == 'edit' and (edit_answer(turn.plan_payload, turn.user_text) is not None or _short_reply(turn.user_text) in _NO)) or bool(('移しましょうか？' in turn.prev_assistant or 'Shall I move it to the evening?' in turn.prev_assistant) and _short_reply(turn.user_text) in _YES)


def shown_activity_hint(answer, user_text, shown, data, now=None, lang='ja'):
    """照合済みの質問への答えを、表示中の行程と照らす。"""
    from app.usecases.planning.edit_parse import mentioned_activities
    from app.usecases.planning.edits import activities, title
    from app.usecases.planning.context import PlanContext
    from app.usecases.planning.gates import evening_ok
    if 'プランに入っています' in answer or 'already in your plan' in answer:
        return ''
    named = set(mentioned_activities(user_text, data))
    if not named or not re.search(r'追加|足して|入れて|組み込|add|include|put.*plan', user_text, re.I):
        return ''
    slots = activities(shown)
    for aid in mentioned_activities(answer, data):
        if aid not in named:
            continue
        if aid not in slots:
            continue
        slot = slots[aid]
        name = title(slot, data, lang)
        text = f'{name} is already in your plan (from {slot.start}).' if lang == 'en' else f'{name}はもうプランに入っています（{slot.start}〜）。'
        if re.search(r'夜|夕方|夕食|日が暮れ|evening|night|after dark|tonight', user_text, re.I) and not slot.after_sunset:
            ctx = PlanContext.build(data, shown.plan_state, now or datetime.now(JST), None)
            if evening_ok(data.activities[aid], ctx, ctx.base_end, ctx.base_end + (data.activities[aid].dmax or 60)):
                text += ' Shall I move it to the evening?' if lang == 'en' else '夜に移しましょうか？'
        return text
    return ''
