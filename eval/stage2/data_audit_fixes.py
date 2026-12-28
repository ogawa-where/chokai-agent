"""データが正本の本文と食い違う項目（data_audit.py の旗）を activities_seed.json に当てる。

何度流しても同じ結果になる（値を代入するだけ）。
    backend/.venv/bin/python eval/stage2/data_audit_fixes.py
"""
from __future__ import annotations

import json
from pathlib import Path

SEED = Path(__file__).resolve().parents[2] / "chokai_knowledge" / "data" / "activities_seed.json"
TAG = "［2026-10-12 データ監査］"


def note(a: dict, text: str) -> None:
    n = a.get("notes") or ""
    if text not in n:
        a["notes"] = (n + " " if n else "") + TAG + text


def fix_0808(a):
    # 09編 8.2（7月）：年指定の告知で「月日固定として扱わないこと」→ typical の 07-25 を外す
    a["open_windows"] = [w for w in a["open_windows"] if w.get("basis") != "typical"]
    note(a, "例年の 7月25日（typical）を外した。09編 8.2（7月）が「年指定で告知。月日固定として扱わないこと」とするため。2027年の日付は告知を待つ。")


def fix_0804(a):
    # 09編 8.2（8月）：遊佐町公式で確定した上演時刻
    a["operating_hours"] = [{
        "open": "19:00", "close": "22:30",
        "season": "遊佐町公式（09編 8.2 8月）：8月6日 仕組 19:00〜21:30、8月15日 本舞 19:00〜22:30（18:30からお頭舞の奉納）、8月20日 神送り 19:00〜21:30。終了時刻は目安で前後あり。close は最も遅い15日の値",
        "months": None, "closed_rule": None,
    }]
    a["duration_minutes_min"] = 150
    a["duration_minutes_max"] = 240
    note(a, "上演時刻を09編 8.2（遊佐町公式で確定）に合わせた（以前は08編の「報道例で19:00〜22:30」を3晩とも使っていた）。6日・20日は2時間30分、15日はお頭舞から4時間。")


def fix_0205(a):
    # 10編 5.4：象潟駅→中島台 1,800円（〜2026-07-31）→ 2,200円（2026-08-01〜）
    for c in a["additional_costs"]:
        if c["label"].startswith("中島台乗合タクシー 象潟駅→中島台"):
            c["amount_jpy"] = 2200
            if "改定" not in c["note"]:
                c["note"] += "。2026年8月1日の運賃改定後の額（10編 5.4・09編 5.1。改定前は1,800円）"
    note(a, "乗合タクシーの運賃を2026年8月1日改定後の2,200円に直した（10編 5.4）。")


def fix_0303(a):
    # 09編 8.3：現在は 8月1日・8日のみ（7月18日の回は表から除いた）。notes の「09編は3日」は古い
    old = "にかほ市公式（2026年7月23日更新）は8月1日・8日のみを掲載するが、09編 8.3 は7月18日を含む3日を挙げている。"
    new = ("08編 3.1・09編 8.3 とも、にかほ市公式（2026年7月23日更新）に合わせて8月1日・8日のみを載せている"
           "（初稿にあった7月18日の回は一次情報で確認できず除外）。")
    a["notes"] = a["notes"].replace(old, new)
    a["notes"] = a["notes"].replace("confidence を conflicting としたのは開催日の食い違いによる。",
                                    "confidence を conflicting としたのは開催日の食い違い（7月18日の回の有無）による。")


def fix_0701(a):
    # 09編 6.5：「1〜2月 9:30〜17:00」。17:00 は仮置きではなく09編の値
    for r in a["operating_hours"]:
        if r.get("months") == [1, 2]:
            r["season"] = "1〜2月（09編 6.5「1〜2月 9:30〜17:00」）"
    a["notes"] = a["notes"].replace("1〜2月の閉店時刻は未確認。",
                                    "1〜2月は9:30〜17:00（09編 6.5）。休館日は08編の「1月1日のみ」で、09編は未確認とする。")


def fix_1002(a):
    # 08編 8.1・09編 6.5・10編 3章：第3月曜休は「7・8月を除く」。7・8月の行を足して営業にする
    rows = a["operating_hours"]
    if not any(r.get("months") == [7, 8] for r in rows):
        rows.insert(1, {
            "open": "09:00", "close": "21:00", "last_admission": "20:30", "closed_days": [],
            "season": "7・8月（第3月曜も営業。08編 8.1・09編 6.5・10編 3章）", "months": [7, 8],
            "closed_rule": {"weekdays": [], "holiday_shift": None, "closed_ranges": [], "nth_weekdays": [],
                            "extra": [], "open_weekdays_only": None, "unparsed": None},
        })
    rows[0]["closed_rule"]["unparsed"] = (
        "7・8月は第3月曜も営業（7・8月の行で表す）。通常期と冬期（12月1日〜、終了日の記載なし）の境が不明のため months は null")
    note(a, "7・8月は第3月曜も営業する（08編 8.1・09編 6.5・10編 3章）。以前は7・8月の第3月曜を休業と判定していた。")


def fix_1006(a):
    # 05編（山小屋の料金の正本）・10編 3章：オプションの額は公表済み
    a["price"]["note"] = ("有料オプション：毛布1枚1泊50円、布団1組1泊510円（モンベル会員310円）、"
                          "ガス栓100円／1時間以内、シャワー200円／5分（05編・10編 3章）")
    a["additional_costs"] = [
        {"label": "布団 1組1泊", "amount_jpy": 510, "note": "モンベル会員310円（05編）"},
        {"label": "毛布 1枚1泊", "amount_jpy": 50, "note": "05編"},
        {"label": "ガス栓（1時間以内）", "amount_jpy": 100, "note": "05編"},
        {"label": "シャワー（5分）", "amount_jpy": 200, "note": "05編"},
    ]


def fix_1101(a):
    # 12編 2章 F5 の該当例に SEA TO SUMMIT（約32km・標高差最大2,160m）
    a["fitness"] = "F5"
    note(a, "fitness を F4 から F5 に直した（12編の F5 の該当例に SEA TO SUMMIT が挙がる）。")


def fix_1104(a):
    # 12編（保護者同行・同意書）・GATE-AGE-5：15歳未満は保護者同行。junior_high_1（＝小学生まで）では中学生が漏れる
    a["age_policy"]["guardian_required_under"] = "high_school_1"
    a["age_policy"]["note"] = (a["age_policy"]["note"] + "。学年では表せないため、安全側に中学生まで（high_school_1 未満）を保護者同行とする"
                               if "high_school_1" not in a["age_policy"]["note"] else a["age_policy"]["note"])


def fix_0904(a):
    # 08編 7.3・未確認事項18、09編 6.1：開館時間は 9:00〜16:30 で確定（県自然保護課と観光協会が一致）
    a["operating_hours"][0]["season"] = (
        "秋田県自然保護課「自然保護課が所管する（公の施設）の紹介」とにかほ市観光協会2026年ページが一致"
        "（08編 7.3・09編 6.1。他資料の8:30〜17:00／9:30〜16:30は採らない）")
    old = ("confidence を conflicting としたのは開館時間の食い違いによる。にかほ市観光協会の2026年ページは9:00〜16:30とするが、"
           "他資料は8:30〜17:00／9:30〜16:30とし割れており、県営施設としての正式な開館時間は秋田県自然保護課への照会が必要（08編 未確認事項18）。")
    new = ("開館時間は9:00〜16:30で確定（秋田県自然保護課の施設紹介とにかほ市観光協会2026年ページが一致。08編 未確認事項18は"
           "2026年7月27日に大部分が解消）。confidence の conflicting は当初の開館時間の食い違いによるもので、見直しは要判断（data/README.md 2章が例に挙げている）。")
    a["notes"] = a["notes"].replace(old, new)


FIXES = {
    "ACT-1002": fix_1002,
    "ACT-1006": fix_1006,
    "ACT-1101": fix_1101,
    "ACT-1104": fix_1104,
    "ACT-0904": fix_0904,
    "ACT-0701": fix_0701,
    "ACT-0205": fix_0205,
    "ACT-0303": fix_0303,
    "ACT-0808": fix_0808,
    "ACT-0804": fix_0804,
}


def main() -> None:
    doc = json.loads(SEED.read_text(encoding="utf-8"))
    acts = {a["id"]: a for a in doc["activities"]}
    for aid, f in FIXES.items():
        f(acts[aid])
    SEED.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"applied {len(FIXES)} fixes")


if __name__ == "__main__":
    main()
