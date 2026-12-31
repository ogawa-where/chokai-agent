// プランの区画のうち、状態ごとの表示（プランの要約・メモ・プランなしの案内）。
import { useLang } from "../../lib/i18n";
import { keepHyphenated } from "../../lib/nowrap";
import { isNewProposal, type PlanAction, type PlanPayload, type Question } from "../../lib/plan";
import type { ChatMessage } from "../chatMessages";
import { ConditionSummary } from "../ConditionList";
import { ExperienceOptions } from "../ExperienceOptions";
import { InlineAnswer } from "../InlineAnswer";
import { QuestionCard } from "../QuestionCard";
import { PartErrorBoundary } from "../ErrorBoundary";
import { NoPlanDetails } from "../PlanItinerary";
import { PlanChips, PlanSummaryCard, type PlanControls } from "../PlanPanel";
import type { PlanPanelState } from "./usePlanPanel";
import type { PlanReveal } from "./usePlanReveal";

// プランができたときの要約カードと「プランを開く」、できなかったときのメモ。
export function PlanStatusBlock({
  plan,
  wide,
  messages,
  conversationId,
  controls,
  reveal,
  revealing,
  panel,
  onAction,
}: {
  plan: PlanPayload;
  wide: boolean;
  messages: ChatMessage[];
  conversationId: number | null;
  controls: PlanControls;
  reveal: PlanReveal;
  revealing: boolean;
  panel: PlanPanelState;
  onAction: (action: PlanAction, answer?: string) => void;
}): JSX.Element {
  const { t, lang } = useLang();
  return (
    <>
      {plan.status === "ok" ? (
        <>
          {(!wide || plan.proposal_no) &&
            isNewProposal(plan) &&
            !messages.some((m) => m.proposalPlan && m.proposalPlan.snapshot_id === plan.snapshot_id) && (
              <PartErrorBoundary resetKey={`${conversationId}:${plan.snapshot_id}`}>
                <PlanSummaryCard
                  animateRows={
                    reveal.revealRequest?.payload === plan && reveal.revealRequest.kind === "plan" && !revealing
                  }
                  plan={plan}
                  onOpen={() => panel.openProposal(plan)}
                  onAction={panel.historical ? undefined : onAction}
                  busy={controls.busy}
                />
              </PartErrorBoundary>
            )}
          {/* 案のカード（「プランを見る」）が出るプランでは、同じ意味の「プランを開く」は出さない */}
          {wide && !panel.panelOpen && !plan.proposal_no && (
            <button type="button" className="plan-action self-start" onClick={() => panel.setPanelOpen(true)}>
              {t("chat.open_plan")}
            </button>
          )}
        </>
      ) : (
        plan.status !== "no_plan" &&
        plan.status !== "need_experience" &&
        plan.status !== "need_question" &&
        (plan.notes?.length ?? 0) > 0 && (
          <p
            className="bubble-assistant"
            aria-live={reveal.revealRequest?.payload === plan ? "polite" : undefined}
            data-testid="chat-plan-notes"
          >
            {keepHyphenated((plan.notes ?? []).join(lang === "en" ? " " : "　"))}
          </p>
        )
      )}
    </>
  );
}

// プランを組めなかったときの返事と、条件・やり直しの案内。
export function NoPlanBlock({
  plan,
  messages,
  pending,
  historical,
  controls,
  busy,
  onAction,
}: {
  plan: PlanPayload;
  messages: ChatMessage[];
  pending: boolean;
  historical: boolean;
  controls: PlanControls;
  busy: boolean;
  onAction: (action: PlanAction, answer?: string) => void;
}): JSX.Element {
  return (
    <>
      {!pending &&
        plan.reply_message &&
        !messages.some((m) => m.role === "assistant" && m.text === plan.reply_message) && (
          <p className="bubble-assistant">{keepHyphenated(plan.reply_message)}</p>
        )}
      <NoPlanDetails plan={plan} />
      {!historical && <ConditionSummary plan={plan} disabled={controls.busy} onAction={onAction} />}
      {!historical && <PlanChips plan={plan} disabled={busy} onAction={onAction} />}
    </>
  );
}

// 体験を聞くときの質問文の吹き出しと選択肢。
export function NeedExperienceBlock({
  plan,
  messages,
  guidedVisible,
  busy,
  onAction,
  onFreeAnswer,
}: {
  plan: PlanPayload;
  messages: ChatMessage[];
  guidedVisible: boolean;
  busy: boolean;
  onAction: (action: PlanAction, answer?: string) => void;
  onFreeAnswer: () => void;
}): JSX.Element {
  return (
    <>
      {plan.status === "need_experience" &&
        plan.question &&
        !messages.some((m) => m.role === "assistant" && m.text === plan.question?.text) && (
          <p className="bubble-assistant" aria-live="polite">
            {keepHyphenated(plan.question.text)}
          </p>
        )}
      {guidedVisible && plan.status === "need_experience" && plan.question && (
        <ExperienceOptions question={plan.question} disabled={busy} onAction={onAction} onFreeAnswer={onFreeAnswer} />
      )}
    </>
  );
}

// 聞き返しの入力と質問カード。
export function GuidedQuestionBlock({
  plan,
  guidedVisible,
  cardQuestion,
  busy,
  onAction,
  onFreeAnswer,
}: {
  plan: PlanPayload;
  guidedVisible: boolean;
  cardQuestion: Question | null | undefined;
  busy: boolean;
  onAction: (action: PlanAction, answer?: string) => void;
  onFreeAnswer: () => void;
}): JSX.Element {
  return (
    <>
      {guidedVisible && <InlineAnswer plan={plan} disabled={busy} onAction={onAction} onFreeAnswer={onFreeAnswer} />}
      {guidedVisible && (plan.status === "ok" || plan.status === "need_question") && plan.question && (
        <QuestionCard
          question={cardQuestion ?? plan.question}
          disabled={busy}
          onAction={onAction}
          onFreeAnswer={onFreeAnswer}
        />
      )}
    </>
  );
}
