"""自然文の条件を決定的に読む。日付・時刻・安全条件は既存の読み取りを共有する。"""

import re
import unicodedata

from app.schemas.plan import PlanAction
from app.usecases.planning.apply.preferences import apply_action
from app.usecases.planning.core.dates import looks_like_datetime, parse_time_text, sun_times
from app.usecases.planning.read.condition_mentions import CHILD_COUNT_JA, NEG_AFTER_JA, car_mention, safety_mentions
from app.usecases.planning.read.date_proposals import resolve_date
from app.usecases.planning.read.edit_parse import mentioned_activities
from app.usecases.planning.read.preference_mentions import named_effort
from app.usecases.planning.read.request_kind import lunch_request

# (条件キー, 値, 正規表現)。否定を含む表現は句全体で照合し、後ろに打ち消しが続くものは除く
PHRASES = (
    (
        "effort",
        "easy",
        r"体力[にはが]*自信[がはも]*ない|体力[がは]*ない|自信[がは]*ない|疲れやすい|あまり歩けない|歩くの[はが]苦手|ゆるめ|無理なく|年配なので|膝が悪い|疲れない|\beasy\b|\bnot confident\b|\bcan'?t walk much\b",
    ),
    (
        "effort",
        "hard",
        r"体力[はが]ある|体力に自信[がは]ある|もっと歩きたい|しっかり歩く|登りたい|\bactive\b|\bi can walk a lot\b",
    ),
    ("effort", "normal", r"ふつうで|普通に"),
    ("has_car", False, r"車がなくて|車がない|車なし|電車で|バスで|免許がない|公共交通|\bwithout a car\b|\bby train\b"),
    ("has_car", True, r"車で行く|レンタカー|車あり"),
    ("youngest", "elementary_low", r"小学生|子ども連れ|子供連れ|子どもと一緒"),
    ("youngest", "preschool", r"幼児|赤ちゃん"),
    ("has_75plus", True, r"祖父母|高齢の親|75歳以上"),
    ("wheelchair", True, r"車いす"),
    ("pets", True, r"ペット"),
    ("party_size", 1, r"ひとり"),
    ("party_size", 2, r"二人|夫婦"),
    ("weather_mode", "rain", r"雨でも|雨天|屋内で"),
)
NEG_AFTER = re.compile(
    r"^(?:ではない|じゃない|ではなく|じゃなく|でなく|は不要|はなし|はいない|がいない|はいません|は連れない|なし|抜き|は留守番|は連れていかない)"
)


def phrase_matches(text):
    text = unicodedata.normalize("NFKC", text).lower().replace("’", "'")
    return [
        (m, key, value)
        for key, value, pattern in PHRASES
        for m in re.finditer(pattern, text, re.I)
        if not NEG_AFTER.search(text[m.end() :])
        and not NEG_AFTER_JA.search(re.sub(r"\s+", "", text[m.end() :])[:12])
        and not re.search(r"\b(?:not|no)\s*$", text[: m.start()])
    ]


def read_conditions(text, today=None):
    text = unicodedata.normalize("NFKC", text).lower()
    out = {k: v for k, (v, _) in safety_mentions(text).items()}
    car = car_mention(text)
    if car:
        out["has_car"] = car[0]
    existing = set(out)
    for _m, key, value in sorted(phrase_matches(text), key=lambda x: x[0].start()):
        # 安全条件と車の否定は既存リーダーの結果を優先する
        if key not in existing:
            out[key] = value
    named = named_effort(text)
    if named:
        out["effort"] = named
    # 子どもだけの人数や友達の人数から総人数を推測しない
    count = re.fullmatch(r"家族(\d+)人[です。!\s]*", text)
    if count and 1 <= int(count[1]) <= 50:
        out["party_size"] = int(count[1])
    if re.search(r"子ども|子供|娘|息子", text) or CHILD_COUNT_JA.search(text):
        # 「夫婦と小学生2人」の「夫婦」は総人数ではない
        out.pop("party_size", None)
    if today:
        day = resolve_date(None, text, today)
        if day:
            out["visit_date"] = day.isoformat()
        times = parse_time_text(text, sun_times(day or today))
        if times:
            for key, value in zip(("start_time", "end_time"), times):
                if value is not None:
                    out[key] = value
    return out


def condition_only(text, today=None):
    from app.catalog.activity_store import get_planning_data

    if lunch_request(text) or looks_like_datetime(text):
        return False
    remainder = unicodedata.normalize("NFKC", text).lower().replace("’", "'")
    if mentioned_activities(text, get_planning_data()):
        return False
    # 重なる表現（「体力に自信がない」と「自信がない」）が後ろの場所名や動詞まで消さないよう、元の位置でマスクする
    covered = set()
    for m, _, _ in phrase_matches(remainder):
        covered.update(range(m.start(), m.end()))
    remainder = "".join(ch for i, ch in enumerate(remainder) if i not in covered)
    # 条件表以外の内容が残る文は、場所・体験・直し等の既存経路へ渡す
    remainder = re.sub(r"家族\d+人", "", remainder)
    remainder = re.sub(r"です|ます|なので|ので|と一緒|で|と|が|は|に|も|ね|よ|[\s。、,.!！]", "", remainder)
    return bool(read_conditions(text)) and not remainder


def apply_conditions(state, text, today, data, lang="ja"):
    for key, value in read_conditions(text).items():
        # 日付・時刻は today を渡さず、既存の経路に任せる
        current = state.weather_mode if key == "weather_mode" else getattr(state.conditions, key).value
        if current == value:
            continue
        state = apply_action(
            state,
            PlanAction(kind="set_condition", key=key, value=value),
            today=today,
            data=data,
            current_area=None,
            current_slots={},
            lang=lang,
        ).state
    return state


def earlier_end(text, current):
    """時刻のない「早く帰りたい」は、現在の終了条件から1時間早める（下限10時）。"""
    if re.fullmatch(
        r"(?:もっと)?早(?:め|く)(?:に)?(?:帰りたい|終わりたい|切り上げたい)[。！!]*|(?:can we )?(?:finish|end|get back) (?:a bit )?earlier[?!.]*",
        text.strip(),
        re.I,
    ):
        return max((current if current is not None else 17 * 60) - 60, 10 * 60)
    return None
