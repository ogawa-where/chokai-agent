// 会話の吹き出しの列：発話・応答（考えた過程つき）・答えの下のカード・プランの札・プランの区画。
// 進行中のターンは、末尾に応答の行（streamingText）を 1 つ足して同じ描き方で出す。
import type { ReactNode, RefObject } from "react";

import { CHAT_ANCHOR_TOP_OFFSET } from "../../lib/chat-layout";
import { useLang } from "../../lib/i18n";
import { keepHyphenated } from "../../lib/nowrap";
import type { PlanAction, PlanPayload } from "../../lib/plan";
import { AnswerCards } from "../AnswerCards";
import { AssistantAnswer } from "../AssistantAnswer";
import type { ChatMessage } from "../chatMessages";
import { PartErrorBoundary } from "../ErrorBoundary";
import { PlanSummaryCard, type PlanControls } from "../PlanPanel";
import { ToolTrace } from "../ToolTrace";
import type { PlanPanelState } from "./usePlanPanel";
import type { PlanReveal } from "./usePlanReveal";
import type { PlanView } from "./usePlanView";
import type { TurnState } from "./useTurnState";

interface MessageListProps {
  messages: ChatMessage[];
  /** 進行中のターンの状態（考え中の行・待機人数・再送中）。 */
  turn: TurnState;
  streamingText: string | null;
  reveal: PlanReveal;
  view: PlanView;
  panel: PlanPanelState;
  plan: PlanPayload | null;
  controls: PlanControls | null;
  conversationId: number | null;
  busy: boolean;
  latestUserRef: RefObject<HTMLDivElement>;
  /** プランの区画（plan が無ければ null）。 */
  planBlock: ReactNode;
  onAction: (action: PlanAction, answer?: string) => void;
  onResend: (message: ChatMessage) => void;
  /** 考えた過程の段が畳まれた（その行の本文を出してよい）。 */
  onRowSettled: (index: number, message: ChatMessage) => void;
}

/** 吹き出しを出さない行（段の確定待ち・聞き返しで本文が残らない行）と、プランの更新記録の目に見えない目印。 */
function bubbleKind(p: MessageListProps, m: ChatMessage, i: number): "none" | "anchor" | "bubble" {
  const { messages, turn, streamingText, reveal, view } = p;
  const { settledRows, settledPlan, revealRequest } = reveal;
  const { planAnchor, withoutAsk, revealing } = view;
  if (
    m.role === "assistant" &&
    (m.revealId ? !settledPlan.has(m.revealId) : (i === messages.length || m.replayThought) && !settledRows.has(i))
  )
    return "none";
  if (i === messages.length && (streamingText === null || (turn.planThisTurn && withoutAsk(m.text) === "")))
    return "none";
  if (revealing && i === planAnchor && m.role === "assistant" && m.text === revealRequest?.text) return "none";
  if (i === planAnchor && m.role === "assistant" && withoutAsk(m.text) === "") return "none";
  return m.note ? "anchor" : "bubble";
}

function Bubble({ p, m, i }: { p: MessageListProps; m: ChatMessage; i: number }) {
  const { t } = useLang();
  const { messages, turn, reveal, view, busy } = p;
  return (
    <div
      aria-live={m.role === "assistant" && m.text === reveal.revealRequest?.text ? "polite" : undefined}
      data-testid={i === messages.length ? "chat-streaming" : `chat-message-${m.role}`}
      className={m.role === "user" ? "bubble-user" : "bubble-assistant"}
      style={{
        fontSize: "1rem",
        lineHeight: 1.75,
        scrollMarginTop: `${CHAT_ANCHOR_TOP_OFFSET}px`,
      }}
    >
      {/* アシスタントのみ Markdown 描画。ユーザー発話はプレーンのまま
      ——本人の入力を勝手に解釈・装飾しない。 */}
      {m.role === "assistant" ? (
        <AssistantAnswer highlights={m.highlights?.map((h) => h.text)}>
          {i === view.planAnchor || (i === messages.length && turn.planThisTurn) ? view.withoutAsk(m.text) : m.text}
        </AssistantAnswer>
      ) : (
        <>
          {keepHyphenated(m.text)}
          {m.failed && (
            <button
              type="button"
              disabled={busy}
              className="mt-1 block min-h-11 min-w-11 text-sm underline disabled:opacity-50"
              onClick={() => p.onResend(m)}
            >
              {t("chat.resend")}
            </button>
          )}
        </>
      )}
    </div>
  );
}

function Row({ p, m, i }: { p: MessageListProps; m: ChatMessage; i: number }) {
  const { t } = useLang();
  const { messages, turn, streamingText, reveal, view, panel, plan, controls, busy } = p;
  const { settledRows, settledPlan } = reveal;
  const live = i === messages.length;
  const { toolTrace } = turn;
  const kind = bubbleKind(p, m, i);
  return (
    <div className="contents" ref={i === view.latestUser ? p.latestUserRef : undefined}>
      {/* 過去ターンのトレースも畳んだまま残す（事後に辿れて価値がある）。 */}
      {m.role === "assistant" && (live || (m.toolTrace?.length ?? 0) > 0 || !!m.thought || m.replayThought) && (
        <ToolTrace
          key={m.revealId}
          entries={i === messages.length ? toolTrace : (m.toolTrace ?? [])}
          queuePosition={live ? turn.queuePosition : null}
          answerStarted={live && streamingText !== null}
          status={live ? turn.thinkingStatus : undefined}
          thought={live ? turn.liveThought.thought : m.thought}
          elapsed_ms={live ? turn.liveThought.elapsed_ms : m.elapsed_ms}
          collapsed={!live}
          replay={m.replayThought}
          immediate={turn.forceTrace && (live || (!turn.pending && i === messages.length - 1 && !m.revealId))}
          onSettled={() => p.onRowSettled(i, m)}
        />
      )}
      {kind === "anchor" && (
        // 記録は state に残し、レイアウト上の余白も作らない。
        <div data-testid="chat-plan-anchor" aria-hidden="true" hidden style={{ height: 0 }} />
      )}
      {kind === "bubble" && <Bubble p={p} m={m} i={i} />}
      {m.stopped && (
        <p
          data-testid="chat-stopped-note"
          role="status"
          className="text-muted-foreground"
          style={{ fontSize: "0.875rem" }}
        >
          {t("chat.stopped_unsaved")}
        </p>
      )}
      {m.finishReason === "budget" && (
        <p data-testid="chat-budget-note" className="text-muted-foreground" style={{ fontSize: "0.875rem" }}>
          {t("chat.budget")}
        </p>
      )}
      {/* 答えの下のカード。プランが表示中（ok・最新の案）なら、入っていない体験に「プランに入れる」 */}
      {m.role === "assistant" &&
        i < messages.length &&
        !!m.cards?.length &&
        !(m.revealId ? !settledPlan.has(m.revealId) : m.replayThought && !settledRows.has(i)) && (
          <AnswerCards
            cards={m.cards}
            busy={busy}
            canAdd={(id) => !panel.historical && plan?.status === "ok" && !plan.slots.some((s) => s.activity_id === id)}
            onAdd={p.onAction}
          />
        )}
      {/* 案の札は当時の返答に残す。現在の条件・質問は最新のアンカーに置く。 */}
      {m.proposalPlan?.status === "ok" &&
        (m.proposalPlan.snapshot_id !== plan?.snapshot_id || (!view.revealing && !view.chatTraceWaiting)) && (
          <PlanSummaryCard
            plan={m.proposalPlan}
            onOpen={() => panel.openProposal(m.proposalPlan!)}
            {...(!panel.historical && m.proposalPlan.snapshot_id === plan?.snapshot_id && controls
              ? { onAction: p.onAction, busy: controls.busy }
              : {})}
          />
        )}
      {i === view.planAnchor && !(turn.pending && turn.planThisTurn) && p.planBlock}
    </div>
  );
}

export function MessageList(p: MessageListProps) {
  const { messages, turn, streamingText, conversationId } = p;
  const rows = turn.pending ? [...messages, { role: "assistant" as const, text: streamingText ?? "" }] : messages;
  return (
    <>
      {rows.map((m, i) => (
        // 再送中の進行中の行は key を分ける。失敗した応答と同じ位置に来るため、そのままだと失敗側の状態（経過秒）を引き継ぐ。
        <PartErrorBoundary
          key={turn.retrying && i === messages.length ? "retrying" : i}
          resetKey={`${conversationId}:${m.text.length}:${m.role}`}
        >
          <Row p={p} m={m} i={i} />
        </PartErrorBoundary>
      ))}
    </>
  );
}
