// 出典リスト（done.citations の折りたたみ表示。FR-4.1 の裏取り用。06編 §4.4 / F8）。
//
// 一次の出典表記は**本文**（LLM がシステムプロンプトの制約に従って「（出典: 06編
// 4.3 丸池様）」と書き、Md がそのまま描画する）。ここはその補助で、
// 「ツール結果の doc 集合 ∩ 本文中の編名マッチ」（04編 §4.5-4）で機械抽出された
// 出典を畳んだまま添える。
import type { Citation } from "../lib/chat-stream";
import { t, useLang } from "../lib/i18n";

interface CitationsProps {
  citations: Citation[];
}

/** ファイル名から拡張子と連番を落として読みやすくする（06_水環境と湧水.md → 06編 水環境と湧水）。 */
function formatDoc(doc: string): string {
  const stem = doc.replace(/\.md$/i, "");
  const m = /^(\d+)_(.*)$/.exec(stem);
  return m ? t("cite.doc", { no: m[1], name: m[2] }) : stem;
}

export function Citations({ citations }: CitationsProps) {
  useLang(); // 言語が変わったら描き直す
  if (citations.length === 0) return null;
  return (
    <details
      data-testid="chat-citations"
      className="rounded-2xl border border-border bg-card px-3 py-2 text-muted-foreground"
      style={{ fontSize: "13px", lineHeight: 1.6 }}
    >
      <summary className="cursor-pointer select-none">
        {t("cite.summary", { n: citations.length })}
      </summary>
      <ul className="mt-1 flex flex-col gap-0.5">
        {citations.map((c, i) => (
          <li key={`${c.doc}-${i}`} data-testid="chat-citation" className="break-words">
            {formatDoc(c.doc)}
            {c.heading_path.length > 0 && (
              <span className="text-muted-soft"> / {c.heading_path.join(" > ")}</span>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}
