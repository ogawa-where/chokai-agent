// 条件フォームの種類ごとの入力欄。
import type { ReactNode } from "react";
import { useLang } from "../lib/i18n";
import { AREA_IDS } from "../lib/areas";
import { originHereAction } from "../lib/geo";
import { NOT_TRAILHEAD, sortOrigins } from "../lib/sortOrigins";
import { INTEREST_TAGS, interestLabel, type PlanAction, type PlanPayload, type RouteOrigin } from "../lib/plan";
import type { ConditionValue as Value } from "../lib/conditionApply";
import { AreaMapSheet } from "./AreaMapSheet";
import { Calendar } from "./Calendar";
import { PlaceSearch } from "./PlaceSearch";

type Values = Record<string, Value>;
type Option = (key: string, value: Value, label: string) => ReactNode;
type SetValue = (key: string, value: Value) => void;

// 入力欄の見出し。
const label = (text: string) => <p className="mb-2 mt-4 text-sm text-muted-foreground">{text}</p>;

// 地域を選ぶ。
export function AreaFields({
  values,
  set,
  areaMapOpen,
  setAreaMapOpen,
}: {
  values: Values;
  set: SetValue;
  areaMapOpen: boolean;
  setAreaMapOpen: (open: boolean) => void;
}) {
  const { t } = useLang();
  return (
    <div className="flex flex-wrap gap-2">
      <button type="button" className="plan-chip min-h-11 px-3 text-base" onClick={() => setAreaMapOpen(true)}>
        {t("area.choose_map")}
      </button>
      <AreaMapSheet
        open={areaMapOpen}
        initial={values.areas as string[]}
        onClose={() => setAreaMapOpen(false)}
        onApply={(areas) => {
          set("areas", areas);
          setAreaMapOpen(false);
        }}
      />
      {AREA_IDS.map((id) => {
        const ids = values.areas as string[];
        const pressed = ids.includes(id);
        return (
          <button
            type="button"
            key={id}
            aria-pressed={pressed}
            className="plan-chip min-h-11 px-3 py-2 text-base"
            onClick={() => set("areas", pressed ? ids.filter((a) => a !== id) : [...ids, id])}
          >
            {t(`area.${id}`)}
          </button>
        );
      })}
      <button type="button" className="plan-chip min-h-11 px-3 py-2 text-base" onClick={() => set("areas", [])}>
        {t("conditions.reset_areas")}
      </button>
    </div>
  );
}

// 出発地を選ぶ（現在地・道の駅・登山口・場所の検索）。
export function OriginFields({
  values,
  set,
  option,
  origins,
  disabled,
  setLocating,
  onAction,
  onClose,
}: {
  values: Values;
  set: SetValue;
  option: Option;
  origins: RouteOrigin[];
  disabled: boolean;
  setLocating: (locating: boolean) => void;
  onAction: (action: PlanAction, answer?: string) => void;
  onClose: () => void;
}) {
  const { t } = useLang();
  return (
    <>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="plan-chip min-h-11 px-3 py-2"
          aria-pressed={String(values.origin).startsWith("here:")}
          onClick={() => {
            void (async () => {
              setLocating(true);
              const action = await originHereAction();
              setLocating(false);
              if (action.kind === "set_condition") {
                set("origin", action.value);
              } else {
                onAction(action, t("origin.answer"));
                onClose();
              }
            })();
          }}
        >
          {t("conditions.here")}
        </button>
        {sortOrigins(
          origins.filter((o) => o.kind === "michinoeki" || (o.kind === "trailhead" && !NOT_TRAILHEAD.has(o.id))),
        ).map((origin) => option("origin", origin.id, origin.label.replace(/「.*?」|『.*?』/g, "").trim()))}
      </div>
      <PlaceSearch disabled={disabled} onSelect={(p) => set("origin", p.id)} />
      <label className="mt-4 flex min-h-11 items-center gap-2">
        <input
          type="checkbox"
          checked={Boolean(values.return_trip)}
          onChange={(e) => set("return_trip", e.target.checked)}
        />
        {t("conditions.return_trip")}
      </label>
    </>
  );
}

// 日付を選ぶ（近道のチップとカレンダー）。
export function DateFields({
  plan,
  values,
  set,
  option,
  today,
  min,
  max,
  calendarDate,
}: {
  plan: PlanPayload;
  values: Values;
  set: SetValue;
  option: Option;
  today: Date;
  min: string;
  max: string;
  calendarDate: (date: Date) => string;
}) {
  const { t } = useLang();
  return (
    <>
      <div className="flex flex-wrap gap-2">
        {/* サーバの候補（「来週」「11月中旬」のような期間の日。need_date のとき）があればそれを近道にし、
            無ければ今日・明日・今度の土日。 */}
        {plan.date_chips && plan.date_chips.length > 0
          ? plan.date_chips.map((c) => option("visit_date", c.date, c.label))
          : (["today", "tomorrow", "saturday", "sunday"] as const).map((key, i) => {
              const date = new Date(today);
              date.setDate(date.getDate() + (i < 2 ? i : ((i === 2 ? 6 : 0) - date.getDay() + 7) % 7 || 7));
              return option("visit_date", calendarDate(date), t(`conditions.${key}`));
            })}
      </div>
      <Calendar
        value={String(values.visit_date)}
        min={min}
        max={max}
        initial={plan.date_chips?.[0]?.date}
        onSelect={(v) => set("visit_date", v)}
      />
    </>
  );
}

// 出発と終わりの時刻を選ぶ。
export function TimeFields({
  values,
  set,
  option,
  isToday,
}: {
  values: Values;
  set: SetValue;
  option: Option;
  isToday: boolean;
}) {
  const { t } = useLang();
  const timeInput = (key: string) => (
    <input
      aria-label={t(key === "start_time" ? "conditions.start" : "conditions.end")}
      type="time"
      className="mt-2 rounded-[12px] border border-input-border bg-input-background min-h-11 text-base p-2"
      value={
        typeof values[key] === "number"
          ? `${String(Math.floor(Number(values[key]) / 60)).padStart(2, "0")}:${String(Number(values[key]) % 60).padStart(2, "0")}`
          : ""
      }
      onChange={(e) => {
        if (e.target.value) {
          const [h, m] = e.target.value.split(":").map(Number);
          set(key, h! * 60 + m!);
        }
      }}
    />
  );
  return (
    <>
      {label(t("conditions.start"))}
      <div className="flex flex-wrap gap-2">
        {isToday && option("start_time", "now", t("conditions.now"))}
        {[540, 780, 840].map((v) => option("start_time", v, `${v / 60}:00`))}
      </div>
      {timeInput("start_time")}
      {label(t("conditions.end"))}
      <div className="flex flex-wrap gap-2">
        {option("end_time", "sunset", t("conditions.sunset"))}
        {[900, 960, 1020].map((v) => option("end_time", v, `${v / 60}:00`))}
      </div>
      {timeInput("end_time")}
    </>
  );
}

// 人数・最年少・そのほかの同行者を選ぶ。
export function PartyFields({ values, set, option }: { values: Values; set: SetValue; option: Option }) {
  const { t } = useLang();
  return (
    <>
      {label(t("conditions.size"))}
      <div className="flex items-center gap-4">
        <button
          type="button"
          aria-label={t("conditions.decrease_people")}
          disabled={Number(values.party_size) <= 1}
          className="h-11 w-11 rounded-[12px] border border-input-border disabled:opacity-30"
          onClick={() => set("party_size", Number(values.party_size) - 1)}
        >
          −
        </button>
        <b>{t("conditions.people", { n: Number(values.party_size) })}</b>
        <button
          type="button"
          aria-label={t("conditions.increase_people")}
          disabled={Number(values.party_size) >= 20}
          className="h-11 w-11 rounded-[12px] border border-input-border disabled:opacity-30"
          onClick={() => set("party_size", Number(values.party_size) + 1)}
        >
          ＋
        </button>
      </div>
      {label(t("conditions.youngest"))}
      <div className="flex flex-wrap gap-2">
        {(["none", "preschool", "elementary_low", "elementary_high", "junior_high_plus"] as const).map((v) =>
          option("youngest", v, t(`conditions.${v === "none" ? "adults" : v}`)),
        )}
      </div>
      {label(t("conditions.other"))}
      <div className="flex flex-wrap gap-2">
        {(
          [
            ["has_75plus", "senior"],
            ["wheelchair", "wheelchair"],
            ["pets", "pets"],
          ] as const
        ).map(([key, translation]) => (
          <button
            type="button"
            key={key}
            aria-pressed={Boolean(values[key])}
            className="plan-chip min-h-11 px-3"
            onClick={() => set(key, !values[key])}
          >
            {t(`conditions.${translation}`)}
          </button>
        ))}
      </div>
    </>
  );
}

// 体力の度合いを選ぶ。
export function EffortFields({ option }: { option: Option }) {
  const { t } = useLang();
  return (
    <div className="space-y-3">
      {(["easy", "normal", "hard"] as const).map((v) => (
        <div key={v}>
          {option("effort", v, t(`conditions.${v}`))}
          <p className="mt-1 text-sm text-muted-foreground">{t(`conditions.effort_desc_${v}`)}</p>
        </div>
      ))}
    </div>
  );
}

// 関心を選ぶ。
export function InterestFields({
  plan,
  selected,
  setSelected,
  clearedAvoid,
  setClearedAvoid,
}: {
  plan: PlanPayload;
  selected: string[];
  setSelected: (update: (old: string[]) => string[]) => void;
  clearedAvoid: string[];
  setClearedAvoid: (update: (old: string[]) => string[]) => void;
}) {
  const { t, lang } = useLang();
  return (
    <div className="flex flex-wrap gap-2">
      {INTEREST_TAGS.map((tag) => {
        const avoid = plan.plan_state.interests[tag.id]?.avoid && !clearedAvoid.includes(tag.id);
        return (
          <button
            type="button"
            key={tag.id}
            aria-pressed={selected.includes(tag.id)}
            className="plan-chip min-h-11 px-3 py-2 text-base disabled:opacity-50"
            onClick={() => {
              if (avoid) {
                setClearedAvoid((old) => [...old, tag.id]);
                return;
              }
              setSelected((old) => (old.includes(tag.id) ? old.filter((v) => v !== tag.id) : [...old, tag.id]));
            }}
          >
            {interestLabel(tag, lang)}
            {avoid && ` · ${t("conditions.avoid")}`}
          </button>
        );
      })}
    </div>
  );
}
