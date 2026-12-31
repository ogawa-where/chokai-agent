"""観光の固有名詞を補う短い初期プロンプト。"""

JA_NAMES = (
    "鳥海山",
    "五合目",
    "象潟",
    "九十九島",
    "丸池様",
    "元滝伏流水",
    "獅子ヶ鼻湿原",
    "法体の滝",
    "祓川",
    "鉾立",
    "中島台",
    "奈曽の白滝",
    "十六羅漢",
    "吹浦",
    "遊佐",
    "にかほ",
    "由利本荘",
    "ねむの丘",
    "あがりこ大王",
    "出つぼ",
    "胴腹滝",
    "玉簾の滝",
    "猿穴",
    "湯ノ台",
    "大平",
    "矢島",
    "鳥海ブルーライン",
)
EN_NAMES = (
    "Mount Chokai",
    "Kisakata",
    "Maruike-sama",
    "Mototaki",
    "Shishigahana Wetland",
    "Hottai Falls",
    "Haraikawa",
    "Hokodate",
    "Yuza",
    "Nikaho",
)


def build_prompt(lang: str) -> str:
    return (
        ("A question about sightseeing around " + ", ".join(EN_NAMES) + ".")
        if lang == "en"
        else "、".join(JA_NAMES) + "の観光の相談です。"
    )
