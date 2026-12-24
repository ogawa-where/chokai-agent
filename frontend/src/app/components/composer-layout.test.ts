import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const css = readFileSync(path.resolve(__dirname, "../../styles/plan.css"), "utf8");

it("入力欄の右の余白は、モデルの札がある管理者のときだけ広げる（利用者の狭いカラムで文字が下に潜らない）", () => {
  expect(css).toMatch(/\.composer-input\s*\{\s*padding-right:\s*100px;\s*\}/);
  expect(css).toMatch(/\.composer:has\(\.model-badge\)\s+\.composer-input\s*\{\s*padding-right:\s*232px;\s*\}/);
  // 無条件に 232px を取る規則は戻さない
  expect(css).not.toMatch(/\n\.composer-input\s*\{\s*padding-right:\s*232px/);
});

it("プレースホルダは 1 行に収め、はみ出す分は省略記号にする", () => {
  expect(css).toMatch(/\.composer-input::placeholder\s*\{[^}]*white-space:\s*nowrap[^}]*text-overflow:\s*ellipsis/);
});
