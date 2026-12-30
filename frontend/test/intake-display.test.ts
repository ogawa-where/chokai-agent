import { expect, it } from "vitest";
import { questionBody, intakeBubble } from "../src/app/lib/intakeDisplay";
import type { Question } from "../src/app/lib/plan";

for (const [lead, body] of [
  ["大人2人ですね。", "行く日を教えてください。"],
  ["11月1日ですね。", "どんな時間にしたいですか？2つまで選べます。"],
  ["By car — got it. ", "How long would you like to stay?"],
]) {
  it(`separates the acknowledgement for live and restored ${lead}`, () => {
    const q = { text: lead! + body!, lead } as unknown as Question;
    expect(questionBody(q)).toBe(body);
    expect(intakeBubble(q.text, q)).toBe(lead!.trim());
    expect(intakeBubble("新しい条件ですね。" + body, q)).toBe("新しい条件ですね。");
    expect(questionBody(JSON.parse(JSON.stringify(q)))).toBe(body);
  });
}
