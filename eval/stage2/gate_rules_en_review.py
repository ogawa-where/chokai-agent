"""判定規則103件と確認先31件の英訳を、原文と並べた表にする（人が抜き取りで読む用）。

使い方: backend/.venv/bin/python eval/stage2/gate_rules_en_review.py
出力: eval/stage2/gate_rules_en_review.md（データを直したら作り直す）
数・月・時刻の一致は機械で検査済み（backend の起動時の検査 app.catalog.activity_store.text_en_errors と make validate）。
この表は、意味・言い回し・固有名詞の英語表記を人が確かめるためのもの。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "chokai_knowledge" / "data"
OUT = Path(__file__).with_name("gate_rules_en_review.md")


def _cell(s: str) -> str:
    return (s or "—").replace("|", "\\|").replace("\n", " ")


def main() -> None:
    rules = json.loads((DATA / "gate_rules.json").read_text(encoding="utf-8"))["rules"]
    links = json.loads((DATA / "check_links.json").read_text(encoding="utf-8"))["links"]
    lines = [
        "# 判定規則と確認先の英訳（抜き取り確認用）",
        "",
        "`eval/stage2/gate_rules_en_review.py` で生成（手で直さない）。原文 `text` が正。"
        "数・月・時刻は起動時の検査（`text_en_errors`）で一致を確かめてある。"
        "原文の why が空の規則は英訳も空（—）。",
        "",
        "**公式資料で確認済み**（2026-10-19）：大平 Odaira（Ōdaira）・滝の小屋 Takinokoya・御浜 Ohama・河原宿 Kawarajuku（https://www.tohokukanko.jp/en/attractions/detail_1577.html ）、御浜 Ohama（https://chokaitobishima.com/en/sites/chokai-lake ）、御室 Omuro（https://chokaitobishima.com/en/sites/shinzan-lava-dome-and-volcanic-bombs ）、高瀬峡 Takase Gorge（https://chokaitobishima.com/en/sites/takase-gorge-and-waterfalls ）。",
        "",
        "**未確認のローマ字表記**：手代 Tedai（Teshiro の可能性。公式のふりがなが無く、由利本荘市への問い合わせが必要）、七五三掛 Shimekake（民間サイトのみ。公式資料なし）、大清水 Oshimizu、観音森 Kannonmori、升川 Masukawa、三ノ俣 Sannomata、鶯川 Uguisu、笙ヶ岳 Shogagatake、長坂道 Nagasaka、第五平成 Daigo Heisei（公式の英語表記が見つからない）。",
        "",
        f"## 判定規則（{len(rules)}件）",
        "",
        "| id | what (ja) | what (en) | do (ja) | do (en) | why (ja) | why (en) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rules:
        t, e = r["text"], r.get("text_en") or {}
        lines.append(
            "| "
            + " | ".join([r["id"]] + [_cell(x) for k in ("what", "do", "why") for x in (t[k], e.get(k, ""))])
            + " |"
        )
    lines += ["", f"## 確認先（{len(links)}件）", "", "| id | label (ja) | label (en) |", "| --- | --- | --- |"]
    for link in links:
        lines.append(f"| {link['id']} | {_cell(link['label'])} | {_cell(link.get('label_en', ''))} |")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: rules={len(rules)}, links={len(links)}")


if __name__ == "__main__":
    main()
