// 「どれを入れますか？」の問いに出す、体験の候補ボタン（写真つき）
import { ValuesQuestion } from "./ValuesQuestion";
import { keepHyphenated } from "../lib/nowrap";
import { useLang } from "../lib/i18n";
import { activityImage, useImageManifest } from "../lib/images";
import type { PlanAction, Question } from "../lib/plan";

export function ExperienceOptions({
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
  useImageManifest();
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
  const experience = question.kind === "experience";
  return (
    <div className="forest-answer py-3" data-testid="experience-options">
      <div
        role="group"
        aria-label={question.text || t(experience ? "experience.options" : "interest.options")}
        className={experience ? "experience-list" : "flex flex-wrap gap-2"}
      >
        {question.options.map((option, index) => {
          const omakase =
            option.action.kind === "chip" &&
            (option.action.chip_id === "omakase" || option.action.chip_id === "experience_more");
          const image = experience && !omakase ? activityImage(option.activity_id, option.label) : null;
          return (
            <button
              key={index}
              type="button"
              disabled={disabled}
              className={experience && !omakase ? "experience-card" : "plan-chip question-option experience-pill"}
              onClick={() => onAction(option.action, option.answer ?? option.label)}
            >
              {image && (
                <span className="experience-image">
                  <img src={image.url} alt="" loading="lazy" />
                </span>
              )}
              {experience && !omakase ? (
                <span className="experience-copy">
                  <span className="experience-heading">
                    <strong>{keepHyphenated(option.label)}</strong>
                    {option.area && <span className="experience-area text-muted-foreground">{option.area}</span>}
                  </span>
                  {(option.reason || option.detail) && (
                    <span className="experience-detail">{option.reason || option.detail}</span>
                  )}
                  {option.duration && (
                    <span className="text-muted-foreground">{t("experience.duration", { d: option.duration })}</span>
                  )}
                </span>
              ) : (
                option.label
              )}
            </button>
          );
        })}
        {question.kind !== "edit" && question.kind !== "experience" && question.free_text && (
          <button type="button" className="plan-chip question-option" disabled={disabled} onClick={onFreeAnswer}>
            {t("chat.free_answer")}
          </button>
        )}
      </div>
    </div>
  );
}
