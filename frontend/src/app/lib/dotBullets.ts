// 「・」で始まる行の並び（カタログ・行程の定型回答）は、Markdown では前後の行と1つの段落に潰れて
// 「…あります。 ・A ・B ・C 開館は…」と1行に流れる（実 LLM 確認 2026-12-14）。箇条書きの行にして、
// リストの前後には空行を入れる（空行が無いと直前の行がリストの一部になり、後ろの行が最後の項目に続いてしまう）。
const DOT_BULLET = /^(\s*)・\s*(.*)$/;
export function dotBullets(text: string): string {
  const out: string[] = [];
  let inList = false;
  let inFence = false;
  for (const line of text.split("\n")) {
    if (/^\s*(```|~~~)/.test(line)) inFence = !inFence;
    const m = inFence ? null : DOT_BULLET.exec(line);
    if (m) {
      if (!inList && (out.at(-1) ?? "").trim() !== "") out.push("");
      out.push(`${m[1]}- ${m[2]}`);
      inList = true;
      continue;
    }
    if (inList && line.trim() !== "") out.push("");
    inList = false;
    out.push(line);
  }
  return out.join("\n");
}
