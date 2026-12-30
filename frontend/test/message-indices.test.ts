import { expect, it } from "vitest";
import { messageIndices } from "../src/app/lib/messageIndices";

it("ユーザー・返信・プランの最後の行を一度の走査で求める", () => {
  const rows = [
    { role: "user" },
    { role: "assistant" },
    { role: "user", note: true },
    { role: "assistant", hasPlan: true },
    { role: "user" },
    { role: "assistant" },
  ];
  let visits = 0;
  const messages = {
    *[Symbol.iterator]() {
      for (const row of rows) {
        visits++;
        yield row;
      }
    },
  };
  expect(messageIndices(messages)).toEqual({ latestUser: 4, latestReply: 5, lastPlanReply: 3 });
  expect(visits).toBe(rows.length);
  expect(messageIndices([])).toEqual({ latestUser: -1, latestReply: -1, lastPlanReply: -1 });
});
