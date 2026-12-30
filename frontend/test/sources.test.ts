import { describe, expect, it } from "vitest";
import { splitInlineSources } from "../src/app/lib/sources";
const doc = "06_水環境と湧水.md > 4. 主要湧水地 > 4.3 丸池様";
const label = "06編 水環境と湧水 > 4.3 丸池様";
describe("splitInlineSources", () => {
  it("preserves Japanese punctuation", () => {
    expect(splitInlineSources(`記載されています（出典: ${doc}）。`)).toEqual({
      body: "記載されています。",
      sources: [label],
    });
  });
  it.each(["、", "，", ";", "／"])("splits %s", (sep) => {
    expect(splitInlineSources(`本文（出典：${doc}${sep}07_登山.md > 山頂）。`).sources).toEqual([
      label,
      "07編 登山 > 山頂",
    ]);
  });
  it("handles English and trailing lines in order", () => {
    expect(splitInlineSources("Stay here (sOuRcE: 10_宿泊.md > 宿泊).\nSource: 11_交通.md > バス")).toEqual({
      body: "Stay here.",
      sources: ["10編 宿泊 > 宿泊", "11編 交通 > バス"],
    });
  });
  it.each(["**出典:**", "- 出典: ", "- **出典：**"])("handles %s", (prefix) => {
    expect(splitInlineSources(`本文。\n${prefix}${doc}`)).toEqual({ body: "本文。", sources: [label] });
  });
  it("deduplicates normalized sources", () => {
    expect(splitInlineSources(`本文（出典: ${doc}）。\n出典: ${label}`).sources).toEqual([label]);
  });
  it.each(["本文  のまま。  \n", "料金（大人500円）。"])("preserves ordinary text exactly", (text) => {
    expect(splitInlineSources(text)).toEqual({ body: text, sources: [] });
  });
  it("protects an unfinished code block", () => {
    const text = "```text\n出典: partial";
    expect(splitInlineSources(text)).toEqual({ body: text, sources: [] });
  });
  it("hides partial streaming sources", () => {
    expect(splitInlineSources("本文（出典: 06_")).toEqual({ body: "本文", sources: [] });
  });
  it.each([
    "`（出典: example）`",
    "``(Sources: example)``",
    "```text\n出典: example\n```\n",
    "~~~text\nSources: example\n~~~\n",
  ])("protects code", (code) => {
    expect(splitInlineSources(`${code}\n本文（出典: ${doc}）。`)).toEqual({
      body: `${code}\n本文。`,
      sources: [label],
    });
  });
  it("「出典:」の無いファイル名だけの行も表示から除く（2026-10-20）", () => {
    const text = "照会をおすすめします。\n\n06_水環境と湧水.md > 主要な湧水地 — 実測値と指定状況\n06_水環境と湧水.md";
    expect(splitInlineSources(text)).toEqual({
      body: "照会をおすすめします。",
      sources: ["06編 水環境と湧水 > 主要な湧水地 — 実測値と指定状況", "06編 水環境と湧水"],
    });
    // 本文の途中の「.md」は触らない
    expect(splitInlineSources("README.md を読む").body).toBe("README.md を読む");
  });
});

it.each([
  [
    "（出典: 06_水環境と湧水.md > 指定状況（天然記念物） > 丸池様の指定状況（要注意ポイント））",
    "06編 水環境と湧水 > 丸池様の指定状況（要注意ポイント）",
  ],
  ["(Sources: 06_水環境と湧水.md > Status (notes) > Maruike (cautions))", "06編 水環境と湧水 > Maruike (cautions)"],
])("strips nested citation headings cleanly: %s", (citation, source) => {
  expect(splitInlineSources(`照会をおすすめします。${citation}`)).toEqual({
    body: "照会をおすすめします。",
    sources: [source],
  });
});

it.each(["**出典:**", "**出典**:", "**Sources:**", "**Sources**:"])("strips bold inline labels: %s", (prefix) => {
  expect(splitInlineSources(`本文（${prefix} ${doc}）。`)).toEqual({ body: "本文。", sources: [label] });
});
