import { useLang } from "../lib/i18n";
import { proposalItems, type ProposalDiffRow } from "../lib/proposals";
import type { Proposal } from "../lib/conversations";
import type { Slot } from "../lib/plan";

type Rows = ProposalDiffRow[];
type ChangedSlot = (p: Proposal, key: string, slot: Slot) => boolean;

// 案ごとの「保存」「開く」の操作と、保存の結果の表示。
export function ProposalActions({
  proposal,
  state,
  onSave,
  onOpen,
}: {
  proposal: Proposal;
  state: "saving" | "saved" | "error" | undefined;
  onSave: () => void;
  onOpen: () => void;
}): JSX.Element {
  const { t } = useLang();
  return (
    <div className="flex flex-wrap gap-2">
      {proposal.saved || state === "saved" ? (
        <p>{t("compare.saved")}</p>
      ) : (
        <button className="plan-chip" disabled={state === "saving"} onClick={() => onSave()}>
          {t("compare.save")}
        </button>
      )}
      <button className="plan-chip" onClick={() => onOpen()}>
        {t("compare.open")}
      </button>
      {state === "error" && <p role="alert">{t("plan.save_failed")}</p>}
    </div>
  );
}

// 狭い画面の比較（違いの一覧と、案ごとの縦の並び）。
export function ProposalMobileView({
  a,
  b,
  summary,
  rows,
  changedSlot,
  actions,
}: {
  a: Proposal;
  b: Proposal;
  summary: string[];
  rows: Rows;
  changedSlot: ChangedSlot;
  actions: (p: Proposal) => JSX.Element;
}): JSX.Element {
  const { t } = useLang();
  return (
    <div className="proposal-mobile">
      <h3>{t("compare.differences")}</h3>
      {summary.length ? (
        <ul>
          {summary.slice(0, 5).map((line) => (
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
  );
}

// 広い画面の比較表。
export function ProposalTable({
  a,
  b,
  rows,
  changedSlot,
  actions,
}: {
  a: Proposal;
  b: Proposal;
  rows: Rows;
  changedSlot: ChangedSlot;
  actions: (p: Proposal) => JSX.Element;
}): JSX.Element {
  const { t } = useLang();
  return (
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
  );
}
