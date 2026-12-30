"""plan_day の引数のモデルとスキーマ、1ターン分の入出力（PlanTurn）、引数を当てた結果（Applied）。実行時には他の planning モジュールを import しない"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field

from app.schemas.plan import VALUE_IDS, Chip, Effort, InterestTag, PlanPayload, PlanState, ValueId, Youngest
from app.schemas.weather import WeatherContext

if TYPE_CHECKING:
    from app.core.settings import Settings


AreaId = Literal[
    "kisakata_nakajimadai",
    "nikaho_north",
    "honjo_yurihara",
    "hokodate_blueline",
    "yashima_haraigawa",
    "yuza",
    "sakata_yunodai",
    "tobishima",
]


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
    # 直しの意図はコードが発話から読む。LLM に edit の引数を見せると、時刻の変更を edit に入れて
    # start_text を空にするので、schema には出さず受け口だけ残す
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

    def evidence_texts(self) -> list[str]:
        """引数が根拠にした発話の語句（日付・時刻の語句と、各引数の evidence）"""
        out = [self.date_text, self.start_text, self.end_text]
        for name in (
            "party_size",
            "youngest",
            "has_75plus",
            "has_car",
            "pets",
            "wheelchair",
            "effort",
            "weather_mode",
            "area_hint",
        ):
            arg = getattr(self, name)
            out.append(getattr(arg, "evidence", None))
        for item in (*self.interest_changes, *self.avoid, *self.values):
            out.append(item.evidence)
        return [x for x in out if x]


TAG_IDS = list(InterestTag.__args__)


AREA_IDS = list(AreaId.__args__)


def _ev_obj(value: dict) -> dict:
    return {
        "type": "object",
        "properties": {"value": value, "evidence": {"type": "string"}},
        "required": ["value", "evidence"],
    }


# LLM に見せる引数の JSON スキーマ。pydantic の自動生成は anyOf/null/title で長くなるので手で書く。受け取った値の検査は PlanDayArgs で行う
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
            "type": "array",
            "description": "最大2つ",
            "items": {
                "type": "object",
                "properties": {
                    "tag": {"enum": TAG_IDS},
                    "direction": {"enum": ["like", "dislike"]},
                    "strength": {"enum": ["strong", "weak"]},
                    "evidence": {"type": "string"},
                },
                "required": ["tag", "direction", "strength", "evidence"],
            },
        },
        "avoid": {
            "type": "array",
            "description": "苦手な関心",
            "items": {
                "type": "object",
                "properties": {"tag": {"enum": TAG_IDS}, "evidence": {"type": "string"}},
                "required": ["tag", "evidence"],
            },
        },
        "weather_mode": _ev_obj({"enum": ["rain", "fair"]}),
        "area_hint": _ev_obj({"enum": AREA_IDS}),
        "values": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "value": {"enum": list(VALUE_IDS)},
                    "direction": {"enum": ["like", "dislike"]},
                    "evidence": {"type": "string"},
                },
                "required": ["value", "direction", "evidence"],
            },
        },
    },
}


_FULLWIDTH_PUNCT = re.compile(r"(?<![0-9０-９])([．，])|([．，])(?![0-9０-９])")


def normalize_punctuation(text: Any) -> Any:
    """全角のピリオド・カンマ（．，）を句点・読点に揃える。数字の間（9．5km、1，000）は触らない"""
    if not isinstance(text, str):
        return text
    return _FULLWIDTH_PUNCT.sub(lambda m: "。" if (m[1] or m[2]) == "．" else "、", text)


# run_plan_day と同じ形の呼び出し。聞き取りの答えの後処理が組み直しを呼び戻すために、run_plan_day 側から渡す（循環 import を避ける）
Replan = Callable[[PlanDayArgs, "PlanTurn", "Settings | None"], Awaitable[PlanPayload]]


@dataclass
class PlanTurn:
    """1ターン分の plan_day の入出力。chat_turn が作り、ツールが結果を置く"""

    plan_state: PlanState | None = None  # 会話の状態（snapshot と嗜好の合成。嗜好があれば表示中のプランが無くても入る）
    # 表示中のプラン＝最新 snapshot の payload。「最初のプラン」と変化の1行の基準はこちら
    plan_payload: PlanPayload | None = None
    previous_plan: dict | None = None
    prev_assistant: str = ""
    recent_assistant: list[str] = field(default_factory=list)
    prev_user: str = ""
    edit: EditOutcome | None = None
    user_text: str = ""  # 最新の利用者の発話（evidence の照合先）
    now: datetime | None = None  # テスト用。None なら現在時刻（JST）
    weather: WeatherContext | None = None  # テスト用。None なら気象庁（キャッシュつき）
    # コードが書く文（プラン・注記・本文）の言語（users.lang）。LLM の答えは発話の言語
    lang: str = "ja"
    intake_question: bool = False  # 聞き取りを保ったまま情報の質問に答える
    intake_reading: bool = False
    intake_questions: bool = False
    intake_voi: bool = True
    intake_agent_questions: bool = True
    offer_options: bool = False
    ask_only: bool = False  # 表示中の ok のプランがあれば、状態もプランも変えず質問として扱う
    payloads: list[PlanPayload] = field(default_factory=list)
    # 直近の plan_day を「表示中のプランへの質問」として扱った（組み直さず payloads に積まない）
    question: bool = False
    # 質問の早期 return でも、決定的な説明を保持する
    hints: list[str] = field(default_factory=list)
    summaries: list[str] = field(default_factory=list)  # LLM に返した要約（照合に使う）
    dropped: list[str] = field(default_factory=list)  # 照合で捨てた項目（記録用）
    cards: list[dict] = field(default_factory=list)  # 答えの下のカード（天気）
    read_evidence: list[str] = field(
        default_factory=list
    )  # LLM の引数が根拠にした発話の語句（読み残しの検出が「読まれた」と数える）

    def __setattr__(self, name, value):
        # 規則で読む発話はここで一度だけ整える。保存・表示する本文は別の経路で原文のまま
        if name == "user_text":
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


@dataclass
class Applied:
    state: PlanState
    notes: list[str] = field(default_factory=list)
    chips: list[Chip] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    # プランの注記に必ず出す文（最初のプランでも。「◯◯にしました」の notes とは別）
    warnings: list[str] = field(default_factory=list)
    # 未解決の語句の案内（警告とは別）
    hints: list[str] = field(default_factory=list)
    # 条件・嗜好・時刻・日付のどれかが変わったか（変わらなければ質問のターン）
    changed: bool = False


EditOp = Literal["add", "add_one", "remove", "replace", "move", "extend", "shorten", "keep", "lunch"]


When = Literal["any", "morning", "afternoon", "evening"]


_KEYS = dict(op="o", target="t", with_id="x", when="w", tags="g", until="u", keep="k", short_ids="s", counts="c")


class EditSpec(BaseModel):
    op: EditOp
    target: str | None = None
    with_id: str | None = None
    when: When | None = None
    tags: list[InterestTag] = Field(default_factory=list)
    until: int | None = None
    keep: list[str] = Field(default_factory=list)
    short_ids: list[str] = Field(default_factory=list, max_length=4)
    counts: dict[Literal["morning", "afternoon"], int] = Field(default_factory=dict)
    source: Literal["text", "llm", "both"] = "text"

    def dumps(self) -> str:
        """操作の短い JSON（出所 source は会話に再適用する情報ではないので保存しない）"""
        payload = {
            _KEYS[k]: v for k, v in self.model_dump().items() if k in _KEYS and v is not None and v != [] and v != {}
        }
        result = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(result) > 200:
            raise ValueError("編集指定が200字を超えています")
        return result

    @classmethod
    def loads(cls, s: str) -> EditSpec:
        reverse = {v: k for k, v in _KEYS.items()}
        return cls.model_validate({reverse[k]: v for k, v in json.loads(s).items()})


@dataclass
class EditOutcome:
    status: Literal["applied", "offered", "refused"]
    payload: PlanPayload
    text: str
    reason: str
    options: list[tuple[str, EditSpec | None]]
