"""範囲外の地名・地域（秋田・山形）・火山情報の主張を照合する。"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from app.catalog.contact_book import phone_digits, phone_matches
from app.usecases.answer_check.common import PHONE_NUMBER, phone_norm
from app.usecases.answer_check.turn_types import RegionScope, TurnSources
from app.usecases.text import nfkc

# 範囲外の対象の説明の文を落としたとき、その文に一次情報の確認の案内があれば代わりに添える
OOS_POINTER = "最新の情報は、公式の観光案内など一次情報でご確認ください。"


CONTACT_POINTER = re.compile(r"確認ください|問い合わせ|お問合せ")


# 範囲外の対象（質問の固有名詞がツール結果に無い）の説明を推測で書いたか
_OOS_TERM = re.compile(
    r"((?:[一-龯々〆]+(?:[ヶヵケノ][一-龯々〆]+)*|[ァ-ヺー]{2,})"
    r"(?:山|岳|温泉|湖|沼|滝|神社|寺|まつり|祭り?|島|川|高原|湿原|峠|城|駅|公園|岬|海岸|渓谷|池))"
)


_OOS_GENERIC = {"登山", "温泉", "神社", "お寺", "火山", "雪山", "里山", "本山", "下山", "入山", "開山", "山頂"}


OOS_DECL = re.compile(
    r"対象外|範囲外|(?:含まれ|収録され|載っ)て(?:い|お)?(?:ない|ません)"
    r"|ナレッジ(?:に|では|には)[^。\n]{0,24}(?:ありません|ございません|確認でき(?:ません|ない))"
)


_GEO = re.compile(
    r"[一-龯]{1,3}県|地方|[北南東西中]部|北西|北東|南西|南東|位置|所在|標高|\d+\s*(?:m|メートル)\b"
    r"|山系|連峰|山地|山脈|火山|最高峰|名峰|百名山|として知られ|知られる|有名|にあ(?:る|り)|そびえ"
    r"|[一-龯]{1,5}[市郡村]"
)


DEMONSTRATIVE = re.compile(r"^\s*(?:同山|この山|その山|同地|同所|こちらは|そちらは|当地|当該|同温泉|この温泉)")


def out_of_scope_terms(user_text: str, sources: TurnSources, name_groups) -> list[str]:
    """発話の固有名詞（山・温泉・神社…で終わる語）のうち、ツール結果にも既知の名前にも無いもの。"""
    tools = nfkc(sources.tools)
    known = {n for g in name_groups for n in g}
    out: list[str] = []
    for m in _OOS_TERM.finditer(nfkc(user_text)):
        term = m.group(1)
        if len(term) < 2 or term in _OOS_GENERIC or "鳥海" in term or term in out:
            continue
        if term in tools or term in known or any(term in k for k in known):
            continue
        out.append(term)
    return out


# 地域の取り違え（秋田県の獅子ヶ鼻湿原でのけがに、「山形県側」の通報先＝酒田地区消防本部・山形県警酒田警察署を答えた）
# 県ごとの市町村・地域の名前（組織名の頭に付くもの）と市外局番
PREF_TOWNS = {
    "山形県": ("酒田", "遊佐", "山形", "飛島", "吹浦", "庄内"),
    "秋田県": ("にかほ", "由利本荘", "秋田", "象潟", "矢島", "仁賀保", "本荘", "金浦"),
}


PREF_AREA_CODES = {"山形県": ("0234",), "秋田県": ("0184", "018")}


_ORG_SUFFIX = (
    r"(?:地区消防本部|消防本部|消防署|警察署|県警|町役場|市役所|役場|観光協会|協会|総合支所|支所"
    r"|事務所|診療所|駐在所|振興局)"
)


REGION_EMERGENCY_POINTER = "緊急時は110番・119番へ通報してください。"


VOLCANO_SHISHIGAHANA_NOTE = "（獅子ヶ鼻湿原は、にかほ市の計画でレベル3以上は即時退避とされています）"


EMERGENCY_WORDS = re.compile(r"110|119|救助|救急|通報|怪我|けが|ケガ|負傷|急病|事故|遭難|緊急")


def other_pref(pref: str) -> str:
    return "山形県" if pref == "秋田県" else "秋田県"


@lru_cache(maxsize=4)
def _org_pattern(pref: str) -> re.Pattern:
    towns = "|".join(PREF_TOWNS[pref])
    return re.compile(rf"(?:{towns})[^\s、。，,（）()「」/／|｜・*]{{0,10}}?{_ORG_SUFFIX}")


def plain_tool_strings(tool_texts: list[str]) -> list[str]:
    """ツール結果の本文の文字列（JSON を読んで値の文字列だけ。読めなければそのまま）。"""
    out: list[str] = []

    def walk(v) -> None:
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    for raw in tool_texts:
        try:
            walk(json.loads(raw))
        except (json.JSONDecodeError, TypeError):
            out.append(raw or "")
    return out


def scoped_phones(tool_texts: list[str], pref: str) -> frozenset[str]:
    """ツール結果で「◯◯県側」と書かれた行・表（その見出しの下）にある電話番号。"""
    label, other_label = f"{pref}側", f"{other_pref(pref)}側"
    out: set[str] = set()
    for text in plain_tool_strings(tool_texts):
        under = False
        for line in phone_norm(text).splitlines():
            head = line.lstrip()
            if label in line and other_label not in line:
                under = True
            elif other_label in line or head.startswith(("#", "**")):
                under = False  # 別の県・別の見出し・別の太字の表題
            if under:
                out.update(m.group() for m in phone_matches(line, PHONE_NUMBER))
    return frozenset(out)


def region_violations(sentence: str, region: RegionScope, scoped: frozenset[str] = frozenset()) -> list[str]:
    """対象の場所と別の県の連絡先・組織（「酒田地区消防本部」「0234-…」）を挙げた語句。

    文がその県を明示している（「山形県側では」）か、その県の場所に触れているときは見ない。
    """
    other = other_pref(region.prefecture)
    t = phone_norm(sentence)
    if f"{other}側" in t or re.search(rf"{other}(?:では|の場合)", t):
        return []
    if any(p in t for p in region.other_places):
        return []
    out = [m.group(0) for m in _org_pattern(other).finditer(t)]
    for m in phone_matches(t, PHONE_NUMBER):
        num = m.group(0)
        if num.startswith(PREF_AREA_CODES[other]) or phone_digits(num) in {phone_digits(n) for n in scoped}:
            out.append(num)
    return out


def strip_region_parens(sentence: str, spans: list[str]) -> str:
    """別の県の組織・番号を含む括弧（「119番（酒田地区消防本部）」の括弧）を外す。"""
    out = sentence
    for span in spans:
        out = re.sub(r"[（(][^（）()\n]*?" + re.escape(span) + r"[^（）()\n]*[）)]", "", phone_norm(out))
    return out


# 噴火警戒レベルの言い過ぎ（山麓のプログラムも「レベル3以上で中止」と書いた。
# gate_rules の GATE-VOL-4 は山麓を含む全中止をレベル4以上とする）
_VOL_LEVEL = re.compile(r"レベル\s*([1-5])")


_VOL_EXEMPT = re.compile(r"個別判断|継続|自粛|退避")


def volcano_violations(sentence: str, foothill_stop_level: int | None) -> list[str]:
    """山麓のプログラムの中止を、gate_rules より低いレベルで述べた語句（「レベル3」）。"""
    if not foothill_stop_level:
        return []
    t = nfkc(sentence)
    if "山麓" not in t or "中止" not in t or _VOL_EXEMPT.search(t):
        return []
    return [m.group(0) for m in _VOL_LEVEL.finditer(t) if int(m.group(1)) < foothill_stop_level]


_PLACE = re.compile(r"[一-龯]{1,4}(?:都|道|府|県|市|町|村)(?![長役場民内外])")


def ungrounded_place(sentence: str, sources: str) -> str | None:
    """範囲外の対象を聞かれたターンで、ツール結果・発話に無い市町村・都道府県の名前。"""
    src = nfkc(sources)
    for m in _PLACE.finditer(sentence):
        if m.group(0) not in src:
            return m.group(0)
    return None


def _geo_claim(text: str, sources: str) -> bool:
    """所在地・特徴の言い方があるか。市町村・県の名前は、ツール結果・発話にあるもの（公園側の地名）は数えない。"""
    src = nfkc(sources)
    for m in _GEO.finditer(text):
        word = m.group(0)
        if word.endswith(("県", "市", "郡", "村")) and word in src:
            continue
        return True
    return False


def oos_speculation(sentence: str, terms: list[str], sources: str = "") -> bool:
    """範囲外の対象について、所在地・特徴を述べているか。

    「岩木山は対象外です」は違反にしない。宣言の文では、宣言の語より前（主語側）と、
    対象の名前の直後の括弧の中だけを見る（「…ですが、鳥海山なら〜市の…」の後半は見ない）。
    公園側の地名（ツール結果にある「酒田市」など）は説明に数えない。
    """
    decl = OOS_DECL.search(sentence)
    if decl is None:
        return _geo_claim(sentence, sources)
    head = sentence[: decl.start()]
    for t in terms:  # 名前の直後の括弧（「岩木山（秋田県北西部…）」）
        for m in re.finditer(re.escape(t) + r"\s*[（(]([^）)]*)[）)]", sentence):
            if _geo_claim(m.group(1), sources):
                return True
    head_wo = re.sub(r"[（(][^）)]*[）)]", "", head)
    return _geo_claim(head_wo.replace("鳥海国定公園", ""), sources)


def oos_declaration(terms: list[str]) -> str:
    names = "・".join(terms) if terms else "お尋ねの対象"
    return f"{names}は、鳥海国定公園のナレッジの対象外のため、お答えできません。"
