// 今のプラン（21編 §6.6・§7.2）。
//
// プランの状態はサーバが会話のスナップショットとして持つ（spec
// docs/superpowers/specs/2026-10-17-field-experiment-design.md §4）。操作（チップ・外す・
// 固定・前提の変更）は会話の id を添えて POST /plan へ送り、返ってきたプランを出す。
// 「元に戻す」もサーバの操作（action undo）：会話の1つ前の snapshot から組み直す（計画3 Task 1・
// spec §4.3）。戻せるかどうかはサーバが plan.can_undo で返す。
import { useCallback, useRef, useState } from "react";

import { ApiError } from "./api";
import { AuthError } from "./auth";
import { t } from "./i18n";
import { postPlan, type PlanAction, type PlanPayload } from "./plan";

export type PostPlanFn = (
  conversationId: number,
  action: PlanAction | null,
  answer?: string,
  via?: "suggestion",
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
  apply: (action: PlanAction, answer?: string, onMessages?: (payload: PlanPayload) => void, via?: "suggestion") => Promise<string | null>;
  /** 1つ前のプランに戻す（/plan に kind "undo"）。戻り値・失敗の扱いは apply と同じ。 */
  undo: () => Promise<string | null>;
  /** 表示中のプランを消す（新しい会話に切り替えたとき）。 */
  clear: () => void;
}


const defaultPost: PostPlanFn = (id, action, answer, via) => postPlan(id, action, undefined, answer, via);

export function usePlan(
  conversationId: number | null,
  post: PostPlanFn = defaultPost,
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
    async (action: PlanAction, answer?: string, onMessages?: (payload: PlanPayload) => void, via?: "suggestion"): Promise<string | null> => {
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
      try {
        const next = await (via ? post(id, action, answer, via) : answer === undefined ? post(id, action) : post(id, action, answer));
        onMessages?.(next);
        setPlan(next);
        return next.change_note ?? ""; // 成功。変化の文が無ければ空文字（null は失敗）
      } catch (e) {
        if (e instanceof AuthError) throw e; // 「更新できませんでした」は出さない
        setError(
          e instanceof ApiError || e instanceof Error
            ? t("err.plan_update_detail", { detail: e.message })
            : t("err.plan_update"),
        );
        return null;
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [conversationId, post],
  );

  const undo = useCallback(() => apply({ kind: "undo" }), [apply]);

  const clear = useCallback(() => {
    setPlan(null);
    setError(null);
  }, []);

  return { plan, busy, error, canUndo: plan?.can_undo ?? false, receive, apply, undo, clear };
}
