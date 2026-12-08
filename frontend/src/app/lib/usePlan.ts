// 今のプラン（21編 §6.6・§7.2）。
//
// プランの状態はサーバが会話のスナップショットとして持つ（spec
// docs/superpowers/specs/2026-10-17-field-experiment-design.md §4）。操作（チップ・外す・
// 固定・前提の変更）は会話の id を添えて POST /plan へ送り、返ってきたプランを出す。
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, DisplayError } from "./api";
import { AuthError } from "./auth";
import { t } from "./i18n";
import { postPlan, type PlanAction, type PlanPayload } from "./plan";

export type PostPlanFn = (
  conversationId: number,
  action: PlanAction | null,
  answer?: string,
) => Promise<PlanPayload>;

export interface UsePlan {
  queuePosition: number | null;
  cancel: () => void;
  plan: PlanPayload | null;
  busy: boolean;
  error: string | null;
  /** /chat の `plan` イベント（または復元した会話）のプランを受け取る。 */
  receive: (payload: PlanPayload) => void;
  /**
   * 操作を /plan へ送る。成功したら変化の1行（会話に出す文。無ければ空文字）を返し、失敗なら null。
   * 401（AuthError）だけは null にせず投げ直す（呼び出し側がログインへ戻す。計画2 Task 4）。
   */
  apply: (action: PlanAction, answer?: string, onMessages?: (payload: PlanPayload) => void) => Promise<string | null>;
  /** 表示中のプランを消す（新しい会話に切り替えたとき）。 */
  clear: () => void;
}


const defaultPost: PostPlanFn = (id, action, answer) => postPlan(id, action, undefined, answer);

export function usePlan(
  conversationId: number | null,
  post: PostPlanFn = defaultPost,
): UsePlan {
  const [queuePosition, setQueuePosition] = useState<number | null>(null);
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);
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
    async (action: PlanAction, answer?: string, onMessages?: (payload: PlanPayload) => void): Promise<string | null> => {
      if (busyRef.current) return null;
      const id = conversationId;
      if (id === null) {
        // プランは /chat の応答（＝会話がある）でしか出ないので、通常は来ない。
        setError(t("err.no_conversation"));
        return null;
      }
      busyRef.current = true;
      setBusy(true);
      setError(null);
      const controller = new AbortController();
      abort.current = controller;
      setQueuePosition(null);
      try {
        const next = await (post === defaultPost ? postPlan(id, action, controller.signal, answer, setQueuePosition) : (answer === undefined ? post(id, action) : post(id, action, answer)));
        if (controller.signal.aborted) return null;
        onMessages?.(next);
        setPlan(next);
        return next.change_note ?? ""; // 成功。変化の文が無ければ空文字（null は失敗）
      } catch (e) {
        if (controller.signal.aborted) return null;
        if (e instanceof AuthError) throw e; // 「更新できませんでした」は出さない
        setError(
          e instanceof ApiError || e instanceof DisplayError
            ? t("err.plan_update_detail", { detail: e.message })
            : t("err.plan_update"),
        );
        return null;
      } finally {
        abort.current = null;
        setQueuePosition(null);
        busyRef.current = false;
        setBusy(false);
      }
    },
    [conversationId, post],
  );

  const clear = useCallback(() => {
    abort.current?.abort();
    setPlan(null);
    setError(null);
  }, []);

  return { plan, busy, error, receive, apply, clear, queuePosition, cancel: () => abort.current?.abort() };
}
