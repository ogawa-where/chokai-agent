// theme.css が --spacing-xs〜xl（8px〜32px）を定義しているので、Tailwind 4 では max-w-md などの名前の幅が
// 標準の 28rem ではなくその値（16px）に解決され、要素が潰れる（削除トーストが幅 34px になった原因）。
// 幅・高さには名前でなく max-w-[28rem] のように値で書く。
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) return sources(p);
    return /\.tsx$/.test(name) && !/\.test\./.test(name) ? [p] : [];
  });
}

it("幅・高さのユーティリティに spacing と同名の名前（xs・sm・md・lg・xl）を使わない", () => {
  const bad = sources(path.resolve(__dirname, "../src"))
    .filter((f) => /\b(?:min-|max-)?[wh]-(?:xxs|xs|sm|md|lg|xl|xxl)\b/.test(readFileSync(f, "utf8")));
  expect(bad).toEqual([]);
});
