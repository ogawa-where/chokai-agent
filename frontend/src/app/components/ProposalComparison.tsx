import { useState } from "react";
import { useLang } from "../lib/i18n";
import { diffProposals, proposalItems } from "../lib/proposals";
import type { Proposal } from "../lib/conversations";
import type { PlanPayload, Slot } from "../lib/plan";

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
    <div className="flex flex-wrap gap-2">
      {p.saved || states[p.snapshot_id] === "saved" ? (
        <p>{t("compare.saved")}</p>
      ) : (
        <button className="plan-chip" disabled={states[p.snapshot_id] === "saving"} onClick={() => void save(p)}>
          {t("compare.save")}
        </button>
      )}
      <button className="plan-chip" onClick={() => onOpen(p.payload)}>
        {t("compare.open")}
      </button>
      {states[p.snapshot_id] === "error" && <p role="alert">{t("plan.save_failed")}</p>}
    </div>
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
      <div className="proposal-mobile">
        <h3>{t("compare.differences")}</h3>
        {diff.summary.length ? (
          <ul>
            {diff.summary.slice(0, 5).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        ) : (
          <p>{t("compare.same")}</p>
        )}
        {[a, b].map((p) => (
          <section key={p.proposal_no} className="my-4">
            <h3>{t("compare.proposal", { n: p.proposal_no })}</h3>
            {actions(p)}
            {rows.map((row) => (
              <div
                key={row.key}
                className={`proposal-line ${row.changed && (row.key === "departure" || row.key === "return") ? "proposal-changed" : ""}`}
              >
                {row.key === "departure" || row.key === "return"
                  ? `${row.label} ${p === a ? row.a : row.b}`
                  : proposalItems(p.payload, row.key).map((s) => (
                      <p key={s.no} className={changedSlot(p, row.key, s) ? "proposal-changed" : ""}>
                        {s.start}　{s.title}
                      </p>
                    ))}
              </div>
            ))}
          </section>
        ))}
      </div>
      <table className="proposal-desktop">
        <thead>
          <tr>
            <th />
            {[a, b].map((p) => (
              <th key={p.proposal_no}>
                {t("compare.proposal", { n: p.proposal_no })}
                {actions(p)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <th scope="row">{row.label}</th>
              {[a, b].map((p) => (
                <td
                  key={p.proposal_no}
                  className={
                    row.changed &&
                    (row.key === "departure" || row.key === "return" || !proposalItems(p.payload, row.key).length)
                      ? "proposal-cell-changed"
                      : ""
                  }
                >
                  {row.key === "departure" || row.key === "return"
                    ? (p === a ? row.a : row.b) || t("compare.none")
                    : proposalItems(p.payload, row.key).map((s) => (
                        <p key={s.no} className={changedSlot(p, row.key, s) ? "proposal-cell-changed" : ""}>
                          {s.start}　{s.title}
                        </p>
                      ))}
                  {!proposalItems(p.payload, row.key).length &&
                    row.key !== "departure" &&
                    row.key !== "return" &&
                    t("compare.none")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
