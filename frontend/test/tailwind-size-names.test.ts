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

// spacing の名前の大きさが効く接頭辞（Tailwind 4 は --spacing-* をこれら全てに使う。名前でなく値で書く）
const PREFIXES = [
  "w",
  "h",
  "min-w",
  "min-h",
  "max-w",
  "max-h",
  "size",
  "basis",
  "p",
  "px",
  "py",
  "pt",
  "pr",
  "pb",
  "pl",
  "ps",
  "pe",
  "m",
  "mx",
  "my",
  "mt",
  "mr",
  "mb",
  "ml",
  "ms",
  "me",
  "-m",
  "-mx",
  "-my",
  "-mt",
  "-mr",
  "-mb",
  "-ml",
  "gap",
  "gap-x",
  "gap-y",
  "space-x",
  "space-y",
  "inset",
  "inset-x",
  "inset-y",
  "top",
  "right",
  "bottom",
  "left",
  "start",
  "end",
  "translate-x",
  "translate-y",
  "scroll-m",
  "scroll-p",
];
const NAMES = "xxs|xs|sm|md|lg|xl|xxl|section";

it("spacing と同名の名前（xxs〜xxl・section）を、w/h・p・m・gap・inset・size・basis などのユーティリティに使わない", () => {
  const re = new RegExp(
    `(?:^|[\\s"'\`:])(?:[a-z-]+:)*(?:${PREFIXES.map((x) => x.replace("-", "\\-")).join("|")})-(?:${NAMES})(?![\\w-])`,
  );
  // 見張り自身の確認：ぶつかる書き方は検出し、値で書いたものは通す
  for (const hit of ['className="p-md"', 'class="flex gap-x-sm"', '"hover:max-w-md"', '"-mt-lg"', '"size-xl"'])
    expect(re.test(hit), hit).toBe(true);
  for (const ok of ['"max-w-[28rem]"', '"p-4"', '"max-w-5xl"', '"text-md"', '"gap-2"'])
    expect(re.test(ok), ok).toBe(false);
  const bad = sources(path.resolve(__dirname, "../src")).filter((f) => re.test(readFileSync(f, "utf8")));
  expect(bad).toEqual([]);
});
