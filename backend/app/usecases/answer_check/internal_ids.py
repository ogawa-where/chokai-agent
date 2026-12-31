"""答えに出た内部の ID を、名前に置き換える。"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from app.usecases.answer_check.contact_check import short_label

# 内部の ID（「中島台管理棟（連絡先 CNT-0002）」など）は、名前・電話番号に置き換える
INTERNAL_ID = re.compile(
    r"(?<![A-Za-z0-9-])(?:(?:CNT|SITE|NTC|ACT|SVC|TRN|FAC|OPR|RTE)-\d{3,4}"
    r"|GATE-[A-Z]+-\d+|(?:BIZ|PARK|SAFE|CONS)-\d{2})(?![A-Za-z0-9-])"
)


# 括弧の中で ID に添える語（これと ID だけの括弧は、名前に置き換えるとき括弧ごと外す）
_ID_LABEL = re.compile(r"連絡先|電話|TEL|Tel|tel|ID|番号|窓口|[:：、・／/,\s]")


def _record_name(rec: dict) -> str | None:

    for key in ("name_ja", "name", "label", "title"):
        v = rec.get(key)
        if isinstance(v, dict):
            v = v.get("ja")
        if isinstance(v, str) and v.strip():
            return short_label(v.strip())
    return None


@lru_cache(maxsize=4)
def _internal_id_table(data_dir: str) -> dict[str, tuple[str | None, str | None]]:
    """ID → （表示名, 電話番号）。data/*.json から作る（電話番号は operators.json の窓口だけ）。"""
    from pathlib import Path

    table: dict[str, tuple[str | None, str | None]] = {}

    def walk(o) -> None:
        if isinstance(o, dict):
            i = o.get("id")
            if isinstance(i, str) and INTERNAL_ID.fullmatch(i) and i not in table:
                table[i] = (_record_name(o), None)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    base = Path(data_dir)
    ops_path = base / "operators.json"
    if ops_path.exists():
        ops = json.loads(ops_path.read_text(encoding="utf-8"))
        for op in ops.get("operators", []):
            op_name = re.sub(
                r"^(?:一般社団法人|公益社団法人|NPO法人|特定非営利活動法人|株式会社)\s*", "", op.get("name", "")
            )
            table[op["id"]] = (op_name or None, None)
            for c in op.get("contacts", []):
                label = short_label((c.get("label") or "").replace(" ", "")) or op_name
                if (
                    op.get("kind") == "municipality"
                    and op_name
                    and not label.startswith(op_name)
                    and re.search(r"[課係部室局]$", label)
                ):
                    label = op_name + label
                phone = (c.get("phone") or {}).get("value")
                table[c["id"]] = (label or None, phone if isinstance(phone, str) else None)
    for p in sorted(base.glob("*.json")):
        if p.name == "operators.json" or p.name.endswith("_schema.json"):
            continue
        try:
            walk(json.loads(p.read_text(encoding="utf-8")))
        # 読めない・壊れた JSON は飛ばして、読めるものだけで表を作る
        except (OSError, ValueError):
            continue
    return table


def internal_id_table(settings=None) -> dict[str, tuple[str | None, str | None]]:
    from app.core.settings import get_settings

    return _internal_id_table(str((settings or get_settings()).knowledge_data_dir))


def _paren_around(text: str, start: int, end: int) -> tuple[int, int] | None:
    """[start, end) を囲む同じ行の括弧（開きの位置, 閉じの次の位置）。"""
    line_start = text.rfind("\n", 0, start) + 1
    depth = 0
    p0 = None
    for k in range(start - 1, line_start - 1, -1):
        ch = text[k]
        if ch in "）)":
            depth += 1
        elif ch in "（(":
            if depth == 0:
                p0 = k
                break
            depth -= 1
    if p0 is None:
        return None
    depth = 0
    for k in range(end, len(text)):
        ch = text[k]
        if ch == "\n":
            return None
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            if depth == 0:
                return p0, k + 1
            depth -= 1
    return None


def replace_internal_ids(text: str, table: dict[str, tuple[str | None, str | None]]) -> str:
    """本文の内部 ID（CNT-／SITE-／NTC-／GATE-…）を名前・電話番号に置き換える。

    - 括弧の中（「管理棟（連絡先 CNT-0002）」）: 窓口は電話番号に。電話番号の無い窓口とほかの ID は、
      括弧が ID と添え語だけなら括弧ごと外し、ほかの語もあれば ID だけ外す
    - 地の文: 名前に（窓口は「名前（電話番号）」）。名前の分からない ID は外す
    """
    if INTERNAL_ID.search(text) is None:
        return text
    for m in reversed(list(INTERNAL_ID.finditer(text))):
        s, e = m.start(), m.end()
        name, phone = table.get(m.group(0), (None, None))
        paren = _paren_around(text, s, e)
        if paren is not None:
            p0, p1 = paren
            if phone:
                text = text[:s] + phone + text[e:]
                continue
            inner = text[p0 + 1 : p1 - 1]
            rest = _ID_LABEL.sub("", INTERNAL_ID.sub("", inner.replace(m.group(0), "")))
            if not rest:
                text = text[:p0] + text[p1:]
            else:
                text = text[:s] + text[e:]
                text = re.sub(
                    r"[（(]\s*[、・／/,]\s*|\s*[、・／/,]\s*(?=[）)])", lambda x: x.group(0).strip(" 、・／/,"), text
                )
            continue
        if name:
            if phone:  # 括弧を重ねない（「…管理棟（中島台レクリエーションの森、090-…）」）
                name = name[:-1] + f"、{phone}）" if name.endswith("）") else name + f"（{phone}）"
            text = text[:s] + name + text[e:]
        else:
            text = text[:s] + text[e:]
    return text
