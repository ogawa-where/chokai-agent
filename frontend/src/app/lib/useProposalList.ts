import { useEffect, useRef, useState } from "react";
import { AuthError } from "./auth";
import { getProposals, type Proposal } from "./conversations";
import type { PlanPayload } from "./plan";

/**
 * 案の一覧の取得と、案の選択・比較の状態。会話かプランの案が変わったら選択を外して取り直す。
 * 失敗を黙って隠さず、1行と「もう一度」を出す。
 */
export function useProposalList(
  conversationId: number | null,
  snapshotId: number | null | undefined,
  proposalNo: number | null | undefined,
  onAuthError?: () => void,
) {
  // onAuthError は親が毎回作り直すことがある。依存に入れると取り直しになるので、最新のものを ref から呼ぶ
  const onAuthErrorRef = useRef(onAuthError);
  onAuthErrorRef.current = onAuthError;
  const [comparing, setComparing] = useState(false);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [proposalsState, setProposalsState] = useState<"loading" | "ready" | "error">("loading");
  const [proposalsRetry, setProposalsRetry] = useState(0);
  const [selectedProposal, setSelectedProposal] = useState<PlanPayload | null>(null);
  useEffect(() => {
    let active = true;
    setSelectedProposal(null);
    setComparing(false);
    setProposals([]);
    setProposalsState("loading");
    if (conversationId !== null && proposalNo)
      getProposals(conversationId)
        .then((rows) => {
          if (active) {
            setProposals(rows);
            setProposalsState("ready");
          }
        })
        .catch((e) => {
          if (!active) return;
          if (e instanceof AuthError) onAuthErrorRef.current?.();
          else setProposalsState("error");
        });
    return () => {
      active = false;
    };
  }, [conversationId, snapshotId, proposalNo, proposalsRetry]);
  return {
    comparing,
    setComparing,
    proposals,
    setProposals,
    proposalsState,
    setProposalsRetry,
    selectedProposal,
    setSelectedProposal,
  };
}
