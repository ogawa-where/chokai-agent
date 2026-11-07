// 問答の本文。答えに付いた出典（「編名 > 見出し」）は本文から外し、画面には出さない。
// 出典は利用者には不要（研究者 2026-11-08）。done.citations と会話の記録には残る。
import { splitInlineSources } from "../lib/sources";
import { Md } from "./Md";

export function AssistantAnswer({ children, highlights }: { children: string; highlights?: readonly string[] }) {
  const { body } = splitInlineSources(children);
  return <Md highlights={highlights}>{body}</Md>;
}
