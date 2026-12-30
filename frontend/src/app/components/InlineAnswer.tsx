import { useLang } from "../lib/i18n";
import type { PlanAction, PlanPayload } from "../lib/plan";
import { ConditionForm } from "./ConditionForm";

// 回答の選択肢は丸いチップで示す。
export function InlineAnswer({
  plan,
  disabled,
  onAction,
  onFreeAnswer,
}: {
  onFreeAnswer?: () => void;
  plan: PlanPayload;
  disabled: boolean;
  onAction: (action: PlanAction, answer?: string) => void;
}) {
  const { t } = useLang();
  if (plan.status !== "need_date" && plan.status !== "need_time") return null;
  return (
    <div data-testid="inline-answer" className="forest-answer py-3">
      <ConditionForm
        key={`${plan.status}:${plan.plan_state.version}`}
        kind={plan.status === "need_date" ? "date" : "time"}
        plan={plan}
        disabled={disabled}
        onAction={onAction}
      />
      {plan.status === "need_time" && (
        <button
          type="button"
          className="plan-chip min-h-11 px-3 mt-3"
          disabled={disabled}
          onClick={() => onAction({ kind: "skip_question", key: "start_time" }, t("intake.any_time"))}
        >
          {t("intake.skip")}
        </button>
      )}
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" className="plan-chip question-option" disabled={disabled} onClick={onFreeAnswer}>
          {t("chat.free_answer")}
        </button>
      </div>
    </div>
  );
}
