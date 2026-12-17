import { expect, it } from "vitest";
import { splitInlineSources } from "./sources";

const leaks = (body: string) => /\.md|出典|Source|\d{2}_/i.test(body);

it.each([
  ["例年5月下旬が見ごろです（出典: 09_年間カレンダーと運行営業期間.md > 7. 自然の見ごろ暦 > 7.3 新緑・紅葉）。"],
  ["It is best in late May. (Source: 08_体験アクティビティ総覧.md > 2. 雪のアクティビティ)"],
  ["It is best in late May (Sources: 09_a.md > 1. x; 10_b.md > 2. y). Check again."],
  ["見ごろは5月です（出典: 09_年間カレンダー.md ＞ 7. 見ごろ ＞ 7.3 新緑）。次の文です。"],
  ["前半（出典: 04_主要景勝地.md > 元滝伏流水）と後半（出典: 06_水環境と湧水.md > 保全の枠組みと課題）です。"],
  ["料金です（出典: 12_提案.md > 1.8 Transport（移動手段））。"],
  ["見ごろは5月です。\n出典: 09_年間.md > 7. 見ごろ\n"],
  ["見ごろは5月です。\n\n- 出典: 09_年間.md > 7. 見ごろ、10_事業者.md > 3. 拠点施設"],
  ["見ごろは5月です。\n**出典**: 09_年間.md > 7. 見ごろ"],
  ["見ごろは5月です（出典: 09_年間カレンダーと運行営業期間.md > 7. 自然の見ごろ暦 > 7.3 新緑・紅葉"],
])("hides the file name in %s", (text) => {
  const { body } = splitInlineSources(text);
  expect(leaks(body)).toBe(false);
});
