"""非対応の出発地。対象範囲（bbox）の外にある代表的な地名。"""

import re
import unicodedata

from app.schemas.plan import Decision
from app.usecases.geo.places import search_places

# 表示名、緯度、経度、読み・英語。県名だけの秋田・山形は範囲内も含むため登録しない
PLACES = (
    ("秋田駅", 39.717, 140.130, "あきたえき", "Akita Station"),
    ("秋田市", 39.720, 140.103, "あきたし", "秋田市内", "Akita City"),
    ("秋田空港", 39.616, 140.219, "あきたくうこう", "Akita Airport"),
    ("横手", 39.313, 140.566, "よこて", "Yokote"),
    ("大曲", 39.465, 140.476, "おおまがり", "Omagari"),
    ("能代", 40.212, 140.027, "のしろ", "Noshiro"),
    ("男鹿", 39.886, 139.848, "おが", "Oga"),
    ("山形市", 38.255, 140.340, "やまがたし", "山形市内", "Yamagata City"),
    ("鶴岡", 38.728, 139.826, "つるおか", "Tsuruoka"),
    ("新庄", 38.765, 140.301, "しんじょう", "Shinjo"),
    ("仙台", 38.268, 140.869, "せんだい", "Sendai"),
    ("盛岡", 39.702, 141.154, "もりおか", "Morioka"),
    ("東京", 35.681, 139.767, "とうきょう", "Tokyo"),
    ("大館", 40.272, 140.564, "おおだて", "Odate"),
    ("湯沢", 39.164, 140.495, "ゆざわ", "Yuzawa"),
    ("角館", 39.596, 140.570, "かくのだて", "Kakunodate"),
    ("田沢湖", 39.701, 140.730, "たざわこ", "Tazawako"),
    ("北秋田", 40.226, 140.370, "きたあきた", "Kitaakita"),
    ("青森", 40.822, 140.747, "あおもり", "Aomori"),
    ("八戸", 40.512, 141.488, "はちのへ", "Hachinohe"),
    ("弘前", 40.603, 140.464, "ひろさき", "Hirosaki"),
    ("新潟", 37.912, 139.061, "にいがた", "Niigata"),
    ("福島", 37.754, 140.460, "ふくしま", "Fukushima"),
    ("天童", 38.362, 140.378, "てんどう", "Tendo"),
)


def fold_kana_squeeze_space(text):
    text = unicodedata.normalize("NFKC", text).lower()
    text = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)
    return re.sub(r"\s+", " ", text).strip()


def known_place(text):
    text = fold_kana_squeeze_space(text)
    for label, _lat, _lon, *aliases in PLACES:
        for alias in sorted((label, *aliases), key=len, reverse=True):
            name = fold_kana_squeeze_space(alias)
            # 英語は語境界、日本語は文節境界。地元の施設名中の文字列には当てない。
            pattern = (
                r"(?<![a-z])" + re.escape(name) + r"(?![a-z])"
                if name.isascii()
                else r"(?:^|[\s、。「]|出発地[はを]|から)"
                + re.escape(name)
                + r"(?=$|市内|市|駅|空港|から|です|に|へ|の|発|[\s、。！」])"
            )
            if re.search(pattern, text):
                return label
    return None


# 出発地の答えの頭の相づち・理由（「じゃあ象潟駅」「現在位置わからんから道の駅象潟で」）。場所の名前に数えない
_LEAD_WORDS = re.compile(
    r"^(?:(?:それじゃあ|それなら|じゃあ|じゃ|では|えっと|ええと|あの|うーん|やっぱり|やはり|とりあえず|まあ)[、,\s]*)+"
)
_LEAD_REASON = re.compile(
    r"^.*?(?:わから(?:ん|ない)|分から(?:ん|ない)|知らない|ないの?で?)(?:から|ので|けど)[、,\s]*(?=.{2,})"
)


def strip_origin_lead(text):
    """出発地を言う文の頭の相づち・理由を外す（外した残りが無ければそのまま）。"""
    stripped = _LEAD_WORDS.sub("", _LEAD_REASON.sub("", text.strip(), count=1), count=1).strip()
    return stripped or text.strip()


def outside_origin(text, data=None, *, bare=False):
    """出発の文脈または出発地への回答に限って判定する。"""
    if not bare and not re.search(r"から|出発|\b(?:from|depart|starting point|origin)\b", text, re.I):
        return None
    text = strip_origin_lead(text)
    known = known_place(text)
    if known:
        return known
    match = re.search(r"([^\s、。「」]{2,40}?(?:駅|市|空港))(?:内)?(?:から|です|に|$)", text)
    if match:
        place = re.sub(r"^.*?出発(?:地|場所)?[はをも]", "", match[1])
        if re.search(r"(?<=..)[にをがは](?=.{2,}(?:駅|市|空港)$)", place):
            return None  # 「最後に道の駅」：前の語が助詞でつながった文の一部で、場所の名前ではない
        if not search_places(place, data=data):
            return place
    return None


def refusal(place, lang="ja"):
    if lang == "en":
        return f"Departures from {place} are not supported. This app plans only within the Mount Chokai area (around Yurihonjo, Nikaho, Yuza and Sakata). Choose a starting point within this area (current location, roadside station, station, etc.)."
    return f"{place}からの出発には対応していません。このアプリは鳥海山周辺（由利本荘・にかほ・遊佐・酒田の周辺）の中だけで組みます。範囲内の出発地（現在地・道の駅・駅など）を選んでください"


def rejected_plan(shown, place, lang="ja"):
    """行程・条件を保った条件返答。変更の記録は作らない。"""
    payload = shown.model_copy(deep=True)
    payload.change_note = None
    if payload.status == "ok":
        # 前のターンの直しの返事・案のボタン（日付の候補など）は、この返事の下に残さない
        payload.edit_result = None
        payload.question = None
    payload.decisions = [d for d in payload.decisions if d.key != "out_of_area_origin"]
    payload.decisions.append(Decision(key="out_of_area_origin", text=refusal(place, lang)))
    return payload
