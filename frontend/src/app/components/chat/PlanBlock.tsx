// 会話の中のプランの区画：考えた過程・待ち表示・プランの要約カード・聞き返し・質問カード・修正の候補。
import type { RefObject } from "react";

import { CHAT_ANCHOR_TOP_OFFSET } from "../../lib/chat-layout";
import { useLang } from "../../lib/i18n";
import { keepHyphenated } from "../../lib/nowrap";
import { isNewProposal, type PlanAction, type PlanPayload } from "../../lib/plan";
import { planTraceEntries } from "../../lib/toolTrace";
import type { UsePlan } from "../../lib/usePlan";
import type { ChatMessage } from "../chatMessages";
import { ConditionSummary } from "../ConditionList";
import { PartErrorBoundary } from "../ErrorBoundary";
import { ExperienceOptions } from "../ExperienceOptions";
import { InlineAnswer } from "../InlineAnswer";
import { NoPlanDetails } from "../PlanItinerary";
import { NewConversationSuggest, PlanChips, PlanSummaryCard, type PlanControls } from "../PlanPanel";
import { QuestionCard } from "../QuestionCard";
import { ToolTrace } from "../ToolTrace";
import type { PlanPanelState } from "./usePlanPanel";
import type { PlanReveal } from "./usePlanReveal";
import type { PlanView } from "./usePlanView";

interface Props {
  plan: PlanPayload;
  controls: PlanControls;
  view: PlanView;
  reveal: PlanReveal;
  panel: PlanPanelState;
  planner: UsePlan;
  messages: ChatMessage[];
  conversationId: number | null;
  /** /chat の応答の生成中。 */
  pending: boolean;
  /** 入力を止めている理由があるか（送信中・/plan の処理中・返事の保留）。 */
  busy: boolean;
  wide: boolean;
  overlayOpen: boolean;
  /** /plan の組み直しが長引いているときの 1 行。 */
  showRebuilding: boolean;
  composerInset: number;
  planBlockRef: RefObject<HTMLDivElement>;
  onAction: (action: PlanAction, answer?: string) => void;
  onFreeAnswer: () => void;
}

export function PlanBlock({
  plan,
  controls,
  view,
  reveal,
  panel,
  planner,
  messages,
  conversationId,
  pending,
  busy,
  wide,
  overlayOpen,
  showRebuilding,
  composerInset,
  planBlockRef,
  onAction,
  onFreeAnswer,
}: Props) {
  const { t, lang } = useLang();
  const { revealing, chatTraceWaiting, guidedVisible, cardQuestion, showPanel } = view;
  const { revealRequest, locatingOrigin } = reveal;
  const { historical, panelOpen, setPanelOpen, openProposal } = panel;
  const hasReplyFor = (matches: (m: ChatMessage) => boolean) =>
    messages.some((m) => m.role === "assistant" && (m.toolTrace?.length || m.thought) && matches(m));
  return (
    <div
      ref={planBlockRef}
      className="flex flex-col gap-3"
      data-testid="chat-plan-block"
      style={{ scrollMarginTop: `${CHAT_ANCHOR_TOP_OFFSET}px`, scrollMarginBottom: `${composerInset + 56}px` }}
    >
      {revealRequest && !hasReplyFor((m) => m.revealId === revealRequest.id) && (
        <ToolTrace
          key={revealRequest.id}
          entries={planTraceEntries(revealRequest.payload.trace, revealRequest.action)}
          thought={plan.thought}
          elapsed_ms={plan.elapsed_ms}
          collapsed
          replay
          onSettled={() => reveal.markPlanSettled(revealRequest.id)}
        />
      )}
      {!revealing && !chatTraceWaiting && (
        <div className="contents">
          {!revealRequest &&
            !hasReplyFor(
              (m) => m.text === plan.question?.text || m.text === plan.reply_message || m.text === plan.notes?.[0],
            ) && (
              <ToolTrace
                entries={planTraceEntries(plan.trace)}
                thought={plan.thought}
                elapsed_ms={plan.elapsed_ms}
                collapsed
              />
            )}
          {/* 待たせるときは、チップが薄くなるだけでは分からない。 */}
          {planner.queuePosition != null && !pending && (
            <ToolTrace entries={[]} queuePosition={planner.queuePosition} />
          )}
          {showRebuilding && !pending && planner.queuePosition == null && (
            <p role="status" className="chat-progress" data-testid="chat-plan-busy">
              {t("chat.rebuilding")}
            </p>
          )}
          {plan.status === "ok" ? (
            <>
              {(!wide || plan.proposal_no) &&
                isNewProposal(plan) &&
                !messages.some((m) => m.proposalPlan && m.proposalPlan.snapshot_id === plan.snapshot_id) && (
                  <PartErrorBoundary resetKey={`${conversationId}:${plan.snapshot_id}`}>
                    <PlanSummaryCard
                      animateRows={revealRequest?.payload === plan && revealRequest.kind === "plan" && !revealing}
                      plan={plan}
                      onOpen={() => openProposal(plan)}
                      onAction={historical ? undefined : onAction}
                      busy={controls.busy}
                    />
                  </PartErrorBoundary>
                )}
              {/* 案のカード（「プランを見る」）が出るプランでは、同じ意味の「プランを開く」は出さない */}
              {wide && !panelOpen && !plan.proposal_no && (
                <button type="button" className="plan-action self-start" onClick={() => setPanelOpen(true)}>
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
                aria-live={revealRequest?.payload === plan ? "polite" : undefined}
                data-testid="chat-plan-notes"
              >
                {keepHyphenated((plan.notes ?? []).join(lang === "en" ? " " : "　"))}
              </p>
            )
          )}
          {plan.status === "no_plan" && (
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
          )}
          {plan.status === "need_experience" &&
            plan.question &&
            !messages.some((m) => m.role === "assistant" && m.text === plan.question?.text) && (
              <p className="bubble-assistant" aria-live="polite">
                {keepHyphenated(plan.question.text)}
              </p>
            )}
          {guidedVisible && plan.status === "need_experience" && plan.question && (
            <ExperienceOptions
              question={plan.question}
              disabled={busy}
              onAction={onAction}
              onFreeAnswer={onFreeAnswer}
            />
          )}
          {locatingOrigin && (
            <p role="status" className="text-sm text-muted-foreground">
              {t("route.locating")}
            </p>
          )}
          {guidedVisible && (
            <InlineAnswer plan={plan} disabled={busy} onAction={onAction} onFreeAnswer={onFreeAnswer} />
          )}
          {guidedVisible && (plan.status === "ok" || plan.status === "need_question") && plan.question && (
            <QuestionCard
              question={cardQuestion ?? plan.question}
              disabled={busy}
              onAction={onAction}
              onFreeAnswer={onFreeAnswer}
            />
          )}
          {!historical && !showPanel && <NewConversationSuggest controls={controls} />}
          {planner.error && !showPanel && !overlayOpen && (
            <p role="alert" className="text-destructive" style={{ fontSize: "0.875rem" }}>
              {planner.error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
