import type { PlanPayload } from "./plan";
import { t } from "./i18n";

// サーバの proposal_note は change_note の先頭文を24字で切ったもの。change_note が付いていて、その先頭文が
// proposal_note で始まるときは先頭文を使い（末尾の句点と括弧書きは落とす）、無いときは切れていそうなら「…」を足す。
const NOTE_LIMIT = 24;
function proposalNote(plan: Pick<PlanPayload, "proposal_note" | "change_note">): string {
  const note = (plan.proposal_note ?? "").trim();
  if (!note) return "";
  const first = (plan.change_note ?? "").split(/[。\n]|(?<=[.!?])\s/)[0]?.trim() ?? "";
  if (first.startsWith(note)) {
    const clean = first
      .replace(/[.。]$/, "")
      .replace(/\s*[（(][^）)]*[）)]$/, "")
      .replace(/[.。]$/, "")
      .trim();
    return clean || first;
  }
  // 24字で切れて括弧書きの途中（「…を候補に戻しました（」）になったら、括弧書きごと落とす。「（…」で終わらせない
  const unclosed = note.replace(/\s*[（(][^）)]*$/, "").trim();
  if (unclosed && unclosed !== note) return unclosed;
  return [...note].length >= NOTE_LIMIT && !/[.。!?！？）)]$/.test(note) ? `${note}…` : note;
}

// 案カードの小見出し。サーバの違いの一言は先頭24字で切れ、好みの受け答え（「Got it — …」「…のですね」）が
// 入ることがある。受け答えのときは取り込んだ好みの名前（例：A quieter day）に置き換え、他は一言のまま。長さは CSS の省略記号に任せる。
export function proposalLabel(
  plan: Pick<PlanPayload, "proposal_no" | "proposal_note" | "change_note" | "plan_state">,
  lang: "ja" | "en",
): string {
  const head = `${lang === "en" ? "Proposal " : "案"}${plan.proposal_no}`;
  const note = proposalNote(plan);
  if (!note) return head;
  const acknowledgement =
    lang === "en"
      ? /^(got it|understood|sure|okay|ok)\b/i.test(note)
      : /(のですね|ですね|承知しました|わかりました)/.test(note);
  if (!acknowledgement) return `${head} — ${note}`;
  const keys = plan.plan_state?.preferences ?? [];
  if (!keys.length) return head;
  const labels = keys.map((key) => t(`preferences.${key}`));
  return `${head} — ${labels.join(lang === "en" ? ", " : "・")}`;
}
