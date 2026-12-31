// /plan の返事とプランの札を「考えました」の段が畳まれるまで保留するための状態。
// 履歴はすぐ表示し、ライブの本文・カードだけを ToolTrace の確定通知まで保留する。
import { useEffect, useState } from "react";

import type { PlanAction, PlanPayload } from "../../lib/plan";
import type { RevealKind } from "../../lib/revealTiming";

export interface RevealRequest {
  text: string;
  payload: PlanPayload;
  kind: RevealKind;
  rowCount: number;
  /** /plan のボタンの操作（進行の文を操作に合わせる）。 */
  action?: PlanAction;
  id: string;
}

export function usePlanReveal(conversationId: number | null) {
  const [revealRequest, setRevealRequest] = useState<RevealRequest | null>(null);
  const [settledRows, setSettledRows] = useState<Set<number>>(new Set());
  const [settledPlan, setSettledPlan] = useState<Set<string>>(new Set());
  // 現在地の取得中（「いまの場所」を出発地にするとき）。
  const [locatingOrigin, setLocatingOrigin] = useState(false);

  useEffect(() => {
    setRevealRequest(null);
    setSettledRows(new Set());
    setSettledPlan(new Set());
  }, [conversationId]);

  return {
    revealRequest,
    setRevealRequest,
    settledRows,
    setSettledRows,
    settledPlan,
    setSettledPlan,
    locatingOrigin,
    setLocatingOrigin,
    /** 段の確定を待っている /plan の返事があるか（待つあいだは入力を止める）。 */
    waiting: Boolean(revealRequest && !settledPlan.has(revealRequest.id)),
    markRowSettled: (index: number) => setSettledRows((rows) => (rows.has(index) ? rows : new Set([...rows, index]))),
    markPlanSettled: (id: string) => setSettledPlan((ids) => (ids.has(id) ? ids : new Set([...ids, id]))),
  };
}

export type PlanReveal = ReturnType<typeof usePlanReveal>;
