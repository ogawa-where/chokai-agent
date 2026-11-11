// アシスタント本文用の制限付き Markdown レンダラ（「もっとリッチに」要望対応）。
// なぜ制限するか: 自由文で来る返答をそのまま HTML 化する経路なので、許可する
// 要素を地の文の装飾（段落・強調・箇条書き・引用）だけに絞る。リンクは外部誘導を
// 作れてしまうため、見出し・表・画像・コードと同じく「その要素だけ剥がしてテキ
// ストは残す」（unwrapDisallowed）扱いにし、飾りの作り込みや逸脱の余地を増やさ
// ない（安全方針: 企画情報はエンジンの推薦データのみ、LLM は自由生成しない）。
import type { ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import { rehypeAnswerHighlights } from "../lib/answer-highlights";
import remarkGfm from "remark-gfm";
import { keepHyphenatedChildren as k } from "../lib/nowrap";

// 許可する要素だけを列挙する（それ以外は unwrapDisallowed によりテキストだけ残す）。
const ALLOWED_ELEMENTS = ["p", "strong", "em", "ul", "ol", "li", "br", "blockquote"];

interface MdProps {
  children: string;
  highlights?: readonly string[];
}

// CommonMark の強調は「**」の両隣の文字で開閉を決めるため、全角の括弧や句読点に接した「**」は
// 太字にならず記号のまま残る（例「…指定）**です」。実機 2026-10-21）。日本語の約物に接した「**」の内側に
// ゼロ幅スペース（U+200B。空白でも約物でもない）を挟んで、開閉が成り立つようにする。表示には出ない。
const CJK_PUNCT = "）」』】》〕｝。、・：；！？（「『【《〔｛";
export function cjkSafeEmphasis(text: string): string {
  const cls = `[${CJK_PUNCT.replace(/[\]^\\-]/g, "\\$&")}]`;
  return text
    // 閉じる「**」の直前が約物 → 約物と「**」の間にゼロ幅スペース
    .replace(new RegExp(`(${cls})(\\*\\*|\\*)(?=[^\\s*])`, "g"), "$1\u200B$2")
    // 開く「**」の直後が約物（直前は空白以外） → 「**」と約物の間にゼロ幅スペース
    .replace(new RegExp(`(?<=[^\\s*])(\\*\\*|\\*)(${cls})`, "g"), "$1\u200B$2");
}

// Stable component identities preserve the message DOM when marks arrive.
const MARKDOWN_COMPONENTS: Components = {
  p: ({ children: c }) => <p className="my-1 first:mt-0 last:mb-0">{k(c)}</p>,
  strong: ({ children: c }) => <strong className="font-bold">{k(c)}</strong>,
  em: ({ children: c }) => <em className="italic">{k(c)}</em>,
  ul: ({ children: c }) => <ul className="my-1 pl-4 list-disc space-y-0.5">{c}</ul>,
  ol: ({ children: c }) => (
    <ol className="my-1 pl-4 list-decimal space-y-0.5">{c}</ol>
  ),
  li: ({ children: c }) => <li>{k(c)}</li>,
  mark: ({ children: c }) => <mark className="answer-mark">{k(c)}</mark>,
  blockquote: ({ children: c }) => (
    <blockquote className="my-1 pl-3 border-l-2 border-muted-foreground/40 text-muted-foreground">
      {c}
    </blockquote>
  ),
};

/** アシスタント発話の本文を Markdown として整形描画する。ユーザー発話には使わない。 */
export function Md({ children, highlights }: MdProps): ReactNode {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[[rehypeAnswerHighlights, highlights]]}
      allowElement={(element) => ALLOWED_ELEMENTS.includes(element.tagName)
        || (element.tagName === "mark" && Array.isArray(element.properties.className)
          && element.properties.className.includes("answer-mark"))}
      unwrapDisallowed
      components={MARKDOWN_COMPONENTS}
    >
      {cjkSafeEmphasis(children)}
    </ReactMarkdown>
  );
}
