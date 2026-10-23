import { useLang } from "../lib/i18n";
import type { PlanAction, Question } from "../lib/plan";

// 白いカードと選択肢で、会話の中の回答欄を揃える。
export function QuestionCard({ question, disabled, onAction }: {
  question: Question; disabled: boolean; onAction: (action: PlanAction) => void;
}) {
  const { t } = useLang();
  return <div data-testid="chat-question" className="forest-answer rounded-sm border border-border bg-card p-3">
    <p>{question.text}</p>
    <div className="mt-2 flex flex-wrap gap-2">
      {question.options.map((option, index) => <button key={index} type="button" disabled={disabled} className="plan-chip question-option" onClick={() => onAction(option.action)}>{option.label}</button>)}
    </div>
    {question.free_text && <p className="mt-2 text-sm text-muted-foreground">{t("chat.free_answer")}</p>}
  </div>;
}
