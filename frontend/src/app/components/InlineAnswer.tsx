import { useLang } from "../lib/i18n";
import type { PlanAction, PlanPayload } from "../lib/plan";
import { ConditionForm } from "./ConditionForm";

// 回答欄は上の罫と枠の選択肢で示す。
export function InlineAnswer({ plan, disabled, onAction }: {
  plan: PlanPayload; disabled: boolean; onAction: (action: PlanAction) => void;
}) {
  const { t } = useLang();
  if (plan.status !== "need_date" && plan.status !== "need_time") return null;
  return <div data-testid="inline-answer" className="forest-answer border-t border-border py-3">
    <ConditionForm key={`${plan.status}:${plan.plan_state.version}`} kind={plan.status === "need_date" ? "date" : "time"} plan={plan} disabled={disabled} onAction={onAction} />
    <p className="mt-2 text-sm text-muted-foreground">{t("chat.free_answer")}</p>
  </div>;
}
