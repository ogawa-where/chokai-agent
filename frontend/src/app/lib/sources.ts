/** Extract display-only citations; the original answer remains untouched. */
export function splitInlineSources(text: string): { body: string; sources: string[] } {
  const sources: string[] = [];
  const code: string[] = [];
  // Protect fenced blocks (including partial streams) and matching backtick spans.
  const protectedText = text.replace(
    /(^[ \t]*(`{3,}|~{3,})[^\n]*\n[\s\S]*?(?:^[ \t]*\2[^\S\n]*(?:\n|$)|(?![\s\S])))|(`+)([^`]|(?!\3)`)*?\3/gm,
    (value) => `\uE000${code.push(value) - 1}\uE000`,
  );
  const collect = (value: string) => {
    for (const entry of value.split(/[、，;；／]/)) {
      const path = entry.replace(/\*\*/g, "").trim().split(/\s*>\s*/);
      const doc = path[0]!.replace(/\.md$/i, "").replace(/^(\d+)_(.*)$/, "$1編 $2");
      const label = [doc, ...(path.length > 1 ? [path[path.length - 1]] : [])].filter(Boolean).join(" > ");
      if (label && !sources.includes(label)) sources.push(label);
    }
  };
  // One combined pass preserves first-seen order across both citation forms.
  // Inline headings may contain one nested pair of Japanese or ASCII parentheses.
  const pattern = /^[ \t]*(?:[-+*][ \t]+)?(?:\*\*)?(?:出典|sources?)(?:\*\*)?[:：](?:\*\*)?[ \t]*([^\n]*)(?:\n|$)|[（(]\s*(?:\*\*)?(?:出典|sources?)(?:\*\*)?[:：](?:\*\*)?\s*((?:[^（）()\uE000]|（[^（）\uE000]*）|\([^()\uE000]*\))*)(?:[）)]|$)/gim;
  let changed = false;
  let body = protectedText.replace(pattern, (match, line: string | undefined, inline: string | undefined) => {
    changed = true;
    // Unclosed citation tails are hidden but not listed until complete.
    if (line !== undefined) collect(line);
    else if (/[）)]$/.test(match)) collect(inline ?? "");
    return "";
  });
  // 「出典:」の前置きが無く、ファイル名だけの行（例: 06_水環境と湧水.md > 主要な湧水地）も表示から除く
  // （研究者の指示 2026-10-20：利用者にナレッジのファイル名は要らない）。
  body = body.replace(
    /^[ \t]*(?:[-+*][ \t]+)?(\d+_[^\n>`]*?\.md(?:[ \t]*>[^\n]*)?)[ \t]*(?:\n|$)/gim,
    (_, line: string) => {
      changed = true;
      collect(line);
      return "";
    },
  );
  if (changed) {
    body = body.replace(/[ \t]{2,}/g, " ").replace(/[ \t]+([。、，,.!?！？])/g, "$1")
      .replace(/[（(][ \t]*[）)]/g, "").replace(/[ \t]+$/gm, "").replace(/\n+$/, "");
  }
  body = body.replace(/\uE000(\d+)\uE000/g, (_, index: string) => code[Number(index)]!);
  return { body, sources };
}
