import { parseCards, parseHighlights, type AnswerCard } from "../lib/chat-stream";
import type { Citation, FinishReason, Highlight } from "../lib/chat-stream";
import { isPlanNote, type ConversationDetail } from "../lib/conversations";
import type { PlanPayload } from "../lib/plan";
import { t } from "../lib/i18n";
import { planTraceEntries, type ToolTraceEntry } from "../lib/toolTrace";

export interface ChatMessage {
  proposalPlan?: PlanPayload;
  role: "user" | "assistant";
  text: string;
  /** そのターンのツール実行トレース（表示専用。LLM へは送らない）。 */
  toolTrace?: ToolTraceEntry[];
  revealId?: string;
  replayThought?: boolean;
  highlights?: Highlight[];
  /** 答えの下のカード（天気・場所）。done と保存された meta の cards。 */
  cards?: AnswerCard[];
  thought?: string | null;
  elapsed_ms?: number | null;
  /** done.citations。データとして保持し、画面には表示しない。 */
  citations?: Citation[];
  finishReason?: FinishReason;
  /** 通信・サーバ側の失敗を会話の中に置いたバブル（表示専用。サーバには残らない）。 */
  failed?: boolean;
  /**
   * /plan の操作の「（プランを更新しました：…）」の1行（role は user・meta.kind plan_note）。
   * 画面には表示せず、プランを移動するアンカーとして保持する。会話への保存はサーバが行う。
   */
  note?: boolean;
  /** 復元した「返事のない発話」のサーバ上の message id。再送の前にこの発話を取り消して、同じ文が 2 つ並ばないようにする。 */
  serverId?: number;
  /** 生成中（別タブ・送信直後の再読み込み）の「返答を作っています」の行。会話を読み直して返事が来たら置き換わる。 */
  working?: boolean;
  /** 止めて途中までの返答を画面に残した（サーバは発話ごと消すので、再読み込みでは残らない）。 */
  stopped?: boolean;
  /** このターンで plan イベントを受け取った（聞き返しの表示判定に使う）。 */
  hasPlan?: boolean;
  /** サーバが answer_replace で本文を直した（トレースに記録）。 */
}

/** 保存された会話を画面のメッセージ列に戻す。
 * 取り消された assistant の発話も通常の返答として戻す（保存済みのプランの位置も含む）。 */
export function restoredMessages(
  detail: ConversationDetail,
  { offerResend = false }: { offerResend?: boolean } = {},
): ChatMessage[] {
  const replied = new Set(
    (detail.messages ?? [])
      .filter((m) => m.role === "assistant")
      .map((m) => (m.meta?.plan_payload as PlanPayload | undefined)?.snapshot_id)
      .filter(Boolean),
  );
  const restored: ChatMessage[] = (detail.messages ?? []).map((m) =>
    isPlanNote(m)
      ? typeof m.meta.answer === "string"
        ? {
            role: "user",
            text: m.meta.answer,
            hasPlan: true,
            proposalPlan: replied.has((m.meta.plan_payload as PlanPayload | undefined)?.snapshot_id)
              ? undefined
              : (m.meta.plan_payload as PlanPayload | undefined),
          }
        : {
            role: "user",
            text: m.content,
            note: true,
            proposalPlan: replied.has((m.meta.plan_payload as PlanPayload | undefined)?.snapshot_id)
              ? undefined
              : (m.meta.plan_payload as PlanPayload | undefined),
          }
      : {
          role: m.role,
          text: m.content,
          proposalPlan: m.meta?.plan_payload as PlanPayload | undefined,
          toolTrace: planTraceEntries(m.meta?.trace),
          highlights: parseHighlights(m.meta?.highlights),
          cards: parseCards(m.meta?.cards),
          thought: typeof m.meta?.thought === "string" ? m.meta.thought : undefined,
          elapsed_ms: typeof m.meta?.elapsed_ms === "number" ? m.meta.elapsed_ms : undefined,
          hasPlan: m.meta?.plan === true || m.meta?.kind === "plan_reply" || m.meta?.kind === "plan_question",
        },
  );
  const last = (detail.messages ?? []).at(-1);
  // 失敗した応答は画面だけの表示でサーバに残らない。再読み込みで返事のない自分の発話が末尾に残ったら、
  // 再送の導線を戻す（理由は分からないので中立の文。生成中かどうかを知る手段は無く、生成中なら再送は chat_busy で案内される）。
  if (offerResend && last && last.role === "user" && !isPlanNote(last)) {
    const index = restored.length - 1;
    // 生成中なら失敗ではない。再送（cancel）は生成中の発話を消してしまうので出さず、返事を待つ
    if (detail.generating) return [...restored, { role: "assistant", text: t("chat.working"), working: true }];
    return [
      ...restored.slice(0, index),
      { ...restored[index]!, failed: true, serverId: last.id },
      { role: "assistant", text: t("err.stream_failed"), failed: true },
    ];
  }
  return restored;
}
