import { useState } from "react";
import { useLang } from "../lib/i18n";
import type { PlanAction, PlanPayload } from "../lib/plan";

export function PlanSuggestions({ plan, disabled, onAction }: {
  plan: PlanPayload; disabled: boolean; onAction: (action: PlanAction, label: string) => void;
}) {
  const { t } = useLang();
  const [used, setUsed] = useState<PlanPayload | null>(null);
  if (used === plan || !plan.suggestions?.length) return null;
  return <div className="plan-suggestions" data-testid="plan-suggestions" role="group" aria-label={t("chat.suggestions")}>
    {plan.suggestions.slice(0, 2).map((suggestion, index) => <button key={index} type="button"
      data-testid="plan-suggestion" disabled={disabled} onClick={() => {
        setUsed(plan); onAction(suggestion.action, suggestion.label);
      }}>{suggestion.label}</button>)}
  </div>;
}
