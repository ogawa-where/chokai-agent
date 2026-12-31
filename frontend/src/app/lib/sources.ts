/** 表示用の出典だけを取り出す。元の回答は変えない */
export function splitInlineSources(text: string): { body: string; sources: string[] } {
  const sources: string[] = [];
  const code: string[] = [];
  // コードブロック（途中のストリームも）とバッククォートの範囲は触らない
  const protectedText = text.replace(
    /(^[ \t]*(`{3,}|~{3,})[^\n]*\n[\s\S]*?(?:^[ \t]*\2[^\S\n]*(?:\n|$)|(?![\s\S])))|(`+)([^`]|(?!\3)`)*?\3/gm,
    (value) => `\uE000${code.push(value) - 1}\uE000`,
  );
  const collect = (value: string) => {
    for (const entry of value.split(/[、，;；／]/)) {
      const path = entry
        .replace(/\*\*/g, "")
        .trim()
        .split(/\s*>\s*/);
      const doc = path[0]!.replace(/\.md$/i, "").replace(/^(\d+)_(.*)$/, "$1編 $2");
      const label = [doc, ...(path.length > 1 ? [path[path.length - 1]] : [])].filter(Boolean).join(" > ");
      if (label && !sources.includes(label)) sources.push(label);
    }
  };
  // 2 つの書式を 1 回で走査し、出てきた順を保つ
  // 題の中に全角・半角の括弧が 1 組だけ入れ子になってよい
  const pattern =
    /^[ \t]*(?:[-+*][ \t]+)?(?:\*\*)?(?:出典|sources?)(?:\*\*)?[:：](?:\*\*)?[ \t]*([^\n]*)(?:\n|$)|[（(]\s*(?:\*\*)?(?:出典|sources?)(?:\*\*)?[:：](?:\*\*)?\s*((?:[^（）()\uE000]|（[^（）\uE000]*）|\([^()\uE000]*\))*)(?:[）)]|$)/gim;
  let changed = false;
  let body = protectedText.replace(pattern, (match, line: string | undefined, inline: string | undefined) => {
    changed = true;
    // 閉じていない出典の末尾は、隠すが、完成するまで一覧には出さない
    if (line !== undefined) collect(line);
    else if (/[）)]$/.test(match)) collect(inline ?? "");
    return "";
  });
  // 「出典:」の前置きが無く、ファイル名だけの行（例: 06_水環境と湧水.md > 主要な湧水地）も表示から除く（利用者にナレッジのファイル名は要らない）
  body = body.replace(
    /^[ \t]*(?:[-+*][ \t]+)?(\d+_[^\n>`]*?\.md(?:[ \t]*>[^\n]*)?)[ \t]*(?:\n|$)/gim,
    (_, line: string) => {
      changed = true;
      collect(line);
      return "";
    },
  );
  if (changed) {
    body = body
      .replace(/[ \t]{2,}/g, " ")
      .replace(/[ \t]+([。、，,.!?！？])/g, "$1")
      .replace(/[（(][ \t]*[）)]/g, "")
      .replace(/[ \t]+$/gm, "")
      .replace(/\n+$/, "");
  }
  body = body.replace(/\uE000(\d+)\uE000/g, (_, index: string) => code[Number(index)]!);
  return { body, sources };
}
