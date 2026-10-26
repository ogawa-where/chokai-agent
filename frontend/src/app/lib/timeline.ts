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
export function timelineLegs(plan: PlanPayload): TimelineLeg[] {
  const result: TimelineLeg[] = [];
  let previous = plan.departure ? { no: 0, title: plan.departure.label } : null;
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
  }
  if (previous && plan.return_leg) {
    const minutes = plan.return_leg.travel_minutes;
    result.push({
      from_no: previous.no,
      to_no: 100,
      from: previous.title,
      to: plan.return_leg.label,
      minutes,
      label: t(
        plan.plan_state.conditions.has_car.value === false
          ? "timeline.travel"
          : "plan.travel",
        { n: minutes },
      ),
    });
  }
  return result;
}
