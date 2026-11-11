"""各編「## 出典」の項目に出典IDを付ける（HANDOVER T3）。

- 項目のURLが 14編の出典台帳（S1〜）に載っていれば、その S 番号（例: ［S22］）
- 載っていなければ編ごとの通し番号（例: ［N15-03］）。台帳にないURLも含む項目は両方（例: ［N15-20・S28］）
既にIDが付いている項目は番号を変えない（再実行しても安定）。本文の行内出典はこのIDを使う。

使い方: python3 tools/label_sources.py 02 03 04 ...   （引数なしは対象10編）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ["02", "03", "04", "06", "07", "08", "09", "10", "11", "15"]
URL = re.compile(r"https?://[^\s)）＞>、，]+")
LABEL = re.compile(r"^(\s*[-*] )［((?:S\d+)|(?:N\d\d-\d{2,3}))(?:・S\d+)*］ ?")
NOTE = ("出典の各項目の先頭の［…］は出典IDです。［S番号］は `14_文献サーベイと出典台帳.md` の台帳番号、"
        "［N編-番号］はこの編に固有の出典です。本文中の［…］はこのIDを指します。")


def norm(url: str) -> str:
    u = unquote(url).strip().rstrip("/.")
    u = re.sub(r"^https?://", "", u)
    return u.split("#")[0].lower()


def ledger() -> dict[str, str]:
    table: dict[str, str] = {}
    text = (ROOT / "14_文献サーベイと出典台帳.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        m = re.match(r"\|\s*(S\d+)\s*\|", line)
        if not m:
            continue
        for u in URL.findall(line):
            table.setdefault(norm(u), m.group(1))
    return table


def label(path: Path, table: dict[str, str]) -> tuple[int, int]:
    text = path.read_text(encoding="utf-8")
    head, sep, src = text.partition("\n## 出典")
    if not sep:
        return 0, 0
    lines = src.split("\n")
    prefix = path.name[:2]
    used = [int(m.group(1)) for m in re.finditer(rf"［N{prefix}-(\d{{2,3}})(?:・S\d+)*］", src)]
    nxt = max(used, default=0) + 1
    s_hits = n_new = 0
    for i, line in enumerate(lines):
        if not re.match(r"\s*[-*] ", line):
            continue
        urls = URL.findall(line)
        unmapped = [u for u in urls if not table.get(norm(u))]
        existing = LABEL.match(line)
        if existing:
            # S番号だけのラベルで、台帳にないURLも含む項目には N 番号を補う
            if existing.group(2).startswith("S") and (unmapped or not urls):
                tag = f"N{prefix}-{nxt:02d}"
                nxt += 1
                n_new += 1
                lines[i] = line.replace("［", f"［{tag}・", 1)
            continue
        ids = []
        for u in urls:
            sid = table.get(norm(u))
            if sid and sid not in ids:
                ids.append(sid)
        if ids:
            s_hits += 1
        if unmapped or not urls:
            ids.insert(0, f"N{prefix}-{nxt:02d}")
            nxt += 1
            n_new += 1
        tag = "・".join(ids)
        lines[i] = re.sub(r"^(\s*[-*] )", rf"\1［{tag}］ ", line, count=1)
    body = "\n".join(lines)
    if NOTE not in body:
        body = body.replace("\n", "\n\n" + NOTE + "\n", 1) if body.startswith("\n") else body
    path.write_text(head + sep + body, encoding="utf-8")
    return s_hits, n_new


def main(argv: list[str]) -> None:
    table = ledger()
    for p in argv or DEFAULT:
        path = next(ROOT.glob(f"{p}_*.md"))
        s, n = label(path, table)
        print(f"{path.name}: S={s} N={n}")


if __name__ == "__main__":
    main(sys.argv[1:])
