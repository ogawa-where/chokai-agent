import { useCallback, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { AuthError } from "./auth";
import type { SaveResult } from "./savedPlans";

// PlanPanel の SaveState と同じ形（lib から components を import しないため、ここに置く。型検査で一致を確かめる）。
type SaveState = "idle" | "saving" | "saved" | "duplicate" | "error";

/**
 * 「このプランを登録」（POST /plans/saved）。登録の状態はどの snapshot のものかと組で持ち、
 * 今の snapshot のものだけ出す。応答が届く前にプランが変わったら、古い結果（「登録しました」）は
 * 新しいプランに出さない。
 */
export function useSavePlan(
  conversationId: number | null,
  currentSnapshotId: number | null,
  savePlan: (conversationId: number, snapshotId: number) => Promise<SaveResult>,
  onAuthError: (() => void) | undefined,
  mountedRef: { readonly current: boolean },
  setRefreshKey: Dispatch<SetStateAction<number>>,
) {
  const [save, setSave] = useState<{ snapshotId: number | null; state: SaveState }>({
    snapshotId: null,
    state: "idle",
  });
  const saveState: SaveState = save.snapshotId === currentSnapshotId ? save.state : "idle";
  // 送信中の snapshot の id。同じフレームの2回押しで2回 POST しない。
  const savingRef = useRef<number | null>(null);
  const handleSave = useCallback(() => {
    // 押した時点の id を掴む（応答はこの id の結果として扱う）。
    const snapshotId = currentSnapshotId;
    if (conversationId === null || snapshotId === null) return;
    if (savingRef.current === snapshotId) return;
    savingRef.current = snapshotId;
    setSave({ snapshotId, state: "saving" });
    const settle = (state: SaveState) => {
      if (savingRef.current === snapshotId) savingRef.current = null;
      if (!mountedRef.current) return;
      // 別の snapshot の表示になっていたら何もしない（saveState がその snapshot の分だけ出す）。
      setSave((cur) => (cur.snapshotId === snapshotId ? { snapshotId, state } : cur));
    };
    savePlan(conversationId, snapshotId).then(
      (r) => {
        settle(r.duplicate ? "duplicate" : "saved");
        if (mountedRef.current) setRefreshKey((k) => k + 1);
      },
      (e: unknown) => {
        if (e instanceof AuthError) {
          if (savingRef.current === snapshotId) savingRef.current = null;
          if (mountedRef.current) onAuthError?.();
        } else settle("error");
      },
    );
  }, [conversationId, currentSnapshotId, savePlan, onAuthError, mountedRef, setRefreshKey]);
  // 登録したプランを削除したとき、消したものが登録の状態を持つ snapshot（snapshotId）なら最初に戻す（「登録済みです」を残さない）。
  // 別のプランを消したときは触らない。消したものの snapshot が分からない（null）ときは戻す
  const reset = useCallback((snapshotId: number | null = null) => {
    if (snapshotId === null || savingRef.current === snapshotId) savingRef.current = null;
    setSave((cur) =>
      snapshotId === null || cur.snapshotId === snapshotId ? { snapshotId: null, state: "idle" } : cur,
    );
  }, []);
  return { saveState, handleSave, reset };
}
