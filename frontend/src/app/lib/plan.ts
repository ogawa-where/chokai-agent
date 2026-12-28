import { parseFrame, readSSEFrames } from "./sse";
import { chatErrorText, type Highlight } from "./chat-stream";
import { deviceHere } from "./geo";
export interface PlanTraceRow { key: string }

// 1日プランの型と POST /plan（docs/21_stage2_design.md §3.3・§6.1・§7.2）。
//
// 型は backend/app/schemas/plan.py の写し。PlanState はサーバが会話のスナップショット
// として持ち、/plan には会話の id だけを送る（spec docs/design/field-experiment-design.md §4）。
// 文言（注意・理由・変化の1行）はサーバの定型文をそのまま出す。ここで言い換えない。
import { ApiError, DisplayError, API_BASE, detailMessage, safeJson } from "./api";
import { AuthError } from "./auth";
import { getLang, t, type Lang, type TKey } from "./i18n";

export type CondStatus = "confirmed" | "inferred" | "default" | "unknown";
export type Youngest =
  "none" | "preschool" | "elementary_low" | "elementary_high" | "junior_high_plus";
export type Effort = "easy" | "normal" | "hard";
export type InterestTag =
  | "mountain"
  | "wetland_forest"
  | "water"
  | "faith_history"
  | "food"
  | "onsen"
  | "snow"
  | "drive_cycle";

/**
 * 関心8種のチップ（オンボーディング、spec §3.2）。chokai_knowledge/data/interest_tags.json の
 * tags[].id・label_ja・label_en と同じ順・同じ表記（バックエンドの tag_labels と一致させる。
 * test/onboarding.test.tsx が fixtures の写しと比べる）。チップは今の言語の方を出す（計画6 Task 5）。
 */
export const INTEREST_TAGS: { id: InterestTag; label: string; label_en: string }[] = [
  { id: "mountain", label: "山歩き・登山", label_en: "Hiking & climbing" },
  { id: "wetland_forest", label: "湿原・森・花", label_en: "Wetlands, forests & flowers" },
  { id: "water", label: "滝・湧水・海", label_en: "Waterfalls, springs & sea" },
  { id: "faith_history", label: "歴史・信仰・祭り", label_en: "History, faith & festivals" },
  { id: "food", label: "食・酒・牧場", label_en: "Food, sake & farms" },
  { id: "onsen", label: "温泉・ひと休み", label_en: "Hot springs & rest" },
  { id: "snow", label: "雪あそび", label_en: "Snow play" },
  { id: "drive_cycle", label: "ドライブ・自転車", label_en: "Driving & cycling" },
];

/** 関心のチップの表示名（言語つき）。 */
export function interestLabel(tag: { label: string; label_en: string }, lang: Lang = getLang()): string {
  return lang === "en" ? tag.label_en : tag.label;
}
export type ValueId = "view" | "learn" | "move" | "rest" | "local" | "unique";
export type SlotName = "morning" | "lunch" | "afternoon";
export type DismissReason = "not_interested" | "too_hard" | "visited" | "none";
export type Level = "stop" | "caution" | "check";

// --- 状態（§6.1） -----------------------------------------------------------

export interface Cond<T> {
  value: T;
  status: CondStatus;
}

export interface Conditions {
  areas?: Cond<string[]>;
  visit_date: Cond<string | null>;
  party_size: Cond<number>;
  youngest: Cond<Youngest>;
  has_75plus: Cond<boolean>;
  has_car: Cond<boolean>;
  pets: Cond<boolean>;
  wheelchair: Cond<boolean>;
  effort: Cond<Effort>;
  start_time?: Cond<number | null>;
  end_time?: Cond<number | null>;
}

export interface Interest {
  mean: number;
  n: number;
  status: CondStatus;
  avoid: boolean;
}

export interface Origin {
  kind: "here" | "station" | "place"; ref: string | null; label: string; lat: number; lon: number;
  status: "confirmed" | "device"; return_trip: boolean;
}

export type PreferenceKey = "quiet" | "less_walking" | "scenery" | "local_food" | "kids";

export interface PlanState {
  preferences?: PreferenceKey[];
  origin?: Origin | null;
  destination?: Origin | null;
  focus?: string | null;
  asked?: string[];
  version: number;
  conditions: Conditions;
  interests: Partial<Record<InterestTag, Interest>>;
  weather_mode: "auto" | "rain" | "fair";
  dismissed: { id: string; reason: DismissReason }[];
  pinned: Partial<Record<SlotName, string>>;
  difficulty_cap?: "L1" | null;
  excluded_areas?: string[];
  prompted_avoid?: InterestTag[];
  weather_sig?: string | null;
  history: {
    seq: number;
    kind: string;
    target?: string | null;
    reason?: string | null;
    change?: string | null;
  }[];
}

// --- 操作（§7.2） -----------------------------------------------------------

export type PlanAction =
  | { kind: "edit"; value: string }
  | { kind: "chip"; chip_id: string }
  | { kind: "chip"; key: "start_plan"; areas?: string[]; chip_id?: undefined }
  | { kind: "remove"; activity_id: string; reason: DismissReason }
  | { kind: "pin"; slot: SlotName; activity_id?: string }
  | { kind: "unpin"; slot: SlotName }
  | { kind: "set_condition"; key: string; value: string | number | boolean | string[] }
  // 設計書 2026-10-20 計画11：複数の条件を一度に更新する。
  | { kind: "set_conditions"; items: { key: string; value: string | number | boolean | string[] }[] }
  // key は backend の PlanAction.skip_question が受ける一覧（schemas/plan.py）と同じ。問いの option の action はサーバが作るので、全部が来うる。
  | { kind: "skip_question"; key: "edit" | "origin" | "start_time" | "party" | "party_size" | "youngest" | "has_car" | "effort" | "interest" | "values" | "rain" | "peak" | "booking" | "bear" | "walk" | "repeat" }
  | { kind: "recompute" }
  /** 外した体験を候補に戻す（「外した体験」の一覧の「戻す」）。 */
  | { kind: "restore"; activity_id: string }
  /** 会話の1つ前のプランに戻す（サーバが snapshot から組み直す。計画3 Task 1・spec §4.3）。 */
  | { kind: "undo" };

// --- 応答（§3.3） -----------------------------------------------------------

export interface Link {
  label: string;
  url: string;
}

export interface Notice {
  rule_id: string;
  level: Level;
  what: string;
  do: string;
  why?: string;
  link?: Link | null;
  merged_rule_ids?: string[];
  collapsed?: boolean;
  applies_to?: number[];
}

export interface OptionItem {
  value: string;
  label: string;
}

export interface Assumption {
  key: string;
  label: string;
  value_label: string;
  inferred: boolean;
  options: OptionItem[];
}

export interface Reason {
  code: string;
  text: string;
  /** Older payloads provide only code and the full text. */
  clauses?: string[];
  fits?: { key: string; label: string }[];
  codes?: string[];
}

export interface Point {
  lat: number;
  lon: number;
  label: string;
}

export interface Tozan {
  required: boolean;
  links: Link[];
  note?: string | null;
}

export type LunchPosition = "between" | "morning" | "afternoon" | "near";
export interface LunchOption { position: Exclude<LunchPosition, "near">; label: string; spot_name: string | null; selected: boolean }
export interface LunchInfo {
  links?: Link[]; kind_label?: string | null; closed?: string | null;
  spot_id: string | null; name: string | null; food: string | null; hours: string | null;
  checks: string[]; experience: string | null; position: LunchPosition;
  near_label: string | null; packed: boolean; options: LunchOption[];
}
export interface Slot {
  after_sunset?: boolean;
  slot: SlotName;
  no: number;
  /** 同じ枠に入るときの順番（1〜6）。無ければ1件だけ。 */
  order_in_slot?: number | null;
  span: number;
  start: string;
  end: string;
  kind: "activity" | "free" | "lunch_placeholder" | "lunch";
  lunch?: LunchInfo | null;
  travel_minutes?: number | null;
  travel_estimated?: boolean;
  activity_id?: string | null;
  title: string;
  experience?: string | null;
  value_tags?: Record<string, number> | null;
  duration_label?: string | null;
  interest_label?: string | null;
  reason?: Reason | null;
  verdict?: "ok" | "check" | null;
  pinned: boolean;
  notices: Notice[];
  access_notes: Notice[];
  point?: Point | null;
  maps_url?: string | null;
  links: Link[];
  tozan?: Tozan | null;
  /** 午前・午後に1件だけで所要が枠の半分以下のとき、枠の残り（分）。 */
  free_minutes?: number | null;
  /** 「この枠は短めです（自由時間 約2時間）」（サーバの定型文）。 */
  free_note?: string | null;
}

export interface Excluded {
  activity_id: string;
  title: string;
  reason: { rule_id: string; level: Level; text: string };
  alternatives: { activity_id: string; title: string; note?: string | null }[];
}

/** 外した体験（plan_state.dismissed に体験名と理由の文を添えたもの。新しい順）。 */
export interface DismissedItem {
  activity_id: string;
  title: string;
  reason: DismissReason;
  reason_label: string;
}

export interface WeatherSummary {
  weather_code?: string | null;
  source: string;
  fetched_at?: string | null;
  issued_at?: string | null;
  text?: string | null;
  pop?: number | null;
  temp_max?: number | null;
  rainy: boolean;
  available: boolean;
  note?: string | null;
}

export interface Chip {
  id: string;
  label: string;
}

export interface DateChip extends Chip {
  date: string;
}

/** 出発時刻の候補（need_time）。「今から」は id "time:now"・minutes null（サーバが今の時刻に直す）。 */
export interface TimeChip extends Chip {
  minutes: number | null;
}

/** ok＝プランあり／need_date＝日付だけ聞く／need_time＝出発時刻だけ聞く／day_over＝今日はもう組めない（日付を選び直す）。 */
export type PlanStatus = "no_plan" | "ok" | "need_date" | "need_time" | "day_over" | "need_experience" | "need_question";

export interface Decision {
  key: "weather" | "safety" | "conditions" | "area" | "excluded" | "placed" | "no_plan_recovery";
  text: string;
}

export interface QuestionOption {
  value_id?: ValueId | null;
  label: string; action: PlanAction; answer?: string | null; skip?: boolean; activity_id?: string; detail?: string; reason?: string | null; area?: string; duration?: string;
}

export interface Question {
  kind?: "edit" | "condition" | "experience" | "interest" | "values" | "lunch";
  max_choices?: number | null;
  key: string;
  text: string;
  options: QuestionOption[];
  free_text: boolean;
  lead?: string;
}

export interface PlanPayload {
  areas?: { id: string; name: string }[];
  proposal_no?: number;
  proposal_note?: string;
  /** 直しの結果の記録。changed が偽なら、プランは変わっていない（確認・聞き返し・変更なし）。 */
  edit_result?: { changed?: boolean } | null;
  undo_proposal_no?: number | null;
  thought?: string | null;
  elapsed_ms?: number | null;
  first_ok?: boolean;
  addon_offer?: { activity_id: string; sentence: string; action: PlanAction; spare_minutes: number } | null;
  departure?: { label: string; time: string; travel_minutes: number | null; travel_estimated: boolean } | null;
  return_leg?: { label: string; time: string; travel_minutes: number; travel_estimated: boolean } | null;
  travel_note?: string | null;
  theme?: { kind: "narrative" | "values"; id?: string | null; text: string } | null;
  /** Transient /plan response messages, merged by postPlan for usePlan callers. */
  trace?: PlanTraceRow[];
  question_message?: string | null;
  request_message?: string | null;
  reply_message?: string | null;
  reply_highlights?: Highlight[];
  question?: Question | null;
  /** 組んだ理由。文はサーバが利用者の言語で作る。古い応答には無い。 */
  decisions?: Decision[];
  status: PlanStatus;
  date?: string | null;
  weekday_ja?: string | null;
  area?: { id: string; name: string } | null;
  assumptions: Assumption[];
  slots: Slot[];
  excluded: Excluded[];
  day_checks: Notice[];
  weather: WeatherSummary;
  mode: "fair" | "rain";
  chips: Chip[];
  date_chips: DateChip[];
  /** 出発時刻の候補（need_time のとき）。古いサーバは返さない。 */
  time_chips?: TimeChip[];
  sunset?: string | null;
  change_note?: string | null;
  notes: string[];
  /** 古いサーバは返さない（無ければ一覧を出さない）。 */
  dismissed_items?: DismissedItem[];
  /** このプランから「元に戻す」ができるか（サーバが保存時に立てる。古いサーバは返さない＝false）。 */
  can_undo?: boolean;
  /** このプランの snapshot の id（/plan・/chat の応答だけが持つ。保存した payload は null。§5.1 登録）。 */
  snapshot_id?: number | null;
  plan_state: PlanState;
  /** 表示中のプランと別の日を言われた（組み直していない）。「新しい相談を始める」を出す。古いサーバは返さない。 */
  suggest_new_conversation?: boolean;
}

// ---------------------------------------------------------------------------
// ルート検索（spec §6.3・§6.4。backend/app/schemas/route.py が正）。移動時間は表示だけに使う
// ---------------------------------------------------------------------------

/** 出発点などの座標。 */
export interface LatLon {
  lat: number;
  lon: number;
}

/** 1つの区間。from_no=0 は出発点、1以降はカードの番号。geometry は GeoJSON の LineString（[lon, lat]）。 */
// 設計書 2026-10-20 §5：旧応答では車として扱う。
export type RouteProfile = "driving" | "foot";
export interface RouteLeg {
  profile?: RouteProfile;
  from_no: number;
  to_no: number;
  geometry: { type: string; coordinates: [number, number][] };
  distance_m: number;
  duration_s: number;
}

/** POST /route の応答。取れなかった区間は legs に無く、error に1行（error_code はその種類。計画6 の言い換え用）。 */
export interface RoutePayload {
  warnings?: string[];
  legs: RouteLeg[];
  origin: LatLon | null;
  error: string | null;
  error_code?: "origin_far" | "stop_far" | "partial" | "failed" | "disabled" | "unroutable" | null;
}

/** 出発点の選び方（§6.3）。events に残す（現在地・地図のタップ・道の駅の候補）。 */
export type RouteOriginMode = "here" | "tap" | "station" | "search" | "chat" | "question";

/** GET /route/origins の1件（先頭が既定＝道の駅象潟）。 */
export interface RouteOrigin {
  name_en?: string;
  aliases?: string[];
  id: string;
  label: string;
  lat: number;
  lon: number;
  kind: string;
}

function isPlanResponse(value: unknown): value is PlanResponse {
  const plan = (value as { plan?: unknown } | null | undefined)?.plan;
  return typeof plan === "object" && plan !== null;
}

export interface PlanResponse {
  thought?: string | null;
  elapsed_ms?: number | null;
  trace?: PlanTraceRow[];
  question_message?: string | null;
  request_message?: string | null;
  reply_message?: string | null;
  reply_highlights?: Highlight[];
  plan: PlanPayload;
  snapshot_id: number;
  conversation_id: number;
}

/**
 * POST /plan（LLM を通さない。目標1秒以内）。不正な操作は 422 → ApiError、401 は AuthError。
 * プランの状態はサーバがその会話の最新のスナップショットから読み、変化の1行
 * （plan_note）もサーバが会話に保存する（spec §4）。
 */
export async function postPlan(
  conversationId: number,
  action: PlanAction | null,
  signal?: AbortSignal,
  answer?: string,
  onQueue?: (position: number | null) => void,
): Promise<PlanPayload> {
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}/plan`, {
      method: "POST",
      headers: { "content-type": "application/json", ...(onQueue ? { accept: "text/event-stream" } : {}) },
      credentials: "include",
      body: JSON.stringify({ ...await deviceHere(), conversation_id: conversationId, action, ...(answer !== undefined ? { answer } : {}) }),
      signal,
    });
  } catch (cause) {
    if (cause instanceof Error && cause.name === "AbortError") throw cause;
    throw new ApiError(
      0,
      cause,
      t("err.network"),
    );
  }
  // 401（セッション切れ）は AuthError。usePlan はこれを投げ直し、画面がログインへ戻す。
  if (resp.status === 401) throw new AuthError();
  let payload: unknown;
  if (resp.ok && resp.headers.get("content-type")?.includes("text/event-stream") && resp.body) {
    const consume = (frame: string) => {
      const { name, data } = parseFrame(frame);
      if (!data) return;
      let value: { position?: unknown; code?: string; message?: string };
      try { value = JSON.parse(data); }
      catch (cause) { console.error(cause); throw new DisplayError(t("err.stream_cut")); }
      if (name === "queue") onQueue?.(typeof value.position === "number" ? value.position : null);
      if (name === "result") payload = value;
      if (name === "error") throw new DisplayError(chatErrorText(value.code, value.message ?? ""));
    };
    await readSSEFrames(resp.body, consume);
    if (!payload) throw new DisplayError(t("err.stream_cut"));
  } else {
    const text = await resp.text();
    payload = text ? safeJson(text) : undefined;
  }
  if (!resp.ok)
    throw new ApiError(resp.status, payload, detailMessage(resp.status, payload));
  // 200 でも本文が壊れていたら、あとで undefined を読んで落ちる前にここで止める
  if (!isPlanResponse(payload)) throw new DisplayError(t("err.stream_unreadable"));
  const result = payload;
  return { ...result.plan, thought: result.thought, elapsed_ms: result.elapsed_ms, trace: result.trace, question_message: result.question_message, request_message: result.request_message, reply_message: result.reply_message, reply_highlights: result.reply_highlights ?? [] };
}

// --- 表示の補助 ---------------------------------------------------------------

/** 枠の見出し（午前・昼・午後）。今の言語で作る。 */
export function slotLabel(s: SlotName): string {
  return t(`plan.slot.${s}` as TKey);
}
const SLOT_ORDER: SlotName[] = ["morning", "lunch", "afternoon"];

/** 外す理由のチップ（ラベルは levelLabel と同じく描くときに t で引く）。 */
export const REMOVE_REASONS: { reason: DismissReason; key: TKey }[] = [
  { reason: "not_interested", key: "plan.reason.not_interested" },
  { reason: "too_hard", key: "plan.reason.too_hard" },
  { reason: "visited", key: "plan.reason.visited" },
  { reason: "none", key: "plan.reason.none" },
];

/** 注意の3段階の札。 */
export function levelLabel(level: Level): string {
  return t(`plan.level.${level}` as TKey);
}

export interface SlotGroup {
  slot: SlotName;
  /** 見出し。2枠以上を使う体験は「午前〜午後」のように範囲で出す。 */
  heading: string;
  items: Slot[];
}

/** 開始時刻で並べて、続く同じ時間帯を1つの見出しにまとめる。 */
export function timeMinutes(time: string): number {
  const [hours, minutes] = time.split(":").map(Number);
  return hours! * 60 + minutes!;
}
/** 自由時間の枠の名前。サーバが組んだ言語の定型（「自由時間」「Free time」）は、画面の言語の辞書で出す。 */
export function freeSlotTitle(title: string): string {
  return title === "自由時間" || title === "Free time" ? t("plan.free_title") : title;
}

export function freeDuration(raw: number): string {
  // 30分単位に丸める（「約221分」ではなく「約3時間半」。60分未満は分のまま）
  const minutes = raw >= 60 ? Math.round(raw / 30) * 30 : raw;
  if (minutes % 60 === 0) return t("plan.free_hours", { n: minutes / 60 });
  if (minutes > 60 && minutes % 60 === 30) return t("plan.free_half_hours", { n: getLang() === "ja" ? Math.floor(minutes / 60) : minutes / 60 });
  return t("plan.free_minutes", { n: minutes });
}

export function groupSlots(slots: Slot[]): SlotGroup[] {
  // 開始時刻の順。同時刻は枠内順序で決め、元の配列は変更しない。
  const sorted = [...slots].sort(
    (a, b) =>
      timeMinutes(a.start) - timeMinutes(b.start) ||
      (a.order_in_slot ?? 1) - (b.order_in_slot ?? 1) ||
      a.no - b.no,
  );
  const groups: SlotGroup[] = [];
  for (const s of sorted) {
    const last = groups[groups.length - 1];
    if (last && last.slot === s.slot) {
      last.items.push(s);
      continue;
    }
    groups.push({ slot: s.slot, heading: slotHeading(s), items: [s] });
  }
  return groups;
}

function slotHeading(s: Slot): string {
  const i = SLOT_ORDER.indexOf(s.slot);
  if (i < 0) return s.slot;
  if (s.span <= 1) return slotLabel(s.slot);
  const last = SLOT_ORDER[Math.min(SLOT_ORDER.length - 1, i + s.span - 1)]!;
  return t("plan.range", { a: slotLabel(s.slot), b: slotLabel(last) });
}

/** 枠の中の「短め」の注記（同じ枠の体験から最初の1つ）。 */
export function slotFreeNote(items: Slot[]): string | null {
  return items.find((s) => s.free_note)?.free_note ?? null;
}

const EN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const EN_WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** 「10月18日（日）」／英語は "Sun, Oct 18"（曜日は日付から）。日付が無ければ null。 */
export function dateLabel(plan: Pick<PlanPayload, "date" | "weekday_ja">): string | null {
  if (!plan.date) return null;
  const [y, m, d] = plan.date.split("-").map(Number);
  if (getLang() === "en") {
    const wd = EN_WEEKDAYS[new Date(Date.UTC(y!, m! - 1, d)).getUTCDay()];
    return t("plan.date", { m: EN_MONTHS[m! - 1] ?? m!, d: d!, wd: t("plan.date_wd", { wd: wd! }) });
  }
  return t("plan.date", { m: m!, d: d!, wd: plan.weekday_ja ? t("plan.date_wd", { wd: plan.weekday_ja }) : "" });
}

/** 注意（stop・caution）の件数。要約カードの「注意 n件」に使う。確認（check）は数えない。 */
export function countCautions(plan: PlanPayload): number {
  let n = 0;
  for (const s of plan.slots)
    for (const x of [...s.notices, ...s.access_notes]) if (x.level !== "check") n += 1;
  for (const x of plan.day_checks) if (x.level !== "check") n += 1;
  return n;
}

/** 当日に確かめることも含む、カードに出す注意・確認の総数。 */
export function countChecks(plan: PlanPayload): number {
  return (
    plan.day_checks.length +
    plan.slots.reduce((n, s) => n + s.notices.length + s.access_notes.length, 0)
  );
}

/**
 * 変化の1行を会話に出す形（§7.2）。会話への保存はサーバが同じ文面で行う
 * （plan_note）ので、ここは操作の直後に画面へ出す表示専用。変化の文が空（null・空白）なら
 * サーバは plan_note を保存しないので、ここも出さない（null を返す）。
 */
export function planUpdateNote(changeNote?: string | null): string | null {
  const note = changeNote?.trim();
  return note ? t("plan.updated_note", { note }) : null;
}

export async function cancelTurn({ clientTurnId }: { clientTurnId: string }): Promise<{ deleted: boolean; pending?: boolean }> {
  const resp = await fetch(`${API_BASE}/conversations/cancel`, {
    method: "POST", credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_turn_id: clientTurnId }),
  });
  if (resp.status === 401) throw new AuthError();
  const payload: unknown = safeJson(await resp.text());
  if (!resp.ok) throw new ApiError(resp.status, payload, detailMessage(resp.status, payload));
  return payload as { deleted: boolean; pending?: boolean };
}

/** Keep the map's former day-of safety reminder without duplicating specific notices. */
export function sheetDayChecks(plan: PlanPayload): Notice[] {
  const hasSafety = plan.day_checks.some(n =>
    /通行止|季節閉鎖|クマ|熊|road.{0,20}clos|seasonal.{0,20}clos|bear/i.test(`${n.rule_id} ${n.what} ${n.do}`),
  );
  return hasSafety ? plan.day_checks : [...plan.day_checks, {
    rule_id: "frontend-day-safety", level: "check", what: t("plan.day_safety"), do: "",
  }];
}

export function hasLunchDetail(slot: Slot): boolean {
  return slot.kind === "lunch" && !!slot.lunch?.spot_id && !slot.lunch.packed;
}

/** 食事の営業時間は、上の「食事」の行に同じ時間帯が入っているときは出さない（二重になる）。 */
export function showLunchHours(lunch: { hours?: string | null; food?: string | null }): boolean {
  return !!lunch.hours && !(lunch.food ?? "").includes(lunch.hours);
}

/** Forecast wording comes from the forecast, never from the itinerary's rain mode. */
export function forecastLabel(weather: WeatherSummary, lang: "ja" | "en"): string {
  const raw = weather.text?.trim() ?? "";
  const match = raw.match(/^(晴れ?|くもり|曇り?|雨|雪)/);
  const category = match?.[1];
  if (!category) return (lang === "en" && /[ぁ-ゖァ-ヺ一-龯]/.test(raw) ? "Forecast details unavailable" : raw) || (lang === "ja" ? "天気の詳細は確認できません" : "Forecast details unavailable");
  const key = category.startsWith("晴") ? "晴れ" : category.startsWith("曇") ? "くもり" : category;
  const en: Record<string, string> = { "晴れ": "Clear skies", "くもり": "Cloudy skies", "雨": "Rain", "雪": "Snow" };
  return lang === "ja" ? key : en[key]!;
}

/** 新しい案のカードにするプランか。変えていない返答（確認の質問など）は、表示中のプランの問い（ボタン）だけを更新する。 */
export function isNewProposal(plan: PlanPayload): boolean {
  return plan.edit_result?.changed !== false;
}
