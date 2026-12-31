import { useState } from "react";
import { useLang } from "../lib/i18n";
import { diffProposals, proposalItems } from "../lib/proposals";
import type { Proposal } from "../lib/conversations";
import type { PlanPayload, Slot } from "../lib/plan";
import { ProposalActions, ProposalMobileView, ProposalTable } from "./ProposalComparisonParts";

export function ProposalComparison({
  proposals,
  current,
  onOpen,
  onSave,
  onBack,
}: {
  proposals: Proposal[];
  current: number;
  onOpen: (p: PlanPayload) => void;
  onSave: (p: Proposal) => Promise<void>;
  onBack: () => void;
}) {
  const { t } = useLang();
  const index = Math.max(
    0,
    proposals.findIndex((p) => p.proposal_no === current),
  );
  const [pair, setPair] = useState([Math.max(0, index - 1), index === 0 ? 1 : index]);
  const [states, setStates] = useState<Record<number, "saving" | "saved" | "error">>({});
  const [a, b] = pair.map((i) => proposals[i]);
  if (!a || !b) return null;
  const diff = diffProposals(a.payload, b.payload);
  // 両方の案に無い行（帰着の時刻が無いなど）は出さない。案が2つだけなら選ぶ札も要らない
  const rows = diff.rows.filter((r) => r.a || r.b);
  const selectable = proposals.length > 2;
  const changedSlot = (p: Proposal, key: string, slot: Slot) => {
    const other = p === a ? b : a;
    const identity = (s: Slot) => s.activity_id ?? s.lunch?.spot_id ?? s.title;
    return !proposalItems(other.payload, key).some((s) => identity(s) === identity(slot));
  };
  const save = async (p: Proposal) => {
    setStates((s) => ({ ...s, [p.snapshot_id]: "saving" }));
    try {
      await onSave(p);
      setStates((s) => ({ ...s, [p.snapshot_id]: "saved" }));
    } catch {
      setStates((s) => ({ ...s, [p.snapshot_id]: "error" }));
    }
  };
  const actions = (p: Proposal) => (
    <ProposalActions
      proposal={p}
      state={states[p.snapshot_id]}
      onSave={() => void save(p)}
      onOpen={() => onOpen(p.payload)}
    />
  );
  return (
    <section className="proposal-comparison p-4" data-testid="proposal-comparison">
      <button className="plan-chip" onClick={onBack}>
        {t("compare.back")}
      </button>
      {selectable && (
        <div className="flex flex-wrap gap-2 my-3" aria-label={t("compare.title")}>
          {proposals.map((p, i) => (
            <button
              key={p.proposal_no}
              className={`plan-chip ${pair.includes(i) ? "proposal-selected" : ""}`}
              aria-pressed={pair.includes(i)}
              onClick={() => {
                if (!pair.includes(i)) setPair([pair[1]!, i]);
              }}
            >
              {t("compare.proposal", { n: p.proposal_no })}
            </button>
          ))}
        </div>
      )}
      <ProposalMobileView a={a} b={b} summary={diff.summary} rows={rows} changedSlot={changedSlot} actions={actions} />
      <ProposalTable a={a} b={b} rows={rows} changedSlot={changedSlot} actions={actions} />
    </section>
  );
}
