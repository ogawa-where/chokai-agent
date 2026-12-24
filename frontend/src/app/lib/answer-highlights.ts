import type { Element, Root, Text } from "hast";

/** Match displayed text, retaining a mapping back to the original HAST offsets. */
function searchable(value: string, collapse: boolean) {
  let text = "";
  const starts: number[] = [], ends: number[] = [];
  for (let i = 0; i < value.length; i++) {
    if (value[i] === "\u200b") continue;
    const char = collapse && /\s/u.test(value[i]!) ? " " : value[i];
    if (collapse && char === " " && text.endsWith(" ")) {
      ends[ends.length - 1] = i + 1;
    } else {
      text += char;
      starts.push(i);
      ends.push(i + 1);
    }
  }
  return { text, starts, ends };
}

export function rehypeAnswerHighlights(spans: readonly string[] = []) {
  return (tree: Root) => {
    if (!spans.length) return;
    const nodes: { node: Text; parent: Root | Element; start: number; end: number; block: Root | Element }[] = [];
    let plain = "";
    function walk(parent: Root | Element, block: Root | Element) {
      for (const child of parent.children) {
        if (child.type === "text") {
          const start = plain.length;
          plain += child.value;
          nodes.push({ node: child, parent, start, end: plain.length, block });
        } else if (child.type === "element") {
          walk(child, ["p", "li", "blockquote"].includes(child.tagName) ? child : block);
        }
      }
    }
    walk(tree, tree);
    const ranges: { start: number; end: number }[] = [];
    for (const span of spans.slice(0, 3)) {
      if (!span) continue;
      // Saved Markdown slices may include only one side of an emphasis pair.
      // Preserve single markers within words (snake_case, 2*3).
      const displayedSpan = span.replace(/\u200b/g, "").replace(
        /\*\*|__|(?<![\p{L}\p{N}_])[*_]|[*_](?![\p{L}\p{N}_])/gu, "",
      );
      for (const collapse of [false, true]) {
        const source = searchable(plain, collapse);
        const needle = searchable(displayedSpan, collapse).text;
        if (!needle.trim()) break;
        let at = source.text.indexOf(needle);
        while (at !== -1) {
          let start = source.starts[at]!;
          let end = source.ends[at + needle.length - 1]!;
          if (!ranges.some(r => start < r.end && end > r.start)) {
            const first = nodes.find(n => n.end > start && n.start < end);
            if (first) {
              const boundary = nodes.find(n => n.start >= first.end && n.block !== first.block);
              if (boundary) end = Math.min(end, boundary.start);
              // Keep edge punctuation outside, except closing brackets paired
              // with an opening bracket inside the marked range.
              while (start < end && /[\s\p{P}\u200b]/u.test(plain[start]!)) start++;
              const pairs: Record<string, string> = {
                "(": ")", "[": "]", "{": "}", "（": "）", "［": "］", "｛": "｝",
                "「": "」", "『": "』", "【": "】", "〈": "〉", "《": "》", "〔": "〕",
              };
              const stack: string[] = [];
              const balancedClosings = new Set<number>();
              for (let i = start; i < end; i++) {
                const char = plain[i]!;
                if (pairs[char]) stack.push(pairs[char]);
                else if (stack.length && char === stack[stack.length - 1]) {
                  stack.pop();
                  balancedClosings.add(i);
                }
              }
              while (end > start && /[\s\p{P}\u200b]/u.test(plain[end - 1]!) && !balancedClosings.has(end - 1)) end--;
              // A sentence-final stop right after the span goes inside the mark,
              // so it is not left alone outside the highlight.
              if (end > start) {
                let at = end;
                while (plain[at] === "\u200b") at++;
                if (/[。！？]/u.test(plain[at] ?? "") || (/[.!?]/.test(plain[at] ?? "") && (at + 1 >= plain.length || /\s/u.test(plain[at + 1]!)))) end = at + 1;
              }
              if (end > start) ranges.push({ start, end });
            }
            break;
          }
          at = source.text.indexOf(needle, at + 1);
        }
        if (at !== -1) break;
      }
    }
    ranges.sort((a, b) => a.start - b.start);
    for (const { node, parent, start, end } of nodes) {
      const pieces: (Text | Element)[] = [];
      let cursor = 0;
      for (const range of ranges) {
        const from = Math.max(start, range.start) - start;
        const to = Math.min(end, range.end) - start;
        if (from >= to) continue;
        if (from > cursor) pieces.push({ type: "text", value: node.value.slice(cursor, from) });
        pieces.push({ type: "element", tagName: "mark", properties: { className: ["answer-mark"] },
          children: [{ type: "text", value: node.value.slice(from, to) }] });
        cursor = to;
      }
      if (!pieces.length) continue;
      if (cursor < node.value.length) pieces.push({ type: "text", value: node.value.slice(cursor) });
      parent.children.splice(parent.children.indexOf(node), 1, ...pieces);
    }
  };
}
