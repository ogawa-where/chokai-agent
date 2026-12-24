import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

/** `start` から最初の `end` までの間にある "…" の文字列をすべて取り出す。 */
function quoted(source: string, start: string, end: string): string[] {
  const from = source.indexOf(start);
  expect(from, `${start} が見つからない`).toBeGreaterThanOrEqual(0);
  const body = source.slice(from + start.length, source.indexOf(end, from + start.length));
  return [...body.matchAll(/"([a-z_]+)"/g)].map((m) => m[1] ?? "").sort();
}

describe("ErrorCode（backend の手書きコピー）", () => {
  const ts = quoted(readFileSync("src/app/lib/api.ts", "utf8"), "export type ErrorCode =", ";\n");

  it("backend/app/schemas/errors.py の ErrorCode と同じ一覧", () => {
    const py = quoted(readFileSync("../backend/app/schemas/errors.py", "utf8"), "ErrorCode = Literal[", "\n]\n");
    expect(py.length).toBeGreaterThan(30);
    expect(ts).toEqual(py);
  });

  it("docs/04_api.md §5.1 の表と同じ一覧", () => {
    const doc = readFileSync("../docs/04_api.md", "utf8");
    const section = (doc.split("### 5.1")[1] ?? "").split("\n### ")[0] ?? "";
    const documented = [...section.matchAll(/^\| `([a-z_]+)` \|/gm)].map((m) => m[1] ?? "").sort();
    expect(ts).toEqual(documented);
  });
});
