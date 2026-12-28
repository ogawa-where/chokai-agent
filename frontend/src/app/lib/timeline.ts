// プランの時間軸の、体験の間の移動区間
import { t } from "./i18n";
import { groupSlots, type PlanPayload } from "./plan";
export interface TimelineLeg {
  from_no: number;
  to_no: number;
  from: string;
  to: string;
  minutes: number;
  label: string;
}
function metersBetween(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const rad = Math.PI / 180;
  const dy = (b.lat - a.lat) * rad * 6371000;
  const dx = (b.lon - a.lon) * rad * 6371000 * Math.cos(((a.lat + b.lat) / 2) * rad);
  return Math.hypot(dx, dy);
}
export function timelineLegs(plan: PlanPayload): TimelineLeg[] {
  const result: TimelineLeg[] = [];
  let previous = plan.departure ? { no: 0, title: plan.departure.label } : null;
  let previousPoint: { lat: number; lon: number } | null = null;
  for (const slot of groupSlots(plan.slots).flatMap((g) => g.items)) {
    if (slot.kind !== "activity" && slot.kind !== "lunch") continue;
    const minutes =
      previous?.no === 0 ? plan.departure?.travel_minutes : slot.travel_minutes;
    if (previous && minutes != null && minutes > 0)
      result.push({
        from_no: previous.no,
        to_no: slot.no,
        from: previous.title,
        to: slot.title,
        minutes,
        label: t(
          plan.plan_state.conditions.has_car.value === false
            ? "timeline.travel"
            : "plan.travel",
          { n: minutes },
        ),
      });
    previous = { no: slot.no, title: slot.title };
    previousPoint = slot.point ?? null;
  }
  if (previous && plan.return_leg) {
    // 1 分未満に丸まる区間は「約 0 分」と出さない。同じ敷地（約 300m 以内）なら「同じ場所」、そうでなければ最小 1 分。
    const target = plan.plan_state.destination ?? plan.plan_state.origin ?? null;
    const same = target && previousPoint ? metersBetween(previousPoint, target) <= 300 : false;
    const raw = plan.return_leg.travel_minutes;
    const minutes = raw >= 1 ? raw : same ? 0 : 1;
    result.push({
      from_no: previous.no,
      to_no: 100,
      from: previous.title,
      to: plan.return_leg.label,
      minutes,
      label:
        minutes === 0
          ? t("timeline.same_place")
          : t(
              plan.plan_state.conditions.has_car.value === false
                ? "timeline.travel"
                : "plan.travel",
              { n: minutes },
            ),
    });
  }
  return result;
}
