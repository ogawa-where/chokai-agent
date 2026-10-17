// 今のプラン（21編 §6.6・§7.2）。
//
// プランの状態はサーバが会話のスナップショットとして持つ（spec
// docs/superpowers/specs/2026-10-17-field-experiment-design.md §4）。操作（チップ・外す・
// 固定・前提の変更）は会話の id を添えて POST /plan へ送り、返ってきたプランを出す。
// 「元に戻す」は計画3でサーバの操作（action undo）として戻すので、この計画では出さない
// （canUndo は常に false）。
import { useCallback, useRef, useState } from "react";

import { ApiError } from "./api";
import { AuthError } from "./auth";
import { postPlan, type PlanAction, type PlanPayload } from "./plan";

export type PostPlanFn = (
  conversationId: number,
  action: PlanAction | null,
) => Promise<PlanPayload>;

export interface UsePlan {
  plan: PlanPayload | null;
  busy: boolean;
  error: string | null;
  canUndo: boolean;
  /** /chat の `plan` イベント（または復元した会話）のプランを受け取る。 */
  receive: (payload: PlanPayload) => void;
  /**
   * 操作を /plan へ送る。成功したら変化の1行（会話に出す文。無ければ空文字）を返し、失敗なら null。
   * 401（AuthError）だけは null にせず投げ直す（呼び出し側がログインへ戻す。計画2 Task 4）。
   */
  apply: (action: PlanAction) => Promise<string | null>;
  /** 計画3まで何もしない（canUndo が false なのでボタンも出ない）。 */
  undo: () => Promise<string | null>;
}

const NO_CONVERSATION = "プランを更新できませんでした。会話が見つかりません。";

export function usePlan(
  conversationId: number | null,
  post: PostPlanFn = postPlan,
): UsePlan {
  const [plan, setPlan] = useState<PlanPayload | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // 連打・古いクロージャ対策に、最新値を ref でも持つ。
  const busyRef = useRef(false);

  const receive = useCallback((payload: PlanPayload) => {
    setPlan(payload);
    setError(null);
  }, []);

  const apply = useCallback(
    async (action: PlanAction): Promise<string | null> => {
      if (busyRef.current) return null;
      const id = conversationId;
      if (id === null) {
        // プランは /chat の応答（＝会話がある）でしか出ないので、通常は来ない。
        setError(NO_CONVERSATION);
        return null;
      }
      busyRef.current = true;
      setBusy(true);
      setError(null);
      try {
        const next = await post(id, action);
        setPlan(next);
        return next.change_note ?? ""; // 成功。変化の文が無ければ空文字（null は失敗）
      } catch (e) {
        if (e instanceof AuthError) throw e; // 「更新できませんでした」は出さない
        setError(
          e instanceof ApiError || e instanceof Error
            ? `プランを更新できませんでした。${e.message}`
            : "プランを更新できませんでした。",
        );
        return null;
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [conversationId, post],
  );

  const undo = useCallback(() => Promise.resolve(null), []);

  return { plan, busy, error, canUndo: false, receive, apply, undo };
}
