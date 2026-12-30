import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it } from "vitest";

import { detailMessage } from "../src/app/lib/api";
import { DICTIONARY, errorText, setCurrentLang } from "../src/app/lib/i18n";

afterEach(() => setCurrentLang("ja"));

describe("エラーの文は code から辞書で引く", () => {
  it("英語では日本語の detail をそのまま出さず、辞書の英語にする", () => {
    setCurrentLang("en");
    const text = detailMessage(404, { detail: "会話が見つかりません", code: "conversation_not_found" });
    expect(text).toBe("The conversation wasn't found.");
    expect(detailMessage(409, { detail: "管理者が1人もいなくなるため変更できません", code: "last_admin" })).not.toMatch(
      /[぀-ヿ一-鿿]/,
    );
  });

  it("日本語ではサーバの文を優先し、検証エラーは辞書の文にする", () => {
    setCurrentLang("ja");
    expect(detailMessage(404, { detail: "会話が見つかりません", code: "conversation_not_found" })).toBe(
      "会話が見つかりません",
    );
    expect(detailMessage(422, { detail: [{ msg: "Field required" }], code: "validation_error" })).toBe(
      "入力の内容を確かめてください",
    );
  });

  it("辞書に無い code・code の無い応答はサーバの detail が最後の手段", () => {
    setCurrentLang("en");
    expect(detailMessage(400, { detail: "サーバの文", code: "future_code" })).toBe("サーバの文");
    expect(errorText(undefined, "x")).toBe("x");
  });

  it("ErrorCode の全部が辞書にある（SSE だけの generic・llm_* も含む）", () => {
    const source = readFileSync("src/app/lib/api.ts", "utf8");
    const from = source.indexOf("export type ErrorCode =");
    const codes = [...source.slice(from, source.indexOf(";\n", from)).matchAll(/"([a-z_]+)"/g)].map((m) => m[1] ?? "");
    expect(codes.length).toBeGreaterThan(30);
    for (const code of codes) expect(`chat.err.${code}` in DICTIONARY, code).toBe(true);
  });
});
