// 条件の選び方のフォーム（日付・時刻・エリア・出発地など）。編集はシート内に留め、確定時だけ送る
import { getOrigins } from "../lib/route";

import type { RouteOrigin } from "../lib/plan";
import { useEffect, useState } from "react";
import { useLang } from "../lib/i18n";
import { INTEREST_TAGS, type PlanAction, type PlanPayload } from "../lib/plan";
import {
  buildConditionApply,
  initialClearedAvoid,
  initialConditionValues,
  initialSelectedInterests,
  type ConditionKind,
  type ConditionValue as Value,
} from "../lib/conditionApply";
import {
  AreaFields,
  DateFields,
  EffortFields,
  InterestFields,
  OriginFields,
  PartyFields,
  TimeFields,
} from "./ConditionFields";

export type { ConditionKind };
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
  const initial = initialConditionValues(plan, isToday);
  const [areaMapOpen, setAreaMapOpen] = useState(false);
  const [values, setValues] = useState({
    ...initial,
    ...Object.fromEntries(pending.filter((i) => i.key !== "interest").map((i) => [i.key, i.value])),
  });
  const liked = INTEREST_TAGS.filter((tag) => {
    const i = plan.plan_state.interests[tag.id];
    return i && i.mean > 0 && !i.avoid;
  }).map((tag) => tag.id);
  const [selected, setSelected] = useState<string[]>(() => initialSelectedInterests(liked, pending));
  const [clearedAvoid, setClearedAvoid] = useState<string[]>(() => initialClearedAvoid(plan, pending));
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
  const apply = () => {
    const result = buildConditionApply({ kind, values, initial, selected, clearedAvoid, liked, plan, pending, lang });
    if (!result) {
      onClose();
      return;
    }
    if (result.answer === undefined) onAction(result.action);
    else onAction(result.action, result.answer);
    onClose();
  };
  return (
    <fieldset disabled={disabled || locating} aria-label={t(`conditions.${kind}`)}>
      {kind === "areas" && (
        <AreaFields values={values} set={set} areaMapOpen={areaMapOpen} setAreaMapOpen={setAreaMapOpen} />
      )}
      {kind === "origin" && (
        <OriginFields
          values={values}
          set={set}
          option={option}
          origins={origins}
          disabled={disabled}
          setLocating={setLocating}
          onAction={onAction}
          onClose={onClose}
        />
      )}
      {locating && <p role="status">{t("route.locating")}</p>}
      {kind === "date" && (
        <DateFields
          plan={plan}
          values={values}
          set={set}
          option={option}
          today={today}
          min={min}
          max={max}
          calendarDate={calendarDate}
        />
      )}
      {kind === "time" && <TimeFields values={values} set={set} option={option} isToday={isToday} />}
      {kind === "party" && <PartyFields values={values} set={set} option={option} />}
      {kind === "car" && (
        <div className="flex gap-2">
          {option("has_car", true, t("conditions.available"))}
          {option("has_car", false, t("conditions.no_car"))}
        </div>
      )}
      {kind === "effort" && <EffortFields option={option} />}
      {kind === "interest" && (
        <InterestFields
          plan={plan}
          selected={selected}
          setSelected={setSelected}
          clearedAvoid={clearedAvoid}
          setClearedAvoid={setClearedAvoid}
        />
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
