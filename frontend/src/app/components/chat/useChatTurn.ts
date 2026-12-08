// 1 ターンの送信と停止。状態は useTurnState、送信は useSubmitTurn、停止は useStopTurn にある。
import { useSubmitTurn } from "./useSubmitTurn";
import { useStopTurn } from "./useStopTurn";
import { useTurnState, type TurnDeps } from "./useTurnState";

type TurnOptions = Omit<TurnDeps, "turn">;

export function useChatTurn(options: TurnOptions) {
  const turn = useTurnState();
  const deps: TurnDeps = { ...options, turn };
  const submit = useSubmitTurn(deps);
  const stop = useStopTurn(deps);
  return { ...turn, busy: turn.pending || options.blocked, submit, stop };
}
