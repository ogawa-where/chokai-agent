import { Fragment, type ReactNode } from "react";

// 行幅を超えかねない長い語（URL の一部など）は包まない。包むと折れずに吹き出しからはみ出す
const MAX_NOWRAP = 24;

/** ハイフンでつながった英語の語（Nemu-no-Oka など）を語の途中で折らない。日本語の文は変えない。 */
export function keepHyphenated(text: string): ReactNode {
  if (!/[\p{L}\p{N}]-[\p{L}\p{N}]/u.test(text)) return text;
  return text.split(/([\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)+)/u).map((part, i) =>
    i % 2 && part.length <= MAX_NOWRAP ? (
      <span key={i} className="whitespace-nowrap">
        {part}
      </span>
    ) : (
      part
    ),
  );
}

/** React の children のうち文字列だけに keepHyphenated を当てる（強調などの要素はそのまま）。 */
export function keepHyphenatedChildren(children: ReactNode): ReactNode {
  if (typeof children === "string") return keepHyphenated(children);
  if (Array.isArray(children))
    return children.map((c, i) => (typeof c === "string" ? <Fragment key={i}>{keepHyphenated(c)}</Fragment> : c));
  return children;
}
