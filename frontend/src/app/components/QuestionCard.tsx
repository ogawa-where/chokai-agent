import { PlaceSearch } from "./PlaceSearch";
import { keepHyphenated } from "../lib/nowrap";
import { ValuesQuestion } from "./ValuesQuestion";
import { useLang } from "../lib/i18n";
import type { PlanAction, Question } from "../lib/plan";

// 回答の選択肢は丸いチップで示す。
export function QuestionCard({
  question,
  disabled,
  onAction,
  onFreeAnswer,
}: {
  onFreeAnswer?: () => void;
  question: Question;
  disabled: boolean;
  onAction: (action: PlanAction, answer?: string) => void;
}) {
  const { t } = useLang();
  if (question.kind === "values" || (question.max_choices ?? 0) > 1)
    return (
      <ValuesQuestion
        key={JSON.stringify(question)}
        question={question}
        disabled={disabled}
        onAction={onAction}
        onFreeAnswer={onFreeAnswer}
      />
    );
  return (
    <div data-testid="chat-question" className="forest-answer py-3">
      {question.text && (
        <p className="bubble-assistant" aria-live="polite">
          {keepHyphenated(question.text)}
        </p>
      )}
      <div
        className={
          question.key === "proposal_direction" ? "mt-2 flex flex-col items-start gap-2" : "mt-2 flex flex-wrap gap-2"
        }
      >
        {question.options.map((option, index) => (
          <button
            key={index}
            type="button"
            disabled={disabled}
            className="plan-chip question-option"
            onClick={() => onAction(option.action, option.answer ?? option.label)}
          >
            {keepHyphenated(option.label)}
          </button>
        ))}
        {question.key !== "origin" && question.kind !== "edit" && question.free_text && (
          <button type="button" className="plan-chip question-option" disabled={disabled} onClick={onFreeAnswer}>
            {t("chat.free_answer")}
          </button>
        )}
      </div>
      {question.key === "origin" && (
        <PlaceSearch
          disabled={disabled}
          onSelect={(p) => onAction({ kind: "set_condition", key: "origin", value: p.id }, p.label)}
        />
      )}
    </div>
  );
}
