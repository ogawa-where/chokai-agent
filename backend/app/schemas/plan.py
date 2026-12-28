"""1日プランの状態・操作・応答（docs/21_stage2_design.md §3.3・§6.1・§7.2）。

依存の終点。全層から参照可、この層は何も import しない（R11）。
サーバは状態を持たない。PlanState はクライアントが持ち、毎回送る（21編 §1.2）。
"""
from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.coordinates import Latitude, LatLon, Longitude
from app.schemas.limits import INT64_MAX, Utf8Str

ValueId = Literal["view", "learn", "move", "rest", "local", "unique"]
VALUE_IDS: tuple[ValueId, ...] = ("view", "learn", "move", "rest", "local", "unique")

CondStatus = Literal["confirmed", "inferred", "default", "unknown"]
Youngest = Literal["none", "preschool", "elementary_low", "elementary_high", "junior_high_plus"]
Effort = Literal["easy", "normal", "hard"]
InterestTag = Literal[
    "mountain", "wetland_forest", "water", "faith_history", "food", "onsen", "snow", "drive_cycle"
]
SlotName = Literal["morning", "lunch", "afternoon"]
DismissReason = Literal["not_interested", "too_hard", "visited", "none", "booking"]
Level = Literal["stop", "caution", "check"]

# ---------------------------------------------------------------------------
# 状態（§6.1）
# ---------------------------------------------------------------------------


class DateCond(BaseModel):
    value: Date | None = None
    status: CondStatus = "unknown"


class PartySizeCond(BaseModel):
    value: int = Field(default=2, ge=1, le=50)
    status: CondStatus = "default"


class YoungestCond(BaseModel):
    value: Youngest = "none"
    status: CondStatus = "default"


class BoolCond(BaseModel):
    value: bool = False
    status: CondStatus = "default"


class EffortCond(BaseModel):
    value: Effort = "normal"
    status: CondStatus = "default"


class TimeCond(BaseModel):
    """時刻（0時からの分）。None は既定（出発 9:00・終了 17:00 と日の入りの早い方）。設計書 field-experiment-design §5.2。"""

    value: int | None = Field(default=None, ge=0, le=24 * 60)
    status: CondStatus = "default"


class AreasCond(BaseModel):
    value: list[str] = Field(default_factory=list)
    status: CondStatus = "default"


class Conditions(BaseModel):
    """条件（判定＝ふるい分けに使う）。既定値は §6.2。"""

    areas: AreasCond = Field(default_factory=AreasCond, exclude_if=lambda v: not v.value)
    visit_date: DateCond = Field(default_factory=DateCond)
    party_size: PartySizeCond = Field(default_factory=PartySizeCond)
    youngest: YoungestCond = Field(default_factory=YoungestCond)
    has_75plus: BoolCond = Field(default_factory=BoolCond)
    has_car: BoolCond = Field(default_factory=lambda: BoolCond(value=True))
    pets: BoolCond = Field(default_factory=BoolCond)
    wheelchair: BoolCond = Field(default_factory=BoolCond)
    effort: EffortCond = Field(default_factory=EffortCond)
    start_time: TimeCond = Field(default_factory=TimeCond)
    end_time: TimeCond = Field(default_factory=TimeCond)


class Interest(BaseModel):
    """関心1つの嗜好（並べ替えにだけ使う）。初期値は mean=0, n=0（§6.3）。"""

    mean: float = Field(default=0.0, ge=-1.0, le=2.0)
    n: float = Field(default=0.0, ge=0.0)
    status: CondStatus = "unknown"
    avoid: bool = False
    evidence: str | None = Field(default=None, max_length=40)
    # 登録（オンボーディング）で利用者が選んだ関心。会話で言っていなくても「お好きと伺った」と言ってよい（計画71 第5周）
    registered: bool = Field(default=False, exclude_if=lambda value: not value)


class Dismissed(BaseModel):
    automatic: bool = Field(default=False, exclude_if=lambda value: not value)
    id: str
    reason: DismissReason = "none"


class HistoryEntry(BaseModel):
    seq: int
    kind: str
    target: str | None = None
    reason: str | None = None
    change: str | None = None


class DayShape(BaseModel):
    # 計画59：移動・時刻だけの組み直しで残す体験。出力前に外す一時の印。
    keep_only: list[str] | None = Field(default=None, exclude_if=lambda v: v is None)
    # 計画52：表示中の地域を保ち、隣接地域の既存の立ち寄りも残す。
    edit_area: str | None = None
    # 所要時間の範囲がある体験を、確認済みの最短版で組む。
    short_activities: list[str] = Field(default_factory=list, max_length=4, exclude_if=lambda v: not v)
    # 追加した体験が複数の地域にまたがる行程（直しの組み直しだけが組める）。状態から組み直すとき（取り消し・チップ）も、
    # その体験を地域をまたいで探す。組み直しのたびに、行程から求め直す。
    cross_area: bool = Field(default=False, exclude_if=lambda v: not v)
    # 計画52：組み直し用の include と、本人が選んだ体験を区別する。
    edit_protected: list[str] | None = None
    # 必ず含める体験と時間帯（最大4件）。固定と同じく成立する組だけを採る。
    include: dict[str, Literal["any", "morning", "afternoon", "evening"]] = Field(default_factory=dict, max_length=4)
    # 利用者が延長に同意した帰着の上限（分）。None は延ばさない。
    evening_until: int | None = Field(default=None, ge=0, le=22 * 60)
    # include 以外の体験が、主タグか副タグで少なくとも1つ満たす種類。
    want_tags: list[InterestTag] = Field(default_factory=list, max_length=3)
    addon: str | None = None
    pace: Literal["slow", "normal", "full"] | None = None
    counts: dict[Literal["morning", "afternoon"], Annotated[int, Field(ge=0, le=4, strict=True)]] = Field(default_factory=dict)
    period_tags: dict[Literal["morning", "afternoon"], InterestTag] = Field(default_factory=dict)
    lunch_position: Literal["between", "morning", "afternoon"] | None = None
    lunch_near: str | None = None
    lunch_spot: str | None = None
    # 計画52：昼食の依頼時だけ探索する寄り道の追加分。
    lunch_packed: bool = False
    # 計画71 第2周：「お昼いらない」。お昼の枠を置かない。
    lunch_skip: bool = False
    lunch_search_extra: int = Field(default=0, ge=0, le=30)


class Origin(BaseModel):
    kind: Literal["here", "station", "place"]
    ref: str | None = Field(default=None, max_length=40, pattern=r"^(?:(?:ORG|SITE)-[A-Za-z0-9-]+|osm:(?:node|way|relation)/[0-9]+)$")
    label: str = Field(max_length=80)
    lat: Latitude
    lon: Longitude
    status: Literal["confirmed", "device"] = "confirmed"
    return_trip: bool = True

    @model_validator(mode="after")
    def private_coordinates(self) -> Self:
        # OSM landmarks are public points; retain their exact coordinates for routing.
        if self.kind != "station" and not (self.ref or "").startswith("osm:"):
            self.lat, self.lon = round(self.lat, 2), round(self.lon, 2)
        return self


class PlanState(BaseModel):
    preferences: list[Literal["quiet", "less_walking", "scenery", "local_food", "kids"]] = Field(default_factory=list, max_length=5, exclude_if=lambda v: not v)

    @field_validator("preferences")
    @classmethod
    def unique_preferences(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))

    origin: Origin | None = None
    destination: Origin | None = None
    pending_date_choices: list[Date] = Field(default_factory=list)
    # 日が決まっていないあいだに言われた幅のある期間（「10月」）の最初の日。あとの答えの「24日」は、この月の日として読む
    pending_period: Date | None = Field(default=None, exclude_if=lambda v: v is None)
    day: DayShape = Field(default_factory=DayShape)
    intake: bool = False
    version: int = 1
    # 計画67：明示された子どもの人数。大人の人数には転用しない。
    child_count: int | None = Field(default=None, ge=0, le=50)
    conditions: Conditions = Field(default_factory=Conditions)
    interests: dict[InterestTag, Interest] = Field(default_factory=dict)
    # この会話で利用者が実際に言った関心の語句（Interest.evidence のうち）。理由文の「『…』とのことなので」は、ここにある語句だけを引く
    # （evidence は利用者単位の嗜好に入り、別の会話にも持ち越されるので、そのままでは別の会話の発言を引いてしまう）
    said: list[str] = Field(default_factory=list, max_length=20, exclude_if=lambda v: not v)
    values: dict[ValueId, Interest] = Field(default_factory=dict)
    chosen_values: list[ValueId] = Field(default_factory=list, max_length=2)
    weather_mode: Literal["auto", "rain", "fair"] = "auto"
    dismissed: list[Dismissed] = Field(default_factory=list)
    repeat_plan_ids: list[str] = Field(default_factory=list, exclude_if=lambda v: not v)
    repeat_plan_label: str | None = Field(default=None, exclude_if=lambda v: v is None)
    pinned: dict[SlotName, str] = Field(default_factory=dict)
    focus: str | None = Field(default=None, max_length=200, description="日時が決まったら中心に置く体験ID（会話側の項目）")
    difficulty_cap: Literal["L1"] | None = Field(
        default=None, description="チップ「急な道を避ける」で足す難易度の上限（体力は変えない）"
    )
    excluded_areas: list[str] = Field(
        default_factory=list, description="チップ「ほかの地域で」で外した地域（実装メモ §13 参照）"
    )
    prompted_avoid: list[InterestTag] = Field(
        default_factory=list, description="「◯◯を控えますか？」を出した関心（1回だけ出す）"
    )
    prompted_time: bool = Field(default=False, description="出発時刻を聞いたか（会話で1回だけ。§5.2）")
    asked: list[str] = Field(default_factory=list)
    # 計画41：状況に合わせた問いの答え（None は聞いていない＝今までどおり）
    peak_first: bool | None = Field(default=None, description="見ごろの体験を優先する（問い peak の答え）")
    avoid_previous: bool | None = Field(default=None, description="前の会話のプランの体験を避ける（問い repeat の答え）")
    previous_activities: list[str] = Field(default_factory=list, max_length=12,
                                           description="前の会話の最後のプランにあった体験（会話の始めに入れる）")
    # 計画41：会話をまたいで覚える状況の答え（preferences。次の会話では確かめの問いになる）
    learned: dict[str, bool] = Field(default_factory=dict)
    weather_sig: str | None = Field(default=None, description="前回の計画に使った気象の要約（変化の1行用）")
    # 計画52：直しの構造化記録。
    edits: list[dict] = Field(default_factory=list)
    history: list[HistoryEntry] = Field(default_factory=list, max_length=40)


# ---------------------------------------------------------------------------
# 操作（§7.2）
# ---------------------------------------------------------------------------


# 設計書 2026-10-20 計画11：シートの複数条件を1回の操作にまとめる。
class ConditionItem(BaseModel):
    key: str = Field(max_length=40)
    value: Annotated[str, Field(max_length=200)] | int | bool | list[str]

    @model_validator(mode="after")
    def area_list_only(self) -> Self:
        if isinstance(self.value, list) and self.key != "areas":
            raise ValueError("list values require areas")
        return self


class PlanAction(BaseModel):
    kind: Literal["edit", "chip", "remove", "pin", "unpin", "set_condition", "set_conditions", "recompute", "restore", "undo", "skip_question"] = Field(
        description="restore は外した体験（activity_id）を候補に戻す。undo は会話の1つ前のプランに戻す（§4.3）"
    )
    chip_id: str | None = Field(default=None, max_length=200)
    activity_id: str | None = Field(default=None, max_length=200)
    reason: DismissReason | None = None
    slot: SlotName | None = None
    key: str | None = Field(default=None, max_length=200, description="set_condition の項目（visit_date・effort・interest など）")
    value: Annotated[str, Field(max_length=200)] | int | bool | list[str] | None = None

    areas: list[str] | None = Field(default=None, max_length=8, exclude_if=lambda v: v is None)

    items: list[ConditionItem] | None = Field(default=None, min_length=1, max_length=8)

    @model_validator(mode="after")
    def require_condition_items(self) -> Self:
        if isinstance(self.value, list) and self.key != "areas":
            raise ValueError("list values require areas")
        if self.kind == "set_conditions" and self.items is None:
            raise ValueError("set_conditions requires items")
        if self.kind == "skip_question" and self.key not in {"edit", "origin", "start_time", "party", "party_size", "youngest", "has_car", "effort", "interest", "values", "rain", "peak", "booking", "bear", "walk", "repeat"}:
            raise ValueError("invalid skip_question key")
        return self

    @field_validator("value", mode="before")
    @classmethod
    def finite_value(cls, value: object) -> object:
        """非有限値は JSON 保存やエラー応答へ流さない。"""
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            raise ValueError("value must be finite")
        return value

    def storage_fields(self) -> dict:
        """操作に必要な欄だけを保存する。"""
        if self.kind == "chip" and self.key == "start_plan":
            return {"kind": "chip", "key": "start_plan", **({"areas": self.areas} if self.areas else {})}
        fields = {"edit": {"value"}, "skip_question": {"key"}, "chip": {"chip_id"}, "remove": {"activity_id", "reason"},
                  "pin": {"activity_id", "slot"}, "unpin": {"slot"},
                  "set_condition": {"key", "value"}, "set_conditions": {"items"}, "restore": {"activity_id"}}
        return self.model_dump(mode="json", include={"kind"} | fields.get(self.kind, set()), exclude_none=True)


class QuestionOption(BaseModel):
    value_id: ValueId | None = None
    answer: str | None = None
    skip: bool = False
    label: str
    action: PlanAction
    activity_id: str | None = None
    detail: str | None = None
    reason: str | None = Field(default=None, exclude_if=lambda v: v is None)  # 札の「なぜこの提案か」の1文（2026-11-08）
    area: str | None = None
    duration: str | None = None


class Question(BaseModel):
    kind: Literal["edit", "condition", "experience", "interest", "values", "lunch"] = "condition"
    key: str
    text: str
    options: list[QuestionOption]
    free_text: bool = True
    max_choices: int | None = None
    # 計画41：コードが作った問いの候補のうち、この問いがどれか（None は計画40 までの問い）
    candidate_id: str | None = None
    # 計画41：問いの前の文（相づち・案内・予報の1言）。問いの文を書き直すとき lead＋新しい問いにする
    lead: str = ""


class QuestionCandidate(BaseModel):
    """計画41：最初のプランの前に、コードが作る問いの候補（情報の価値で答えがプランを変えるものだけ）。

    事実は why・facts・text にあるものだけ（すべてデータと状態から）。エージェント（LLM）は候補から1つを選び、
    facts をすべて含む自然な問いの文を書く。検証に落ちたら text（コードの文）を使う。"""

    id: str = Field(max_length=80)
    key: str = Field(max_length=40)
    kind: Literal["feasibility", "preference"] = "preference"
    value: float = 0.0
    why: str = Field(default="", description="理由の1節（利用者の言語、データに基づく）。例：10月28日は雨の予報（降水確率70%）")
    topic: str = Field(default="", description="何を伺うか（考えの要約用）。例：屋内中心にするか")
    effect: str = Field(default="", description="答えでプランがどう変わるか（利用者の言語）")
    facts: list[str] = Field(default_factory=list, description="問いの文が必ず含む語（日付・体験名・季節など）")
    text: str = Field(description="コードの問いの文（予備）")
    options: list[QuestionOption] = Field(default_factory=list)


class PlanRequest(BaseModel):
    """POST /plan（設計書 field-experiment-design §4.3）。状態はサーバが会話の最新 snapshot と嗜好から合成する。"""

    model_config = ConfigDict(extra="forbid")

    conversation_id: int = Field(ge=1, le=INT64_MAX)
    here: LatLon | None = None
    answer: Utf8Str | None = Field(default=None, max_length=160)
    action: PlanAction | None = None


# ---------------------------------------------------------------------------
# 応答（§3.3）
# ---------------------------------------------------------------------------


class Link(BaseModel):
    label: str
    url: str


class Notice(BaseModel):
    """定型文（gate_rules.json の text をそのまま）。LLM は言い換えない（§4.2）。"""

    rule_id: str
    level: Level
    what: str
    do: str
    why: str = ""
    link: Link | None = None
    merged_rule_ids: list[str] = Field(default_factory=list, description="同じ文の規則（重ねて出さない）")
    collapsed: bool = Field(default=False, description="件数が多いとき「確認」をたたんで出す")
    applies_to: list[int] = Field(default_factory=list, description="day_checks で、複数のカードに共通の注意の枠番号")


class OptionItem(BaseModel):
    value: str
    label: str


class Assumption(BaseModel):
    key: str
    label: str
    value_label: str
    inferred: bool
    options: list[OptionItem] = Field(default_factory=list)


class ReasonFit(BaseModel):
    key: str
    label: str


class Reason(BaseModel):
    code: Literal["value", "interest", "interest_inferred", "season", "effort", "variety", "rain", "pinned", "lunch", "none"]
    text: str
    codes: list[str] = Field(default_factory=list)
    clauses: list[str] = Field(default_factory=list)
    fits: list[ReasonFit] = Field(default_factory=list)


class Point(BaseModel):
    lat: float
    lon: float
    label: str


class Tozan(BaseModel):
    required: bool
    links: list[Link] = Field(default_factory=list)
    note: str | None = None


class LunchOption(BaseModel):
    position: Literal["between", "morning", "afternoon"]
    label: str
    spot_name: str | None = None
    selected: bool = False


class LunchInfo(BaseModel):
    links: list[Link] = Field(default_factory=list)
    kind_label: str | None = None
    closed: str | None = None
    spot_id: str | None = None
    name: str | None = None
    food: str | None = None
    hours: str | None = None
    checks: list[str] = Field(default_factory=list)
    experience: str | None = None
    position: str = "between"
    near_label: str | None = None
    packed: bool = False
    options: list[LunchOption] = Field(default_factory=list)


class Slot(BaseModel):
    after_sunset: bool = False  # 延長前の終わり（17:00 と日の入りの早い方）を超える体験
    experience: str | None = None
    value_tags: dict[ValueId, int] | None = None
    slot: SlotName
    no: int
    span: int = Field(ge=1, le=3)
    start: str
    end: str
    order_in_slot: int = Field(default=1, ge=1, le=6)
    kind: Literal["activity", "free", "lunch", "lunch_placeholder"]
    travel_minutes: int | None = None
    travel_estimated: bool = False
    lunch: LunchInfo | None = None
    activity_id: str | None = None
    title: str
    duration_label: str | None = None
    interest_label: str | None = None
    reason: Reason | None = None
    verdict: Literal["ok", "check"] | None = None
    pinned: bool = False
    notices: list[Notice] = Field(default_factory=list)
    access_notes: list[Notice] = Field(default_factory=list)
    point: Point | None = None
    maps_url: str | None = None
    links: list[Link] = Field(default_factory=list)
    tozan: Tozan | None = None
    free_minutes: int | None = Field(
        default=None, description="午前・午後に1件だけで所要が枠の半分以下のとき、枠の残りの分（自由時間の目安）"
    )
    free_note: str | None = Field(default=None, description="「この枠は短めです（自由時間 約2時間）」")


class ExcludedReason(BaseModel):
    rule_id: str
    level: Level
    text: str


class Alternative(BaseModel):
    activity_id: str
    title: str
    note: str | None = None


class Excluded(BaseModel):
    activity_id: str
    title: str
    reason: ExcludedReason
    alternatives: list[Alternative] = Field(default_factory=list)


class WeatherSummary(BaseModel):
    weather_code: str | None = Field(default=None, exclude_if=lambda v: v is None)
    source: Literal["気象庁"] = "気象庁"
    fetched_at: datetime | None = None
    issued_at: datetime | None = None
    text: str | None = None
    pop: int | None = None
    temp_max: float | None = None
    rainy: bool = False
    available: bool = False
    note: str | None = None


class Chip(BaseModel):
    id: str
    label: str


class DateChip(BaseModel):
    id: str
    label: str
    date: Date


class TimeChip(BaseModel):
    """出発時刻の候補（need_time）。id は「time:<分>」。「今から」は id「time:now」・minutes None（/plan が今の時刻に直す）。"""

    id: str
    label: str
    minutes: int | None = None


class Area(BaseModel):
    id: str
    name: str


class DismissedItem(BaseModel):
    """外した体験（画面の「外した体験」の一覧と「戻す」に使う）。"""

    activity_id: str
    title: str
    reason: DismissReason = "none"
    reason_label: str = ""


class Decision(BaseModel):
    key: str
    text: str


class Theme(BaseModel):
    kind: Literal["narrative", "values"]
    id: str | None = None
    text: str


class Departure(BaseModel):
    label: str
    time: str
    travel_minutes: int | None = None
    travel_estimated: bool = False


class ReturnLeg(BaseModel):
    label: str
    time: str
    travel_minutes: int
    travel_estimated: bool = False


class AddonOffer(BaseModel):
    activity_id: str
    sentence: str
    action: PlanAction
    spare_minutes: int


def number_stays(slots: list[Slot]) -> list[Slot]:
    """Assign one visit sequence after scheduling, including located lunch stays."""
    slots = sorted(slots, key=lambda s: (tuple(map(int, s.start.split(":"))), s.order_in_slot))
    no = 0
    for slot in slots:
        if slot.kind in ("activity", "lunch"):
            no += 1
            slot.no = no
        else:
            slot.no = 0
    return slots


class PlanPayload(BaseModel):
    areas: list[Area] = Field(default_factory=list, exclude_if=lambda v: not v)
    edit_result: dict | None = None
    # 直前の表示が ok でないところに組んだ最初の ok。画面は条件を開く。
    first_ok: bool = False
    addon_offer: AddonOffer | None = None
    departure: Departure | None = None
    return_leg: ReturnLeg | None = None
    travel_note: str | None = None
    theme: Theme | None = None
    status: Literal["ok", "need_date", "need_time", "need_experience", "need_question", "day_over", "no_plan"] = Field(
        description="need_question はプランの前に条件を1つ聞く（question）。need_experience は体験の候補を選ぶ（question）。day_over は今日の行程の時間が過ぎた（date_chips は明日から）。need_time は出発時刻を聞く（time_chips）"
    )
    date: Date | None = None
    weekday_ja: str | None = None
    area: Area | None = None
    assumptions: list[Assumption] = Field(default_factory=list)
    slots: list[Slot] = Field(default_factory=list)
    named_exclusion_mentions: list[str] = Field(default_factory=list, exclude_if=lambda v: not v)
    excluded: list[Excluded] = Field(default_factory=list, max_length=5)
    day_checks: list[Notice] = Field(default_factory=list)
    weather: WeatherSummary = Field(default_factory=WeatherSummary)
    mode: Literal["fair", "rain"] = "fair"
    chips: list[Chip] = Field(default_factory=list)
    date_chips: list[DateChip] = Field(default_factory=list)
    sunset: str | None = None
    time_chips: list[TimeChip] = Field(default_factory=list)
    change_note: str | None = None
    decisions: list[Decision] = Field(default_factory=list)
    safety_lead: str = Field(default="", exclude_if=lambda v: not v)  # 初回の単独・早朝の注意
    notes: list[str] = Field(default_factory=list)
    dismissed_items: list[DismissedItem] = Field(
        default_factory=list, description="外した体験（新しい順）。plan_state.dismissed に体験名と理由の文を添えたもの"
    )
    plan_state: PlanState
    question: Question | None = None
    # 計画41：この問いを選んだ候補の一覧（エージェントが選び直し・言い直すための材料。画面は使わない）
    question_candidates: list[QuestionCandidate] = Field(default_factory=list)
    proposal_no: int = Field(default=1, ge=1)
    proposal_note: str = ""
    comparison_proposals: list[dict] = Field(default_factory=list, exclude=True)
    other_proposals: list[dict] = Field(default_factory=list, exclude=True)
    undo_proposal_no: int | None = None
    can_undo: bool = Field(default=False, description="このプランから「元に戻す」ができるか（サーバが保存時に立てる。§4.3）")
    snapshot_id: int | None = Field(
        default=None, description="このプランを書いた snapshot の id（保存後にサーバが立てる。登録で使う：§5.1 C）"
    )
    @model_validator(mode="after")
    def visit_numbers(self) -> "PlanPayload":
        # Also repairs snapshots created before lunch shared the visit sequence.
        self.slots = number_stays(self.slots)
        return self

    # 表示中のプランと別の日を言われた（組み直していない）。画面に「新しい相談を始める」を出す（§5.3）
    suggest_new_conversation: bool = False


class PlanTraceRow(BaseModel):
    key: str


class Highlight(BaseModel):
    # Keep schemas independent (R11); same wire format as chat.Highlight.
    start: int
    end: int
    kind: Literal["answer", "fact", "plan"]
    text: str


class PlanResponse(BaseModel):
    request_message: str | None = None
    thought: str | None = None
    elapsed_ms: int | None = None
    trace: list[PlanTraceRow] = Field(default_factory=list)
    question_message: str | None = None
    reply_message: str | None = None
    reply_highlights: list[Highlight] = Field(default_factory=list)
    plan: PlanPayload
    snapshot_id: int
    conversation_id: int
