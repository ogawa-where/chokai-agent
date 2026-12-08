// 1 ターンの送信と停止。状態は useTurnState、送信は useSubmitTurn、停止は useStopTurn にある。
import { useEffect } from "react";

import { useSubmitTurn } from "./useSubmitTurn";
import { useStopTurn } from "./useStopTurn";
import { useTurnState, type TurnDeps } from "./useTurnState";

type TurnOptions = Omit<TurnDeps, "turn">;

export function useChatTurn(options: TurnOptions) {
  const turn = useTurnState();
  // 画面を離れたら、進行中の送信を止めて以後の setState をやめさせる（mountedRef を見る処理が打ち切られる）。
  const { mountedRef } = options.session;
  useEffect(
    () => () => {
      mountedRef.current = false;
      turn.abortRef.current?.abort();
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 画面を離れるときだけ走らせる（ref は変わらない）
    [],
  );
  const deps: TurnDeps = { ...options, turn };
  const submit = useSubmitTurn(deps);
  const stop = useStopTurn(deps);
  return { ...turn, busy: turn.pending || options.blocked, submit, stop };
}
