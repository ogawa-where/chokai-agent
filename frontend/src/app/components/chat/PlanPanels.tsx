// プランの右パネル（パソコン）と全画面（スマホ）。どちらも同じ操作・案の切り替え・比較・登録を持つ。
import { AuthError } from "../../lib/auth";
import type { SaveResult } from "../../lib/savedPlans";
import { PartErrorBoundary } from "../ErrorBoundary";
import { PlanOverlay, PlanPanel, type PlanControls } from "../PlanPanel";
import { ProposalComparison } from "../ProposalComparison";
import { ProposalNav } from "./ProposalNav";
import type { PlanPanelState } from "./usePlanPanel";

interface Props {
  panel: PlanPanelState;
  controls: PlanControls | null;
  conversationId: number | null;
  showPanel: boolean;
  showOverlay: boolean;
  onCloseOverlay: () => void;
  savePlan: (conversationId: number, snapshotId: number) => Promise<SaveResult>;
  onSaved: () => void;
  onAuthError?: () => void;
}

export function PlanPanels({
  panel,
  controls,
  conversationId,
  showPanel,
  showOverlay,
  onCloseOverlay,
  savePlan,
  onSaved,
  onAuthError,
}: Props) {
  const {
    displayedPlan,
    historical,
    comparing,
    setComparing,
    proposals,
    setProposals,
    openProposal,
    setSelectedProposal,
    currentSnapshotId,
  } = panel;
  const panelControls =
    controls && displayedPlan
      ? {
          ...controls,
          plan: displayedPlan,
          historical,
          proposalNavigation: displayedPlan.proposal_no ? <ProposalNav plan={displayedPlan} panel={panel} /> : null,
          comparison: comparing ? (
            <ProposalComparison
              key={conversationId}
              proposals={proposals}
              current={displayedPlan.proposal_no ?? 1}
              onBack={() => setComparing(false)}
              onOpen={openProposal}
              onSave={async (p) => {
                if (conversationId === null) return;
                try {
                  await savePlan(conversationId, p.snapshot_id);
                  setProposals((rows) =>
                    rows.map((row) => (row.snapshot_id === p.snapshot_id ? { ...row, saved: true } : row)),
                  );
                  onSaved();
                } catch (e) {
                  if (e instanceof AuthError) onAuthError?.();
                  throw e;
                }
              }}
            />
          ) : undefined,
        }
      : null;
  const shared = {
    controls: panelControls!,
    onSave: panel.handleSave,
    saveState: panel.saveState,
    snapshotId: currentSnapshotId,
    conversationId,
    onAuthError,
  };
  const resetKey = `${conversationId}:${currentSnapshotId}`;
  return (
    <>
      {showPanel && (
        <PartErrorBoundary resetKey={resetKey}>
          <PlanPanel
            {...shared}
            onClose={() => {
              panel.setPanelOpen(false);
              setSelectedProposal(null);
            }}
          />
        </PartErrorBoundary>
      )}
      {showOverlay && (
        <PartErrorBoundary resetKey={resetKey}>
          <PlanOverlay
            {...shared}
            onClose={() => {
              onCloseOverlay();
              setSelectedProposal(null);
            }}
          />
        </PartErrorBoundary>
      )}
    </>
  );
}
