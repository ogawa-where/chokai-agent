// 条件フォームの「決める」を押したときに送る操作と、利用者の発話に当たる文を組み立てる。
import { dateAnswer, timeAnswer } from "./intakeAnswer";
import type { Lang } from "./i18n";
import { INTEREST_TAGS, type InterestTag, type PlanAction, type PlanPayload } from "./plan";

export type ConditionKind = "areas" | "origin" | "date" | "time" | "party" | "car" | "effort" | "interest";
export type ConditionValue = string | number | boolean | string[];
type InterestId = InterestTag;

export interface ConditionApplyInput {
  kind: ConditionKind;
  values: Record<string, ConditionValue>;
  initial: Record<string, ConditionValue>;
  selected: string[];
  clearedAvoid: string[];
  liked: InterestId[];
  plan: PlanPayload;
  pending: { key: string; value: ConditionValue }[];
  lang: Lang;
}

// 送る操作を決める。何も変えていなければ null（閉じるだけ）。
function actionFor({
  kind,
  values,
  initial,
  selected,
  clearedAvoid,
  liked,
  plan,
  pending,
}: ConditionApplyInput): PlanAction | null {
  if (kind === "areas") return { kind: "set_condition", key: "areas", value: values.areas! };
  if (kind === "date" || kind === "car" || kind === "effort") {
    const key = kind === "date" ? "visit_date" : kind === "car" ? "has_car" : "effort";
    return { kind: "set_condition", key, value: values[key]! };
  }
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
          ...liked.filter((id) => !selected.includes(id)).map((id) => ({ key: "interest", value: `${id}:neutral` })),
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
  if (!items.length && !pending.some((i) => i.key === "interest")) return null;
  return { kind: "set_conditions", items };
}

export function buildConditionApply(input: ConditionApplyInput): { action: PlanAction; answer?: string } | null {
  const action = actionFor(input);
  if (!action) return null;
  const { kind, values, plan, lang } = input;
  let answer: string | undefined;
  if (kind === "date") {
    answer = dateAnswer(String(values.visit_date), lang);
  } else if (kind === "time") {
    answer = timeAnswer(values.start_time as string | number, values.end_time as string | number, plan.sunset, lang);
  }
  return { action, answer };
}

// フォームを開いたときの値（いまの条件。出発地は「here:」「tap:」などの文字にする）。
export function initialConditionValues(plan: PlanPayload, isToday: boolean): Record<string, ConditionValue> {
  const c = plan.plan_state.conditions;
  return {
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
}

// 選択済みの関心。好きと推定した関心に、保留中の変更を重ねる。
export function initialSelectedInterests(
  liked: InterestTag[],
  pending: { key: string; value: ConditionValue }[],
): string[] {
  const result: string[] = [...liked];
  for (const item of pending.filter((i) => i.key === "interest")) {
    const [id, mode] = String(item.value).split(":");
    const index = result.indexOf(id!);
    if (mode === "neutral") {
      if (index >= 0) result.splice(index, 1);
    } else if (index < 0) result.push(id!);
  }
  return result;
}

// 保留中に「避ける」を外した関心。
export function initialClearedAvoid(plan: PlanPayload, pending: { key: string; value: ConditionValue }[]): string[] {
  return pending
    .filter((i) => i.key === "interest" && String(i.value).endsWith(":neutral"))
    .map((i) => String(i.value).split(":")[0]!)
    .filter((id) => INTEREST_TAGS.some((tag) => tag.id === id && plan.plan_state.interests[tag.id]?.avoid));
}
