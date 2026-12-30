"""体験価値の規則下書き。python3 scripts/experience_tag_rules.py [--output FILE]

最終判定ではない。move は体力上限と別で、LLM・人が内容を読んで修正する。
ナラティブ所属だけでは確度を推定せず、12編 §6 の確立ノードに対応する活動を明記する。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

DIMENSIONS = ("view", "learn", "move", "rest", "local", "unique")
HIGHLIGHTS = {"snow", "thaw", "alpine_flower", "autumn_leaves", "salmon_run", "sunrise", "fresh_green", "midsummer"}
# Activity -> established nodes in 12編 §6. Mixed/plausible causality is excluded.
ESTABLISHED_NODES = {
    "ACT-0101": ["NAR-0004#2"],
    "ACT-0102": ["NAR-0004#4"],
    "ACT-0106": ["NAR-0001#2"],
    "ACT-0131": ["NAR-0004#2"],
    "ACT-0203": ["NAR-0001#4", "NAR-0001#5"],
    "ACT-0204": ["NAR-0001#5"],
    "ACT-0205": ["NAR-0001#5"],
    "ACT-0214": ["NAR-0002#2", "NAR-0002#3", "NAR-0002#6"],
    "ACT-0216": ["NAR-0003#2", "NAR-0003#5"],
    "ACT-0308": ["NAR-0005#1"],
    "ACT-0311": ["NAR-0001#7"],
    "ACT-0411": ["NAR-0002#8"],
    "ACT-0502": ["NAR-0001#2"],
    "ACT-0507": ["NAR-0001#5"],
    "ACT-0602": ["NAR-0005#6"],
    "ACT-0802": ["NAR-0004#3"],
    "ACT-0804": ["NAR-0004#5"],
    "ACT-0805": ["NAR-0004#6"],
    "ACT-0901": ["NAR-0001#2"],
    "ACT-0902": ["NAR-0005#2"],
    "ACT-0905": ["NAR-0002#5"],
    "ACT-0907": ["NAR-0001#2", "NAR-0002#3"],
    "ACT-1101": ["NAR-0004#2"],
}


def draft(activity):
    values = dict.fromkeys(DIMENSIONS, 0)
    evidence = {}
    difficulty = str(activity.get("difficulty") or "")
    gain = activity.get("elevation_gain_m") or 0
    category = activity.get("category", "")
    subcategory = activity.get("subcategory", "")
    if difficulty in {"L3", "L4", "L5"} or gain >= 300:
        values["move"] = 2
        evidence["move"] = difficulty if difficulty in {"L3", "L4", "L5"} else str(gain)
    elif (
        difficulty == "L2"
        or category in {"hiking_mountaineering", "lowland_walk", "cycling"}
        or (category == "cycling_drive" and subcategory in {"レンタサイクル", "E-Bike"})
        or (category == "snow" and any(w in subcategory for w in ("ハイク", "トレッキング", "スノーシュー")))
        or any(w in subcategory for w in ("カヌー", "カヤック", "SUP", "乗馬"))
    ):
        values["move"] = 1
        evidence["move"] = subcategory or difficulty
    highlights = sorted(set(activity.get("season_tags", [])) & HIGHLIGHTS)
    nodes = [
        n for n in ESTABLISHED_NODES.get(activity["id"], []) if n.split("#")[0] in activity.get("narrative_ids", [])
    ]
    if highlights or nodes:
        values["unique"] = 1
        evidence["unique"] = {"season_tags": highlights, "established_nodes": nodes}
    if category == "stay_relax":
        values["rest"] = 1
        evidence["rest"] = category
    if category in {"culture_faith", "farm_food"}:
        values["local"] = 1
        evidence["local"] = category
    return {"values": values, "evidence": evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    activities = json.loads((args.root / "chokai_knowledge/data/activities_seed.json").read_text())["activities"]
    result = {"status": "rule_draft", "activities": {a["id"]: draft(a) for a in activities}}
    output = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
