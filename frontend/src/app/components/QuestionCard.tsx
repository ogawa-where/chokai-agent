import { useLang } from "../lib/i18n";
import type { PlanAction, Question } from "../lib/plan";

// 回答欄は上の罫と枠の選択肢で示す。
export function QuestionCard({ question, disabled, onAction }: {
  question: Question; disabled: boolean; onAction: (action: PlanAction) => void;
}) {
  const { t } = useLang();
  return <div data-testid="chat-question" className="forest-answer border-t border-border py-3">
    <p>{question.text}</p>
    <div className="mt-2 flex flex-wrap gap-2">
      {question.options.map((option, index) => <button key={index} type="button" disabled={disabled} className="plan-chip question-option" onClick={() => onAction(option.action)}>{option.label}</button>)}
    </div>
    {question.free_text && <p className="mt-2 text-sm text-muted-foreground">{t("chat.free_answer")}</p>}
  </div>;
}
