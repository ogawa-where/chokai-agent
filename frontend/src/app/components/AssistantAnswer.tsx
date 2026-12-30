// 問答の本文。答えに付いた出典（「編名 > 見出し」）は本文から外し、画面には出さない。
// 出典は利用者には不要。done.citations と会話の記録には残る。
import { splitInlineSources } from "../lib/sources";
import { Md } from "./Md";

export function AssistantAnswer({ children, highlights }: { children: string; highlights?: readonly string[] }) {
  const { body } = splitInlineSources(children);
  // 根拠の回答は短い通常本文。改行ごとの体験を一行ずつ読めるようにする。
  const planExplanation =
    /^(?:「[^」]+」を大事にしたいとのことで、|このプランは、|This plan (?:reflects your preference|uses these conditions)|・\d{1,2}:\d{2} .+ — )/.test(
      body,
    );
  if (planExplanation) {
    return (
      <div style={{ fontSize: "0.875rem", whiteSpace: "pre-line" }}>
        <Md highlights={highlights}>{body}</Md>
      </div>
    );
  }
  return <Md highlights={highlights}>{body}</Md>;
}
