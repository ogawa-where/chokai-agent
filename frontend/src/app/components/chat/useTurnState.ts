// 1 ターン（発話の送信から応答の確定まで）の状態と、送信・停止が共有する参照。
import { useRef, useState } from "react";

import type { DonePayload } from "../../lib/chat-stream";
import type { BeechStatus } from "../../lib/beech";
import type { PlanPayload } from "../../lib/plan";
import type { ToolTraceEntry } from "../../lib/toolTrace";
import type { ChatMessage } from "../chatMessages";
import type { ChatIo, ChatSession } from "./useChatSession";
import type { ChatAnchor } from "./useChatAnchor";
import type { Composer } from "./useComposer";
import type { PlanReveal } from "./usePlanReveal";
import type { Typewriter } from "./useTypewriter";
import type { UsePlan } from "../../lib/usePlan";

/** 進行中のターン。停止の読み直しと、重複送信（409）の判定が見る。 */
export interface TurnRecord {
  text: string;
  clientTurnId: string;
  user: ChatMessage;
  conversationId: number | null;
  messageId: number | null;
  serverDone: boolean;
}

export function useTurnState() {
  const [pending, setPending] = useState(false);
  // 再送中か（進行中の行の key を失敗した応答と分ける）。
  const [retrying, setRetrying] = useState(false);
  const [thinkingStatus, setThinkingStatus] = useState<BeechStatus>("thinking");
  const [liveThought, setLiveThought] = useState<Pick<DonePayload, "thought" | "elapsed_ms">>({});
  const [queuePosition, setQueuePosition] = useState<number | null>(null);
  const [toolTrace, setToolTrace] = useState<ToolTraceEntry[]>([]);
  // 進行中のターンで plan イベントを受け取ったか（要約カードを応答の下に出す）。
  const [planThisTurn, setPlanThisTurn] = useState(false);
  const [forceTrace, setForceTrace] = useState(false);
  // 止めたあと、再照合で履歴に発話が残っていたときの 1 行。
  const [cancelNote, setCancelNote] = useState(false);
  const planThisTurnRef = useRef(false);
  const receivedPlanRef = useRef<PlanPayload | undefined>(undefined);
  const turnRef = useRef<TurnRecord | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const answerRef = useRef("");
  // answer_replace で届いた本文（届いたら以後の token は捨てる）。
  const replacedRef = useRef<string | null>(null);
  const revisedNoteRef = useRef(true);
  const toolTraceRef = useRef<ToolTraceEntry[]>([]);

  return {
    pending,
    setPending,
    retrying,
    setRetrying,
    thinkingStatus,
    setThinkingStatus,
    liveThought,
    setLiveThought,
    queuePosition,
    setQueuePosition,
    toolTrace,
    setToolTrace,
    planThisTurn,
    setPlanThisTurn,
    forceTrace,
    setForceTrace,
    cancelNote,
    setCancelNote,
    planThisTurnRef,
    receivedPlanRef,
    turnRef,
    abortRef,
    answerRef,
    replacedRef,
    revisedNoteRef,
    toolTraceRef,
    /** 進行中のターンの plan イベントの旗を下ろす（会話の切り替え）。 */
    clearPlanThisTurn() {
      planThisTurnRef.current = false;
      setPlanThisTurn(false);
    },
  };
}

export type TurnState = ReturnType<typeof useTurnState>;

/** 送信・停止が受け取る他の hook の束。 */
export interface TurnDeps {
  turn: TurnState;
  typewriter: Typewriter;
  session: ChatSession;
  planner: UsePlan;
  anchor: ChatAnchor;
  composer: Composer;
  reveal: PlanReveal;
  io: ChatIo;
  /** /plan の処理中・現在地の取得中・返事の保留など、/chat 以外で入力を止めている理由。 */
  blocked: boolean;
  openPanel: () => void;
  setFreeAnswer: (value: boolean) => void;
  bumpModelRefresh: () => void;
}
