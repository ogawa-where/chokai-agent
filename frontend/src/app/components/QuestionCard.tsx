import { useLang } from "../lib/i18n";
import type { PlanAction, Question } from "../lib/plan";

export function QuestionCard({ question, disabled, onAction }: {
  question: Question; disabled: boolean; onAction: (action: PlanAction) => void;
}) {
  const { t } = useLang();
  return <div data-testid="chat-question" className="rounded-xl border border-border p-3">
    <p>{question.text}</p>
    <div className="mt-2 flex flex-wrap gap-2">
      {question.options.map((option, index) => <button key={index} type="button" disabled={disabled} className="plan-action" onClick={() => onAction(option.action)}>{option.label}</button>)}
    </div>
    {question.free_text && <p className="mt-2 text-sm text-muted-foreground">{t("chat.free_answer")}</p>}
  </div>;
}
