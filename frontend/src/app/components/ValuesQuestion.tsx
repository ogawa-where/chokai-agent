import { useId, useState } from "react";
import { keepHyphenated } from "../lib/nowrap";
import { useLang } from "../lib/i18n";
import type { PlanAction, Question, QuestionOption } from "../lib/plan";

export function ValuesQuestion({
  question,
  disabled,
  onAction,
  onFreeAnswer,
}: {
  onFreeAnswer?: () => void;
  question: Question;
  disabled: boolean;
  onAction: (action: PlanAction, answer: string) => void;
}) {
  const { t } = useLang();
  const hintId = useId();
  const [selected, setSelected] = useState<string[]>([]);
  const max = question.max_choices ?? 2;
  const values = question.options.filter((option) => option.value_id);
  const chosen = values.filter((option) => selected.includes(option.value_id!));
  return (
    <div className="forest-answer py-3 values-question" data-testid="chat-question">
      <p className="bubble-assistant" aria-live="polite">
        {keepHyphenated(question.text)}
      </p>
      <ValuesLeadingOptions question={question} disabled={disabled} onAction={onAction} />
      <div
        role="group"
        aria-label={question.text}
        aria-describedby={max === 2 ? undefined : hintId}
        className="mt-2 flex flex-wrap gap-2"
      >
        {values.map((option) => {
          const id = option.value_id!;
          const pressed = selected.includes(id);
          return (
            <button
              key={id}
              type="button"
              className="plan-chip question-option"
              aria-pressed={pressed}
              disabled={disabled || (!pressed && selected.length >= max)}
              onClick={() =>
                setSelected((current) => (pressed ? current.filter((value) => value !== id) : [...current, id]))
              }
            >
              {keepHyphenated(option.label)}
            </button>
          );
        })}
      </div>
      {/* 2 つまでは質問文に書いてある（Choose up to two. / 2つまで）。二重に出さない */}
      {max !== 2 && (
        <p id={hintId} className="mt-2 text-sm text-muted-foreground">
          {t("values.limit", { n: max })}
        </p>
      )}
      <ValuesFooter
        question={question}
        chosen={chosen}
        disabled={disabled}
        onAction={onAction}
        onFreeAnswer={onFreeAnswer}
      />
    </div>
  );
}

// 「選ぶ」以外の選択肢（値の札でも「おまかせ」でもないもの）を並べる。
function ValuesLeadingOptions({
  question,
  disabled,
  onAction,
}: {
  question: Question;
  disabled: boolean;
  onAction: (action: PlanAction, answer: string) => void;
}): JSX.Element {
  return (
    <>
      {question.options
        .filter((option) => !option.value_id && !("value" in option.action && option.action.value === "omakase"))
        .map((option, index) => (
          <div key={index} className="mt-2">
            <button
              type="button"
              className="plan-chip values-done"
              disabled={disabled}
              onClick={() => onAction(option.action, option.answer ?? option.label)}
            >
              {option.label}
            </button>
          </div>
        ))}
    </>
  );
}

// 「決める」「おまかせ」「自分の言葉で答える」のボタンの並び。
function ValuesFooter({
  question,
  chosen,
  disabled,
  onAction,
  onFreeAnswer,
}: {
  question: Question;
  chosen: QuestionOption[];
  disabled: boolean;
  onAction: (action: PlanAction, answer: string) => void;
  onFreeAnswer?: () => void;
}): JSX.Element {
  const { t } = useLang();
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      <button
        type="button"
        className="plan-chip values-done"
        disabled={disabled || chosen.length === 0}
        onClick={() =>
          onAction(
            { kind: "set_condition", key: "values", value: chosen.map((option) => option.value_id).join(",") },
            t(chosen.length === 1 ? "values.answer_one" : "values.answer_two", {
              a: chosen[0]!.label,
              b: chosen[1]?.label ?? "",
            }),
          )
        }
      >
        {t("values.done")}
      </button>
      {question.options
        .filter((option) => !option.value_id && "value" in option.action && option.action.value === "omakase")
        .map((option, index) => (
          <button
            key={index}
            type="button"
            className="plan-chip is-ghost"
            disabled={disabled}
            onClick={() => onAction(option.action, option.answer ?? option.label)}
          >
            {option.label}
          </button>
        ))}
      {question.kind !== "edit" && question.free_text && (
        <button type="button" className="plan-chip question-option" disabled={disabled} onClick={onFreeAnswer}>
          {t("chat.free_answer")}
        </button>
      )}
    </div>
  );
}
