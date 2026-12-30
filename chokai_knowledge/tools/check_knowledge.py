"""ナレッジ（01〜15編）の行数・節数・出典IDなどを検証する。作業の前後で実行して値を記録する。

- 各編の行数・節数・4,000字超の節・最長行・メタ語行・指示文行
- メタ語行（正当な用法を除外した版）：法令上の「指示」、引用中の「前回調査」、行政用語「従前値」等を除く
- 本文で出典IDかURLを持つ行の割合
- 行内出典IDの解決（本文中の［S…］［N…］が台帳・各編の出典ラベルに実在するか）
- 獅子ヶ鼻湿原の対象節（関連キーワード2回以上、および15編の全節）の meta 注記と2,000字以内
- 15編の本文で、データ表示ブロックの外に「令和8年／2026年」を含む行（最終確認日の行を除く）

使い方: python3 tools/check_knowledge.py   （対象でエラーがあれば終了コード1）
"""

from __future__ import annotations

import glob
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
META = re.compile(r"訂正|本改訂|再監査|前回|従前|指示|本調査で|2026年7月2[78]日の")
LEGIT = re.compile(
    r"職員の指示|管理人の指示|避難指示|委員会指示|監視員の指示|中止を指示|中止指示|指示に従|前回調査|前回運航|前回使用|前回別山域|従前値"
)
INSTR = re.compile(r"てください|しないでください|と答え")
KW = re.compile(r"獅子ヶ鼻|獅子ケ鼻|中島台|出つぼ|あがりこ|鳥海マリモ")
SCOPE = ["02", "03", "04", "06", "07", "08", "09", "10", "11", "15"]
BLOCK = re.compile(r"<!-- data:begin (\w+) -->.*?<!-- data:end \1 -->", re.S)
CITE = re.compile(r"［([^］]*)］")
ID = re.compile(r"^(S\d+|N\d\d-\d{2,3})$")


def main() -> int:
    files = sorted(glob.glob(str(ROOT / "[0-9][0-9]_*.md")))
    texts = {Path(f).name: Path(f).read_text(encoding="utf-8") for f in files}
    labels: set[str] = set(re.findall(r"^\|\s*(S\d+)\s*\|", texts["14_文献サーベイと出典台帳.md"], re.M))
    for t in texts.values():
        if "\n## 出典" in t:
            for lab in re.findall(r"^\s*[-*] ［([^］]+)］", t.split("\n## 出典", 1)[1], re.M):
                labels |= set(lab.split("・"))
    errors: list[str] = []
    body = url = big = secs = 0
    print(f"{'file':30s} 行   節 4000超 最長行 メタ語(全/実) 指示文 未解決ID")
    for name, t in texts.items():
        L = t.split("\n")
        S = re.split(r"\n(?=#{2,3} )", t)
        secs += len(S)
        b = sum(len(s) > 4000 for s in S)
        big += b
        meta_all = [l for l in L if META.search(l)]
        meta_real = [l for l in meta_all if not LEGIT.search(l)]
        head = t.split("\n## 出典")[0]
        unresolved = []
        for m in CITE.finditer(head):
            for part in m.group(1).split("・"):
                if ID.match(part) and part not in labels:
                    unresolved.append(part)
        if name[:2] in SCOPE:
            for l in meta_real:
                errors.append(f"{name}: 作業記録の語が残っている: {l.strip()[:60]}")
            for u in unresolved:
                errors.append(f"{name}: 行内出典IDが出典一覧にない: {u}")
        print(
            f"{name[:30]:30s} {len(L):4d} {len(S):3d} {b:5d} {max(map(len, L)):6d} {len(meta_all):5d}/{len(meta_real):<3d} {sum(bool(INSTR.search(l)) for l in L):6d} {len(unresolved):6d}"
        )
        for l in head.split("\n"):
            if l.strip():
                body += 1
                url += "http" in l or "［S" in l or "［N" in l
        # 獅子ヶ鼻湿原の対象節
        if name[:2] in SCOPE:
            for s in re.split(r"\n(?=#{2,3} )", head):
                first = s.split("\n")[0]
                if not first.startswith("##") or first.startswith("## 未確認") and name[:2] != "15":
                    continue
                target = name[:2] == "15" or len(KW.findall(s)) >= 2
                if not target:
                    continue
                has_body = len(s.strip().split("\n")) > 1
                if name[:2] == "15" and not has_body:
                    continue  # 子節だけを持つ見出し
                if "<!-- meta:" not in s:
                    errors.append(f"{name}: meta なし: {first[:50]}")
                if len(s) > 2000:
                    errors.append(f"{name}: 2,000字超（{len(s)}字）: {first[:50]}")
    print(f"\n全節 {secs} / 4000字超 {big} / 本文で出典IDかURLを持つ行 {url}/{body} ({100 * url / body:.1f}%)")
    for kw in ["0184-43-3230", "090-8202-2787", "象潟合同交通", "26.11ha"]:
        print(kw, sum(kw in t for t in texts.values()), "編")
    print(
        "令和8年/2026年を含む行:",
        sum(bool(re.search("令和8年|2026年", l)) for t in texts.values() for l in t.split("\n")),
    )
    g = BLOCK.sub("", texts["15_獅子ヶ鼻湿原フィールドガイド.md"].split("\n## 出典")[0])
    yl = [l for l in g.split("\n") if re.search("令和8年|2026年", l) and not l.startswith("最終確認日")]
    print("15編 データ表示ブロック外の年度依存行:", len(yl))
    errors += [f"15編: ブロック外の年度依存行: {l[:60]}" for l in yl]
    for e in errors:
        print("ERROR", e)
    print("OK" if not errors else f"NG（{len(errors)}件）")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
