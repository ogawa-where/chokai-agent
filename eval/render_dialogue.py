"""対話の結果（transcripts.jsonl）を人が読む Markdown にする。

    python3 eval/render_dialogue.py <結果ディレクトリ|transcripts.jsonl> --ids L3-JA-NAT-001 --out docs/research/x.md [--title ...]

利用者の発話とアシスタントの返事を全文で並べる。プランのカード（更新したターンだけ）・使ったツール・所要時間を小さく添える。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(path):
    p = Path(path)
    p = p / "transcripts.jsonl" if p.is_dir() else p
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def plan_line(plan):
    if not plan or plan.get("status") != "ok":
        return ""
    slots = " → ".join(
        f"{s.get('start')} {s.get('title') or ''}".strip() for s in plan.get("slots", []) if s.get("title")
    )
    return f"{plan.get('date')}：{slots}"


def render(row, title=None):
    out = [f"## {title or row['id']}", ""]
    previous = None
    for i, t in enumerate(row["turns"], 1):
        say = t.get("input", {}).get("say") or json.dumps(t.get("input", {}).get("act"), ensure_ascii=False)
        tools = ", ".join(x.get("tool") or "" for x in t.get("tools", [])) or "なし"
        out.append(f"**{i}. 利用者**：{say}")
        out.append("")
        answer = (t.get("answer") or "").strip() or "（返事なし）"
        out.append("**アシスタント**：" + answer.replace("\n", "  \n"))
        out.append("")
        meta = f"<sub>ツール：{tools}／{t.get('elapsed_ms', 0) / 1000:.0f}秒"
        plan = t.get("plan") or {}
        if plan and t.get("snapshot_id") != previous and plan_line(plan):
            meta += f"／プラン：{plan_line(plan)}"
        out.append(meta + "</sub>")
        out.append("")
        previous = t.get("snapshot_id")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--ids", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--intro", default="")
    a = ap.parse_args(argv)
    rows = {r["id"]: r for r in load(a.src)}
    parts = [f"# {a.title}" if a.title else "", a.intro]
    parts += [render(rows[i]) for i in a.ids.split(",") if i in rows]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n\n".join(p for p in parts if p) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
