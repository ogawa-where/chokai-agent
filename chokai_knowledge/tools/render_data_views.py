"""data/ のマスタから、Markdown 中の「データ表示ブロック」を生成する。

値の正本は data/*.json。Markdown には次のマーカーで囲んだ自動生成ブロックだけを置き、手で編集しない。

    <!-- data:begin VIEW -->
    （自動生成）
    <!-- data:end VIEW -->

VIEW は facilities / transport / road / bear / status_safety / status_access / contacts （いずれも SITE-0004 向け）。
値を変えるときは data/*.json を直してから本スクリプトを実行する。`--check` は差分があれば終了コード1。

使い方: python3 tools/render_data_views.py [--check]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TARGETS = ["15_獅子ヶ鼻湿原フィールドガイド.md"]
SITE = "SITE-0004"
CONF = {
    "confirmed": "",
    "reported": "（報告値）",
    "conflicting": "（資料により異なる）",
    "unverified": "（未確認）",
    "not_applicable": "",
}
STATUS = {
    "active": "発令・継続中",
    "scheduled": "予定",
    "ended": "終了",
    "lifted": "解除・期間終了",
    "unknown": "解除・実施の有無が未確認",
    "not_announced": "未公表・発表なし",
    "info": "状況",
    "operating": "運行中",
    "suspended": "運休中",
}


def load(name: str, key: str) -> list[dict]:
    return json.loads((DATA / name).read_text(encoding="utf-8"))[key]


def ids(tv: dict) -> str:
    return "［" + "・".join(tv["sources"]) + "］"


def val(tv: dict | None) -> str:
    if not tv:
        return "―"
    v = tv["value"]
    if v is None:
        s = "未確認"
    elif v is True:
        s = "あり"
    elif v is False:
        s = "なし"
    else:
        s = f"{v}{tv.get('unit', '')}"
    if v is not None:
        s += CONF[tv["confidence"]]
    if tv.get("note"):
        s += f"。{tv['note']}"
    return s + ids(tv)


def stamp(tv: dict) -> str:
    return tv["verified_at"] + (f"（有効期限 {tv['valid_until']}）" if tv.get("valid_until") else "")


def contacts() -> dict[str, dict]:
    out = {}
    for op in load("operators.json", "operators"):
        for c in op["contacts"]:
            out[c["id"]] = {**c, "operator": op["name"]}
    return out


def contact_name(cid: str) -> str:
    """読み手向けの窓口名と電話番号（例：「にかほ市 中島台管理棟（090-8202-2787）」）。

    本文には内部の連絡先 ID（CNT-…）を出さない（答えが ID を写して電話番号を出さなかったため）。
    """
    c = contacts()[cid]
    label = re.sub(r"（[^（）]*）", "", c["label"]).strip()
    op = re.sub(r"^(一般社団法人|株式会社)\s*", "", c["operator"])
    if op.split("／")[0] not in label and not label.startswith(op[:2]):
        label = f"{op} {label}"
    p = c.get("phone")
    return f"{label}（{p['value'] if p and p['value'] else '電話番号未確認'}）"


CID = re.compile(r" ?(CNT-\d{4}) ?")


def expand_ids(text: str) -> str:
    return CID.sub(lambda m: contact_name(m.group(1)), text)


def phone(cid: str) -> str:
    c = contacts()[cid]
    p = c.get("phone")
    num = p["value"] if p and p["value"] else "番号未確認"
    hours = f"（{c['hours']['value']}）" if c.get("hours") else ""
    return f"{c['label']} {num}{hours}"


def view_facilities() -> list[str]:
    rows = ["| 設備 | 項目 | 内容 | 確認日 |", "| --- | --- | --- | --- |"]
    label = {
        "location": "場所",
        "staffed_period": "管理人",
        "hours": "時間",
        "rest_area": "休憩所",
        "exhibits": "展示",
        "on_trail": "遊歩道の途中",
        "winter_closure": "冬期閉鎖",
        "planning_note": "整備計画",
        "fee": "料金",
        "capacity": "台数",
        "large_vehicles": "大型車",
        "english_listing_error": "英語版の表記",
        "available": "有無",
        "coverage": "電波",
        "wheelchair": "車椅子",
    }
    for f in load("facilities.json", "facilities"):
        if f["site_id"] != SITE:
            continue
        name = f["name"]
        if f.get("contact_id"):
            cn = contact_name(f["contact_id"])
            name = cn if name in cn else f"{name}（連絡先 {cn}）"
        for k, tv in f["attributes"].items():
            rows.append(f"| {name} | {label.get(k, k)} | {val(tv)} | {stamp(tv)} |")
            name = "〃"
    return rows


def view_transport() -> list[str]:
    out = []
    for r in load("transport.json", "routes"):
        if SITE not in r["site_ids"]:
            continue
        st = r["status"]
        out.append(
            f"**{r['name']}**（{r['id']}）：{STATUS.get(st['value'], st['value'])}{ids(st)}"
            + (f"。{st['note']}" if st.get("note") else "")
            + f"（確認日 {st['verified_at']}）"
        )
        if "season" in r:
            s = r["season"]
            out.append(
                f"- 運行期間：{s['value']['start']}〜{s['value']['end']}{CONF[s['confidence']]}。{s.get('note', '')}{ids(s)}"
            )
        if "booking" in r:
            b = r["booking"]
            v = b["value"]
            tel = "／".join(phone(c) for c in v["contact_ids"])
            out.append(
                f"- 予約：{'完全予約制' if v['required'] else '予約不要'}、締切 {v['deadline']}、最少 {v['min_passengers']}名、支払 {v['payment']}。予約先 {tel}。{b.get('note', '')}{ids(b)}"
            )
        if "trips" in r:
            t = r["trips"]
            out += [
                "",
                "| 便 | 運行月 | 象潟駅発 | 中島台着 | 中島台発 | 象潟駅着 |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
            for x in t["value"]:
                months = f"{x['months'][0]}〜{x['months'][-1]}月"
                out.append(
                    f"| {x['no']} | {months} | {x['kisakata_dep']} | {x['nakajimadai_arr']} | {x['nakajimadai_dep']} | {x['kisakata_arr']} |"
                )
            out += ["", f"- 便の注意：{t['note']}{ids(t)}（有効期限 {t['valid_until']}）"]
        if "fares" in r:
            f = r["fares"]
            out.append(
                "- 運賃（大人）："
                + "、".join(f"{x['segment']} {x['adult_yen']:,}円" for x in f["value"])
                + f"。{f['note']}{ids(f)}（有効期限 {f['valid_until']}）"
            )
        out.append("")
    return out[:-1]


def notices(types: set[str]) -> list[dict]:
    return [
        n
        for n in load("notices.json", "notices")
        if n["type"] in types and (SITE in n["site_ids"] or "*" in n["site_ids"])
    ]


def notice_line(n: dict) -> str:
    s = f"- **{n['title']}**（{n['id']}、{STATUS[n['status']]}）：{n['summary']}［{'・'.join(n['sources'])}］。確認日 {n['checked_at']}、取り直し {n['recheck']}：{n['check_url']}"
    if n.get("check_contact_id"):
        s += f"／{phone(n['check_contact_id'])}"
    if n.get("agent_guidance"):
        s += f"。応答方針：{n['agent_guidance']}"
    return s


def view_road() -> list[str]:
    return [notice_line(n) for n in notices({"road_closure"})]


def view_bear() -> list[str]:
    return [
        notice_line(n)
        for n in notices(
            {"bear_warning", "bear_advisory", "bear_campaign", "bear_sightings", "bear_forecast", "entry_restriction"}
        )
    ]


SAFETY = {
    "trail_closure",
    "bear_warning",
    "bear_advisory",
    "bear_campaign",
    "bear_sightings",
    "bear_forecast",
    "entry_restriction",
    "volcano",
}


def status_rows(safety: bool) -> list[str]:
    rows = ["| 情報 | 状態 | 確認日 | 取り直す頻度 | 情報源 |", "| --- | --- | --- | --- | --- |"]
    for n in load("notices.json", "notices"):
        if (SITE in n["site_ids"] or "*" in n["site_ids"]) and (n["type"] in SAFETY) == safety:
            rows.append(
                f"| {n['title']}（{n['id']}） | {STATUS[n['status']]}：{n['summary']} | {n['checked_at']} | {n['recheck']} | {n['check_url']} |"
            )
    if not safety:
        for r in load("transport.json", "routes"):
            if SITE in r["site_ids"]:
                st = r["status"]
                rows.append(
                    f"| {r['name']}（{r['id']}） | {STATUS.get(st['value'], st['value'])} | {st['verified_at']} | 毎週 | 2.2 参照 |"
                )
    return rows


def view_status_safety() -> list[str]:
    return status_rows(True)


def view_status_access() -> list[str]:
    return status_rows(False)


def view_contacts() -> list[str]:
    rows = ["| 連絡先 | 電話 | 受付時間・常駐 | 用件 |", "| --- | --- | --- | --- |"]
    for c in contacts().values():
        p = c.get("phone")
        extra = "／".join(val(c[k]) for k in ("hours", "staffed_period") if c.get(k)) or "―"
        rows.append(f"| {c['operator']} {c['label']} | {val(p)} | {extra} | {'、'.join(c['purpose'])} |")
    rows += ["", "緊急時は **119（消防・救急）／110（警察）**。"]
    return rows


VIEWS = {
    "facilities": view_facilities,
    "transport": view_transport,
    "road": view_road,
    "bear": view_bear,
    "status_safety": view_status_safety,
    "status_access": view_status_access,
    "contacts": view_contacts,
}
BLOCK = re.compile(r"(<!-- data:begin (\w+) -->\n)(.*?)(<!-- data:end \2 -->)", re.S)


def render(text: str) -> str:
    def sub(m: re.Match) -> str:
        body = expand_ids("\n".join(VIEWS[m.group(2)]()))
        return (
            f"{m.group(1)}<!-- 自動生成（tools/render_data_views.py）。値は data/*.json を編集すること -->\n"
            f"{body}\n{m.group(4)}"
        )

    return BLOCK.sub(sub, text)


def main(argv: list[str]) -> int:
    changed = []
    for name in TARGETS:
        p = ROOT / name
        old = p.read_text(encoding="utf-8")
        new = render(old)
        if new != old:
            changed.append(name)
            if "--check" not in argv:
                p.write_text(new, encoding="utf-8")
    print(("要再生成: " if "--check" in argv else "更新: ") + (", ".join(changed) or "なし"))
    return 1 if changed and "--check" in argv else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
