// 見出しの右に小さく「案2 ‹ › 比べる」。過去の案を見ているときだけ「最新へ」。
import { ChevronLeft, ChevronRight } from "lucide-react";

import { useLang } from "../../lib/i18n";
import type { PlanPayload } from "../../lib/plan";
import type { PlanPanelState } from "./usePlanPanel";

export function ProposalNav({ plan, panel }: { plan: PlanPayload; panel: PlanPanelState }) {
  const { t } = useLang();
  const {
    proposals,
    comparing,
    setComparing,
    proposalsState,
    setProposalsRetry,
    setSelectedProposal,
    historical,
    openProposal,
  } = panel;
  const proposalIndex = proposals.findIndex((p) => p.proposal_no === plan.proposal_no);
  return (
    <div className="proposal-nav" data-testid="proposal-navigation">
      <span>{t("proposal.label", { n: plan.proposal_no! })}</span>
      <button
        type="button"
        className="proposal-nav-arrow"
        aria-label={t("proposal.previous")}
        disabled={proposalIndex <= 0}
        onClick={() => openProposal(proposals[proposalIndex - 1]!.payload)}
      >
        <ChevronLeft size={20} aria-hidden />
      </button>
      <button
        type="button"
        className="proposal-nav-arrow"
        aria-label={t("proposal.next")}
        disabled={proposalIndex < 0 || proposalIndex >= proposals.length - 1}
        onClick={() => openProposal(proposals[proposalIndex + 1]!.payload)}
      >
        <ChevronRight size={20} aria-hidden />
      </button>
      {proposals.length >= 2 && (
        <button
          type="button"
          className="plan-text-button"
          aria-pressed={comparing}
          onClick={() => setComparing((c) => !c)}
        >
          {t("compare.title")}
        </button>
      )}
      {proposalsState === "error" && (
        <>
          <span role="status">{t("proposal.load_failed")}</span>
          <button type="button" className="plan-text-button" onClick={() => setProposalsRetry((n) => n + 1)}>
            {t("proposal.retry")}
          </button>
        </>
      )}
      {historical && (
        <button type="button" className="plan-text-button" onClick={() => setSelectedProposal(null)}>
          {t("proposal.latest")}
        </button>
      )}
    </div>
  );
}
