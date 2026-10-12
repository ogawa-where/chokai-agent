"""activities_seed.json と 08・09・10編（＋05・12編）の本文の突き合わせ（候補の洗い出し）。

体験ごとに、名称・別名から本文の行を拾い、その行に出てくる日付・時刻・金額・人数・日数と
データの値を突き合わせて「データの値が本文の該当行に見当たらない」ものを旗にする。
旗は候補でしかない（表記ゆれ・別の出典の値もある）。直す前に必ず本文を読んで確かめる。

    backend/.venv/bin/python eval/stage2/data_audit.py            # 旗の一覧
    backend/.venv/bin/python eval/stage2/data_audit.py --lines    # 該当行も出す
    backend/.venv/bin/python eval/stage2/data_audit.py ACT-0301   # 1件だけ
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KB = ROOT / "chokai_knowledge"
SEED = KB / "data" / "activities_seed.json"
BOOKS = ["08", "09", "10", "05", "12"]

GENERIC = {"体験", "登山", "日帰り", "見学", "ツアー", "鳥海山", "鳥海", "ガイド", "プログラム",
           "キャンプ場", "海水浴場", "コース", "往復", "散策", "自力", "1泊2日", "にかほ市",
           "遊佐町", "酒田市", "由利本荘市", "レンタサイクル", "鑑賞", "参加", "体験教室"}
# 名称・別名から自動で取る語が広すぎる／狭すぎるものは手で与える
KW_OVERRIDE = {
    "ACT-0203": ["獅子ヶ鼻湿原ガイド", "ジオガイド", "獅子ヶ鼻湿原", "中島台"],
    "ACT-0204": ["中島台スノーハイク", "スノーハイク"],
    "ACT-0303": ["小砂川"],
    "ACT-0306": ["西浜海水浴場", "西浜"],
    "ACT-0311": ["岩ガキ体験", "岩ガキ"],
    "ACT-0503": ["DE スノートレッキング", "DEスノートレッキング", "ＤＥスノートレッキング"],
    "ACT-0507": ["スノーシューハイク", "モンベル"],
    "ACT-0601": ["無料レンタサイクル", "ゆざっとプラザ", "遊楽里", "レンタサイクル"],
    "ACT-0606": ["雪の回廊"],
    "ACT-0804": ["杉沢比山", "比山"],
    "ACT-0809": ["青山本邸"],
    "ACT-0811": ["歴史民俗学習館", "豆払き", "米粉ひき"],
    "ACT-0901": ["滝めぐり", "奈曽の白滝", "ジオガイド", "ガイドの会"],
    "ACT-0902": ["バードウォッチング", "渡り鳥", "探鳥"],
    "ACT-0903": ["猛禽類保護センター", "イヌワシみらい館"],
    "ACT-0904": ["鉾立ビジターセンター", "鉾立VC"],
    "ACT-0907": ["湧水めぐり", "胴腹滝", "釜磯"],
    "ACT-1006": ["鉾立山荘"],
    "ACT-1101": ["SEA TO SUMMIT"],
    "ACT-1104": ["7合目横断", "横断トレッキング"],
    "ACT-0141": ["ロンド", "鳥海登山プログラム"],
    "ACT-0704": ["ロンド", "経産牛"],
    "ACT-0705": ["ロンド", "農業プログラム"],
}
SPLIT = re.compile(r"[\s（）()「」『』・、／/｜|〜~＆&：:＋+]+")


def norm(s: str) -> str:
    """全角数字・記号を半角に、桁区切りのカンマを外す。"""
    s = s.translate(str.maketrans("０１２３４５６７８９：，", "0123456789:,"))
    return re.sub(r"(?<=\d),(?=\d{3})", "", s)


def keywords(a: dict) -> list[str]:
    if a["id"] in KW_OVERRIDE:
        return KW_OVERRIDE[a["id"]]
    words = set()
    for src in [a["name"]["ja"], *(a.get("aliases") or [])]:
        for t in SPLIT.split(src):
            t = t.strip()
            if len(t) >= 3 and t not in GENERIC and not re.fullmatch(r"[\d\s]+", t):
                words.add(t)
    return sorted(words, key=len, reverse=True)


def load_books() -> dict[str, list[str]]:
    out = {}
    for b in BOOKS:
        p = next(KB.glob(f"{b}_*.md"))
        out[b] = p.read_text(encoding="utf-8").splitlines()
    return out


def hits(a: dict, books: dict[str, list[str]]) -> list[tuple[str, int, str]]:
    kws = keywords(a)
    res = []
    for b, lines in books.items():
        for i, ln in enumerate(lines, 1):
            if a["id"] in ln or any(k in ln for k in kws):
                res.append((b, i, ln))
    return res


def md_dates(mmdd: str) -> list[str]:
    """'07-01' or '2026-07-01' → ['7月1日', '7/1']"""
    m = re.search(r"(\d{2})-(\d{2})$", mmdd)
    if not m:
        return []
    mo, d = int(m.group(1)), int(m.group(2))
    return [f"{mo}月{d}日", f"{mo}/{d}"]


def claims(a: dict) -> list[tuple[str, list[str]]]:
    """(フィールド名, 本文で探す表記の候補) の列。"""
    out = []
    for i, w in enumerate(a.get("open_windows") or []):
        for k in ("start", "end"):
            v = w.get(k)
            # 1月1日〜12月31日（通年）は本文に日付で出ないので除く
            if v and not v.endswith(("01-01", "12-31")):
                out.append((f"open_windows[{i}].{k}={v}", md_dates(v)))
    for i, r in enumerate(a.get("operating_hours") or []):
        for k in ("open", "close", "last_entry_deadline"):
            v = r.get(k)
            if v:
                h, m = v.split(":")
                hh = str(int(h))
                forms = [f"{hh}:{m}", f"{h}:{m}"]
                if m == "00":
                    forms += [f"{hh}時"]
                else:
                    forms += [f"{hh}時{int(m)}分", f"{hh}時半" if m == "30" else f"{hh}:{m}"]
                out.append((f"operating_hours[{i}].{k}={v}", forms))
    p = a.get("price") or {}
    for k in ("amount_jpy", "child_amount_jpy", "group_amount_jpy"):
        v = p.get(k)
        if v:
            out.append((f"price.{k}={v}", [f"{v}円", f"{v} 円", f"{v:,}円".replace(",", "")]))
    for c in a.get("additional_costs") or []:
        v = c.get("amount_jpy")
        if v:
            out.append((f"additional_costs={v}({c.get('label', '')[:20]})", [f"{v}円"]))
    c = a.get("capacity") or {}
    for k in ("max_participants", "min_participants_to_run", "guide_ratio_participants_per_guide"):
        v = c.get(k)
        if v:
            out.append((f"capacity.{k}={v}", [f"{v}名", f"{v}人", f"{v}組", f"{v}セット"]))
    b = a.get("booking") or {}
    v = b.get("lead_time_days")
    if v:
        forms = [f"{v}日前"]
        if v == 1:
            forms += ["前日"]
        if v % 7 == 0:
            forms += [f"{v // 7}週間前"]
        if v in (30, 31):
            forms += ["1か月前", "1ヶ月前", "1カ月前", "ひと月前"]
        out.append((f"booking.lead_time_days={v}", forms))
    v = b.get("cutoff_time")
    if v:
        h, m = v.split(":")
        out.append((f"booking.cutoff_time={v}", [f"{int(h)}:{m}", f"{int(h)}時"]))
    v = b.get("opens_at")
    if v:
        out.append((f"booking.opens_at={v}", md_dates(v[:10])))
    for k in ("duration_minutes_min", "duration_minutes_max"):
        v = a.get(k)
        if v:
            h, m = divmod(v, 60)
            forms = [f"{v}分"]
            if h:
                forms += [f"{h}時間{m}分" if m else f"{h}時間"]
                if m == 30:
                    forms += [f"{h}時間半"]
                if m == 0:
                    forms += [f"{h}〜", f"〜{h}"]
            out.append((f"{k}={v}", forms))
    ag = a.get("age_policy") or {}
    for k, v in ag.items():
        if isinstance(v, int):
            out.append((f"age_policy.{k}={v}", [f"{v}歳"]))
    return out


def audit(a: dict, books: dict) -> tuple[list[str], list[tuple[str, int, str]]]:
    hs = hits(a, books)
    text = norm("\n".join(h[2] for h in hs))
    flags = []
    for label, forms in claims(a):
        if not any(norm(f) in text for f in forms):
            flags.append(label)
    return flags, hs


def main(argv: list[str]) -> None:
    show = "--lines" in argv
    only = [x for x in argv if x.startswith("ACT-")]
    acts = json.loads(SEED.read_text(encoding="utf-8"))["activities"]
    books = load_books()
    n_flag = 0
    for a in acts:
        if only and a["id"] not in only:
            continue
        flags, hs = audit(a, books)
        n_flag += len(flags)
        nb = {b: sum(1 for h in hs if h[0] == b) for b in BOOKS}
        print(f"== {a['id']} {a['name']['ja']}  hits={nb}  kw={keywords(a)[:6]}")
        for f in flags:
            print(f"   FLAG {f}")
        if show:
            for b, i, ln in hs:
                print(f"   [{b}:{i}] {ln[:400]}")
    print(f"\n{len(acts)} activities, {n_flag} flags")


if __name__ == "__main__":
    main(sys.argv[1:])
