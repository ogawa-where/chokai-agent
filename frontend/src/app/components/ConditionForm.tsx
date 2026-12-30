// 条件の選び方のフォーム（日付・時刻・エリア・出発地など）。編集はシート内に留め、確定時だけ送る
import { AreaMapSheet } from "./AreaMapSheet";
import { AREA_IDS } from "../lib/areas";
import { PlaceSearch } from "./PlaceSearch";
import { originHereAction } from "../lib/geo";
import { getOrigins } from "../lib/route";
import { NOT_TRAILHEAD, sortOrigins } from "../lib/sortOrigins";

import type { RouteOrigin } from "../lib/plan";
import { dateAnswer, timeAnswer } from "../lib/intakeAnswer";
import { useEffect, useState } from "react";
import { useLang } from "../lib/i18n";
import { INTEREST_TAGS, interestLabel, type PlanAction, type PlanPayload } from "../lib/plan";
import { Calendar } from "./Calendar";

export type ConditionKind = "areas" | "origin" | "date" | "time" | "party" | "car" | "effort" | "interest";
type Value = string | number | boolean | string[];
function calendarDate(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
// 編集はシート内に留め、確定時だけ一度送る。
export function ConditionForm({
  kind,
  plan,
  disabled,
  onClose = () => {},
  onAction,
  pending = [],
}: {
  pending?: { key: string; value: Value }[];
  kind: ConditionKind;
  plan: PlanPayload;
  disabled: boolean;
  onClose?: () => void;
  onAction: (action: PlanAction, answer?: string) => void;
}) {
  const { t, lang } = useLang();
  const [origins, setOrigins] = useState<RouteOrigin[]>([]);
  const [locating, setLocating] = useState(false);
  useEffect(() => {
    if (kind !== "origin") return;
    let active = true;
    void getOrigins().then(
      (list) => {
        if (active) setOrigins(list);
      },
      () => {},
    );
    return () => {
      active = false;
    };
  }, [kind]);
  const c = plan.plan_state.conditions;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const min = calendarDate(today);
  const last = new Date(today);
  last.setDate(last.getDate() + 60);
  const max = calendarDate(last);
  const isToday = (pending.find((i) => i.key === "visit_date")?.value ?? c.visit_date.value ?? plan.date) === min;
  const initial: Record<string, Value> = {
    areas: c.areas?.value ?? [],
    origin: plan.plan_state.origin
      ? plan.plan_state.origin.kind === "here"
        ? `here:${plan.plan_state.origin.lat},${plan.plan_state.origin.lon}`
        : (plan.plan_state.origin.ref ?? `tap:${plan.plan_state.origin.lat},${plan.plan_state.origin.lon}`)
      : "",
    return_trip: plan.plan_state.origin?.return_trip ?? true,
    visit_date: c.visit_date.value ?? "",
    start_time: c.start_time?.value ?? (isToday ? "now" : 540),
    end_time: c.end_time?.value ?? "sunset",
    party_size: c.party_size.value,
    youngest: c.youngest.value,
    has_75plus: c.has_75plus.value,
    wheelchair: c.wheelchair.value,
    pets: c.pets.value,
    has_car: c.has_car.value,
    effort: c.effort.value,
  };
  const [areaMapOpen, setAreaMapOpen] = useState(false);
  const [values, setValues] = useState({
    ...initial,
    ...Object.fromEntries(pending.filter((i) => i.key !== "interest").map((i) => [i.key, i.value])),
  });
  const liked = INTEREST_TAGS.filter((tag) => {
    const i = plan.plan_state.interests[tag.id];
    return i && i.mean > 0 && !i.avoid;
  }).map((tag) => tag.id);
  const [selected, setSelected] = useState<string[]>(() => {
    const result: string[] = [...liked];
    for (const item of pending.filter((i) => i.key === "interest")) {
      const [id, mode] = String(item.value).split(":");
      const index = result.indexOf(id!);
      if (mode === "neutral") {
        if (index >= 0) result.splice(index, 1);
      } else if (index < 0) result.push(id!);
    }
    return result;
  });
  const [clearedAvoid, setClearedAvoid] = useState<string[]>(() =>
    pending
      .filter((i) => i.key === "interest" && String(i.value).endsWith(":neutral"))
      .map((i) => String(i.value).split(":")[0]!)
      .filter((id) => INTEREST_TAGS.some((tag) => tag.id === id && plan.plan_state.interests[tag.id]?.avoid)),
  );
  const set = (key: string, value: Value) => setValues((old) => ({ ...old, [key]: value }));
  const option = (key: string, value: Value, label: string) => (
    <button
      type="button"
      key={String(value)}
      aria-pressed={values[key] === value}
      className="plan-chip min-h-11 px-3 py-2 text-base"
      onClick={() => set(key, value)}
    >
      {label}
    </button>
  );
  const label = (text: string) => <p className="mb-2 mt-4 text-sm text-muted-foreground">{text}</p>;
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
  const apply = () => {
    let action: PlanAction;
    if (kind === "areas") {
      action = { kind: "set_condition", key: "areas", value: values.areas! };
    } else if (kind === "date" || kind === "car" || kind === "effort") {
      const key = kind === "date" ? "visit_date" : kind === "car" ? "has_car" : "effort";
      action = { kind: "set_condition", key, value: values[key]! };
    } else {
      const keys =
        kind === "origin"
          ? ["origin", "return_trip"]
          : kind === "time"
            ? ["start_time", "end_time"]
            : ["party_size", "youngest", "has_75plus", "wheelchair", "pets"];
      const items =
        kind === "interest"
          ? [
              // 新しく付けた関心と、推定のまま確定した関心（今のチップ「もっと◯◯を」と同じ重み）。
              ...selected
                .filter(
                  (id) =>
                    !liked.includes(id as (typeof liked)[number]) ||
                    plan.plan_state.interests[id as (typeof liked)[number]]?.status !== "confirmed",
                )
                .map((id) => ({ key: "interest", value: id })),
              ...clearedAvoid
                .filter((id) => !selected.includes(id))
                .map((id) => ({ key: "interest", value: `${id}:neutral` })),
              ...liked
                .filter((id) => !selected.includes(id))
                .map((id) => ({ key: "interest", value: `${id}:neutral` })),
            ]
          : keys
              .filter(
                (key) =>
                  (kind === "origin" && (key === "return_trip" || values[key] !== initial[key])) ||
                  kind === "time" ||
                  key === "party_size" ||
                  key === "youngest" ||
                  values[key] !== initial[key],
              )
              .map((key) => ({
                key,
                value:
                  key === "start_time" && values[key] === "now"
                    ? new Date().getHours() * 60 + new Date().getMinutes()
                    : values[key]!,
              }));
      if (!items.length && !pending.some((i) => i.key === "interest")) {
        onClose();
        return;
      }
      action = { kind: "set_conditions", items };
    }
    let answer: string | undefined;
    if (kind === "date") {
      answer = dateAnswer(String(values.visit_date), lang);
    } else if (kind === "time") {
      answer = timeAnswer(values.start_time as string | number, values.end_time as string | number, plan.sunset, lang);
    }
    if (answer === undefined) onAction(action);
    else onAction(action, answer);
    onClose();
  };
  return (
    <fieldset disabled={disabled || locating} aria-label={t(`conditions.${kind}`)}>
      {kind === "areas" && (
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
      )}
      {kind === "origin" && (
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
      )}
      {locating && <p role="status">{t("route.locating")}</p>}
      {kind === "date" && (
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
      )}
      {kind === "time" && (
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
      )}
      {kind === "party" && (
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
      )}
      {kind === "car" && (
        <div className="flex gap-2">
          {option("has_car", true, t("conditions.available"))}
          {option("has_car", false, t("conditions.no_car"))}
        </div>
      )}
      {kind === "effort" && (
        <div className="space-y-3">
          {(["easy", "normal", "hard"] as const).map((v) => (
            <div key={v}>
              {option("effort", v, t(`conditions.${v}`))}
              <p className="mt-1 text-sm text-muted-foreground">{t(`conditions.effort_desc_${v}`)}</p>
            </div>
          ))}
        </div>
      )}
      {kind === "interest" && (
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
      )}
      <button
        type="button"
        disabled={
          disabled ||
          locating ||
          (kind === "origin" && !values.origin) ||
          (kind === "date" &&
            (!values.visit_date ||
              // サーバの候補（期間の日）はサーバが有効性を見ているので範囲の確認は省く
              (!(plan.date_chips ?? []).some((c) => c.date === String(values.visit_date)) &&
                (String(values.visit_date) < min || String(values.visit_date) > max))))
        }
        className="mt-5 min-h-11 w-full rounded-full bg-primary p-3 font-bold text-primary-foreground disabled:bg-[var(--primary-disabled)] disabled:text-[var(--primary-disabled-foreground)] disabled:border disabled:border-[var(--primary-disabled-border)] disabled:opacity-100"
        onClick={apply}
      >
        {t("conditions.apply")}
      </button>
    </fieldset>
  );
}
