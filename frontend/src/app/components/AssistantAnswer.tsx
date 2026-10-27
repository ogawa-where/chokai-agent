// 問答の本文：本文は親の枠なし .bubble-assistant から --body を継承する。
import { splitInlineSources } from "../lib/sources";
import { Md } from "./Md";

// 本文中の「（出典: …）」は表示から取り除く。出典データは保持するが画面には表示しない
// （利用者の指示 2026-10-20：文末にまとめた一覧も重複になるので出さない。保存する本文・照合は不変）。
export function AssistantAnswer({ children, highlights }: { children: string; highlights?: readonly string[] }) {
  const { body } = splitInlineSources(children);
  return <Md highlights={highlights}>{body}</Md>;
}
