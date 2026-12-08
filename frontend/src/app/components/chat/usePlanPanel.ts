// プランの表示まわりの状態：右のパネル（パソコン）の開閉、案の一覧・選択・比較、「このプランを登録」。
import { useState } from "react";

import type { PlanPayload } from "../../lib/plan";
import type { SaveResult } from "../../lib/savedPlans";
import { useProposalList } from "../../lib/useProposalList";
import { useSavePlan } from "../../lib/useSavePlan";
import type { ChatSession } from "./useChatSession";

interface Options {
  session: ChatSession;
  plan: PlanPayload | null;
  onAuthError?: () => void;
  savePlan: (conversationId: number, snapshotId: number) => Promise<SaveResult>;
  overlayOpen: boolean;
  openOverlay: () => void;
}

export function usePlanPanel({ session, plan, onAuthError, savePlan, overlayOpen, openOverlay }: Options) {
  const { conversationId, mountedRef, setRefreshKey } = session;
  const [panelOpen, setPanelOpen] = useState(true);
  // 案の一覧の取得：失敗を黙って隠さず、1行と「もう一度」を出す（2026-11-06 B7）。
  const list = useProposalList(conversationId, plan?.snapshot_id, plan?.proposal_no, onAuthError);
  const { setComparing, selectedProposal, setSelectedProposal } = list;
  const displayedPlan = selectedProposal ?? plan;
  const historical = !!selectedProposal && selectedProposal.snapshot_id !== plan?.snapshot_id;
  const openProposal = (payload: PlanPayload) => {
    setComparing(false);
    setSelectedProposal(payload.snapshot_id === plan?.snapshot_id ? null : payload);
    setPanelOpen(true);
    if (!overlayOpen) openOverlay();
  };
  // 「このプランを登録」（§5.1。POST /plans/saved）。今のプランの snapshot の id は、サーバが送る plan はどれも持つ（M1）。
  const currentSnapshotId = displayedPlan?.snapshot_id ?? null;
  const save = useSavePlan(conversationId, currentSnapshotId, savePlan, onAuthError, mountedRef, setRefreshKey);

  return { ...list, panelOpen, setPanelOpen, displayedPlan, historical, openProposal, currentSnapshotId, ...save };
}

export type PlanPanelState = ReturnType<typeof usePlanPanel>;
