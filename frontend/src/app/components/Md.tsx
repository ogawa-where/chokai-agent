// アシスタント本文用の制限付き Markdown レンダラ
// 自由文の返答をそのまま HTML 化する経路なので、許可する要素を地の文の装飾（段落・強調・箇条書き・引用）だけに絞る。
// リンク・見出し・表・画像・コードは、その要素だけ剥がしてテキストは残す（unwrapDisallowed）
import type { ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import { rehypeAnswerHighlights } from "../lib/answer-highlights";
import remarkGfm from "remark-gfm";
import { keepHyphenatedChildren as k } from "../lib/nowrap";
import { cjkSafeEmphasis } from "../lib/cjkEmphasis";
import { dotBullets } from "../lib/dotBullets";

// 許可する要素だけを列挙する（それ以外は unwrapDisallowed によりテキストだけ残す）。
const ALLOWED_ELEMENTS = ["p", "strong", "em", "ul", "ol", "li", "br", "blockquote"];

interface MdProps {
  children: string;
  highlights?: readonly string[];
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
      {cjkSafeEmphasis(dotBullets(children))}
    </ReactMarkdown>
  );
}
