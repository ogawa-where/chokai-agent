import type { ReactNode } from "react";

/** ハイフンでつながった英語の語（Nemu-no-Oka など）を語の途中で折らない。日本語の文は変えない。 */
export function keepHyphenated(text: string): ReactNode {
  if (!/[\p{L}\p{N}]-[\p{L}\p{N}]/u.test(text)) return text;
  return text.split(/([\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)+)/u).map((part, i) =>
    i % 2 ? <span key={i} className="whitespace-nowrap">{part}</span> : part);
}
