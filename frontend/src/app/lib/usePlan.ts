// 今のプランと「元に戻す」の履歴（21編 §6.6・§7.2）。
//
// サーバは状態を持たないので、PlanState はここで持つ。操作（チップ・外す・固定・
// 前提の変更）は POST /plan へ送り、送る前の状態を元に戻す用に積む。
// 元に戻すは「1つ前の状態を recompute で送り直す」だけ（エンジンは決定的なので
// 同じプランに戻る。天気が変わっていればそのことが変化の1行に出る）。
import { useCallback, useRef, useState } from "react";

import { ApiError } from "./api";
import { postPlan, type PlanAction, type PlanPayload, type PlanState } from "./plan";

export type PostPlanFn = (
  state: PlanState | null,
  action: PlanAction | null,
) => Promise<PlanPayload>;

/** 元に戻せる回数（PlanState.history と同じ20件）。 */
export const UNDO_LIMIT = 20;

const UNDO_NOTE = "1つ前のプランに戻しました";
const WEATHER_NOTE = "天気の情報が更新されました";

export interface UsePlan {
  plan: PlanPayload | null;
  busy: boolean;
  error: string | null;
  canUndo: boolean;
  /** /chat の `plan` イベントで届いたプランを受け取る。 */
  receive: (payload: PlanPayload) => void;
  /** 操作を /plan へ送る。成功したら変化の1行（会話に残す文）を返し、失敗なら null。 */
  apply: (action: PlanAction) => Promise<string | null>;
  /** 1つ前の状態に戻す。成功したら変化の1行を返す。 */
  undo: () => Promise<string | null>;
}

export function usePlan(post: PostPlanFn = postPlan): UsePlan {
  const [plan, setPlan] = useState<PlanPayload | null>(null);
  const [undoStack, setUndoStack] = useState<PlanState[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // 連打・古いクロージャ対策に、最新値を ref でも持つ。
  const planRef = useRef<PlanPayload | null>(null);
  const stackRef = useRef<PlanState[]>([]);
  const busyRef = useRef(false);

  const commit = (next: PlanPayload, stack: PlanState[]) => {
    planRef.current = next;
    stackRef.current = stack;
    setPlan(next);
    setUndoStack(stack);
  };

  const pushed = (state: PlanState | undefined): PlanState[] =>
    state ? [...stackRef.current, state].slice(-UNDO_LIMIT) : stackRef.current;

  const receive = useCallback((payload: PlanPayload) => {
    commit(payload, pushed(planRef.current?.plan_state));
    setError(null);
  }, []);

  const run = async (
    state: PlanState | null,
    action: PlanAction,
    nextStack: PlanState[],
    note: (p: PlanPayload) => string | null,
  ): Promise<string | null> => {
    if (busyRef.current) return null;
    busyRef.current = true;
    setBusy(true);
    setError(null);
    try {
      const next = await post(state, action);
      const text = note(next);
      commit({ ...next, change_note: text }, nextStack);
      return text;
    } catch (e) {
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
  };

  const apply = useCallback(
    (action: PlanAction) => {
      const current = planRef.current;
      return run(
        current?.plan_state ?? null,
        action,
        pushed(current?.plan_state),
        (p) => p.change_note ?? null,
      );
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 最新値は ref で読む
    [post],
  );

  const undo = useCallback(
    () => {
      const stack = stackRef.current;
      const prev = stack[stack.length - 1];
      if (!prev) return Promise.resolve(null);
      return run(prev, { kind: "recompute" }, stack.slice(0, -1), (p) =>
        // 戻した状態と同じ計算でも、天気が変わっていればそう書く（§6.6）。
        p.change_note?.includes(WEATHER_NOTE)
          ? `${UNDO_NOTE}。${WEATHER_NOTE}`
          : UNDO_NOTE,
      );
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 最新値は ref で読む
    [post],
  );

  return {
    plan,
    busy,
    error,
    canUndo: undoStack.length > 0,
    receive,
    apply,
    undo,
  };
}
