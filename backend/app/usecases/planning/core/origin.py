"""出発地・到着地の読み取り（地名の解決）と、出発地の問い"""

import re
import unicodedata

from app.schemas.plan import Origin, PlanAction, Question, QuestionOption
from app.usecases.geo.places import search_places
from app.usecases.planning.core.dates import JST
from app.usecases.planning.core.gates import blueline_closed
from app.usecases.planning.core.out_of_area import known_place, outside_origin, refusal, strip_origin_lead
from app.usecases.planning.core.plan_context import PlanContext, active, area_name

EN_ORIGINS = {
    "ORG-0006": "Michi-no-Eki Ouchi",
    "ORG-0001": "Michi-no-Eki Kisakata",
    "ORG-0002": "Michi-no-Eki Chokai",
    "ORG-0003": "Hokodate Visitor Center",
    "ORG-0004": "Apon Nishihama",
    "ORG-0005": "Chokai Raptor Center",
}


# 出発地の問いに並べる道の駅（候補の出発点が増えても問いの選択肢は変えない）
QUESTION_ORIGINS = ("ORG-0006", "ORG-0001", "ORG-0002")
# 出発地の問いに並べる登山口（現在地 → 登山口 → 道の駅の順）。中島台（ORG-0017）は湿原の起点なので入れない
QUESTION_TRAILHEADS = ("ORG-0013", "ORG-0014", "ORG-0015", "ORG-0016")


def fold_kana_drop_michinoeki(text):
    s = unicodedata.normalize("NFKC", text).lower()
    s = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)
    # 「象潟のみちのえき」「象潟の道の駅」も「道の駅象潟」と同じにする（市名の「にかほの道の駅」は、どの駅か決まらないので外さない）
    return re.sub(
        r"(?<!にかほ)(?<!由利本荘)(?<!酒田)の?(?:道の駅|みちのえき|michinoeki)",
        "",
        re.sub(r"[\s「」『』（）()・-]", "", s),
    )


def origin_label(o, lang):
    return o.display_name(lang) if lang == "en" else re.split("「", o.label)[0]


# 出発地を文で言う形（「出発は道の駅象潟だ」「遊佐町の吹浦駅集合です」「道の駅鳥海で」「酒田駅の近くです」）の枠。場所の名前だけを取り出す
_FRAME_HEAD = re.compile(r"^(?:出発(?:地|点)?|スタート(?:地点)?|集合(?:場所)?|始点|起点)(?:は|を|も|が)?")
_FRAME_TAIL = re.compile(
    r"(?:の(?:近く|あたり|周辺|付近))?(?:で(?:お願い(?:します|いたします)?|す|いい(?:です)?|大丈夫(?:です)?|スタート)?|です|だ|にします|にする|にして(?:ください)?|になります|がいい(?:です)?|(?:に)?集合(?:です|だ|します)?|発(?:です|だ)?|スタート(?:です|だ)?)[。.!！]*$"
)


def strip_origin_frame(text):
    """出発地を文で言う形から場所の名前だけを取り出す（枠が無ければそのまま）"""
    plain = text.strip()
    # 「道の駅鳥海で✨」の絵文字を外す
    plain_no_marks = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\uFE0F]+", "", plain).strip()
    stripped = _FRAME_TAIL.sub("", _FRAME_HEAD.sub("", plain_no_marks, count=1), count=1).strip()
    return (
        stripped
        if stripped and stripped != plain and not re.fullmatch(r"[\d\s:年月日時分半午前後]+", stripped)
        else plain
    )


def _coordinate_origin(text: str, lang: str):
    """現在地・地図で選んだ地点（here:緯度,経度 / tap:緯度,経度）を Origin にする。範囲外・読めなければ None。"""
    try:
        lat, lon = map(float, text.split(":", 1)[1].split(","))
        if 37.5 <= lat <= 41.5 and 138.5 <= lon <= 142.5:
            return Origin(
                kind="place" if text.startswith("tap:") else "here",
                label=("Point chosen on the map" if lang == "en" else "地図で選んだ地点")
                if text.startswith("tap:")
                else ("your current location" if lang == "en" else "現在地"),
                lat=lat,
                lon=lon,
            )
    # 緯度経度として読めなければ、解決できないものとして None を返す
    except ValueError:
        pass
    return None


def _station_origin(text: str, n: str, data, lang: str):
    """出発点の候補の名前・別名と照合する。合うものが無ければ None。"""
    for o in data.origins:
        names = [
            o.label,
            re.split("「", o.label)[0],
            *re.findall("「([^」]+)」", o.label),
            EN_ORIGINS.get(o.id, ""),
            o.name_en,
            *o.aliases,
        ]
        if text == o.id or any(n == fold_kana_drop_michinoeki(s) for s in names if s):
            return Origin(
                kind="station",
                ref=o.id,
                label=(
                    (f"{text} ({origin_label(o, lang)})" if lang == "en" else f"{text}（{origin_label(o, lang)}）")
                    if n != fold_kana_drop_michinoeki(origin_label(o, lang))
                    and n
                    in {
                        fold_kana_drop_michinoeki("遊佐"),
                        fold_kana_drop_michinoeki("象潟"),
                        fold_kana_drop_michinoeki("にかほ市"),
                        fold_kana_drop_michinoeki("Sakata"),
                        fold_kana_drop_michinoeki("Yuza"),
                        fold_kana_drop_michinoeki("Kisakata"),
                    }
                    else origin_label(o, lang)
                ),
                lat=o.lat,
                lon=o.lon,
            )
    return None


def _site_origin(text: str, n: str, data, lang: str):
    """場所の名前、無ければ市町村・地域の名前と照合する。合うものが無ければ None。"""
    sites = sorted(data.sites.values(), key=lambda site: site.id)
    matches = [
        site
        for site in sites
        if text == site.id or n in {fold_kana_drop_michinoeki(site.name), fold_kana_drop_michinoeki(site.name_en)}
    ]
    if not matches:
        matches = [
            site
            for site in sites
            if n
            in {
                fold_kana_drop_michinoeki(site.municipality),
                fold_kana_drop_michinoeki(area_name(data, site.area, lang)),
            }
        ]
    if matches:
        # 地域には 1 つの住所が無いので、重心に一番近い既知の点を使い、選ばれた出発地が分かるようその名前を残す
        lat = sum(site.lat for site in matches) / len(matches)
        lon = sum(site.lon for site in matches) / len(matches)
        site = min(matches, key=lambda site: ((site.lat - lat) ** 2 + (site.lon - lon) ** 2, site.id))
        return Origin(
            kind="place",
            ref=site.id,
            label=(f"{text} ({site.display_name(lang)})" if lang == "en" else f"{text}（{site.display_name(lang)}）")
            if n not in {fold_kana_drop_michinoeki(site.name), fold_kana_drop_michinoeki(site.name_en)}
            else site.display_name(lang),
            lat=site.lat,
            lon=site.lon,
        )
    return None


def resolve_place(text, data, lang="ja"):
    # 範囲外と分かっている地名は解決しない
    text = strip_origin_lead(str(text))
    if known_place(text):
        return None
    # 現在地・地図で選んだ地点（here:緯度,経度 / tap:緯度,経度）
    if text.startswith(("here:", "tap:")):
        return _coordinate_origin(text, lang)
    # 「〜から」「from 〜」「〜の自宅」などの飾りを外して名前を取り出す
    text = re.sub(r"^(?:starting |leaving )?from\s+", "", text, flags=re.I)
    text = re.sub(r"(?:から(?:出発|行く)?|より|発)[。.!！]*$", "", text).strip()
    text = strip_origin_frame(text)
    text = re.sub(r"(?:の自宅|の家|\s+home)$", "", text, flags=re.I)
    # 候補の出発点の名前・別名と照合する
    n = fold_kana_drop_michinoeki(text)
    representative = {"鳥海山荘": "ORG-0015", "chokai sanso": "ORG-0015", "にかほ市": "ORG-0010", "nikaho": "ORG-0010"}
    representative = {fold_kana_drop_michinoeki(k): v for k, v in representative.items()}
    if n in representative:
        o = next((o for o in data.origins if o.id == representative[n]), None)
        if o:
            label = (
                f"{text} (near {origin_label(o, lang)})"
                if lang == "en"
                else f"{text}付近（{origin_label(o, lang)}）"
                if "荘" in text
                else f"{text}（{origin_label(o, lang)}）"
            )
            return Origin(kind="station", ref=o.id, label=label, lat=o.lat, lon=o.lon)
    if not n:
        return None
    station = _station_origin(text, n, data, lang)
    if station is not None:
        return station
    # 場所の名前、無ければ市町村・地域の名前と照合する
    site_origin = _site_origin(text, n, data, lang)
    if site_origin is not None:
        return site_origin
    matches = search_places(text, 1, lang, data)
    if matches:
        place = matches[0]
        return Origin(kind="place", ref=place["id"], label=place["label"], lat=place["lat"], lon=place["lon"])
    return None


def origin_context(data, state, now, weather):
    """日付未指定のときは今日として文脈を作る（旅行日は確定しない）"""
    if state.conditions.visit_date.value is None:
        state = state.model_copy(deep=True)
        state.conditions.visit_date.value = now.astimezone(JST).date()
    return PlanContext.build(data, state, now, weather)


def origin_question(st, data, lang="ja", unavailable=False, unknown=None, ctx=None):
    text = "Where will you set off from?" if lang == "en" else "どこから出発しますか？"
    if unavailable:
        text = (
            "I couldn't get your location. Choose a nearby departure point or search for a place."
            if lang == "en"
            else "現在地が分かりませんでした。近くの出発点を選ぶか、場所を検索してください。"
        )
    if unknown is not None:
        text = (
            "I couldn't find that place. Choose a nearby departure point or search for a place."
            if lang == "en"
            else f"「{unknown}」の場所が分かりませんでした。近くの出発点を選ぶか、場所を検索してください。"
        )
    if unknown is not None:
        outside = outside_origin(str(unknown), data, bare=True)
        if outside:
            text = refusal(outside, lang)
    opts = (
        []
        if unavailable
        else [
            QuestionOption(
                label="Current location" if lang == "en" else "現在地",
                action=PlanAction(kind="chip", chip_id="origin:here"),
            )
        ]
    )
    by_id = {o.id: o for o in data.origins}
    # 登山口は、その日に冬期閉鎖で出発地にできないもの（鉾立など）を出さない
    trailheads = [
        by_id[i]
        for i in QUESTION_TRAILHEADS
        if i in by_id
        and not (ctx is not None and (winter_closed_origin(by_id[i], ctx, data) or _trailhead_road_closed(i, ctx)))
    ]
    opts += [
        QuestionOption(label=origin_label(o, lang), action=PlanAction(kind="chip", chip_id="origin:" + o.id))
        for o in trailheads
    ]
    opts += [
        QuestionOption(label=origin_label(o, lang), action=PlanAction(kind="chip", chip_id="origin:" + o.id))
        for o in data.origins
        if o.kind == "michinoeki" and o.id in QUESTION_ORIGINS
    ]
    st.asked = list(dict.fromkeys([*st.asked, "origin"]))
    for option in opts:
        option.answer = option.label
    return Question(key="origin", text=text, options=opts)


# 祓川線・湯ノ台（県道368号）は冬期閉鎖でブルーラインより遅く開く（湯ノ台口は6月上旬）。
# 年ごとの実績が無いので、11月〜5月は出発地の候補から外す
_LATE_OPENING_TRAILHEADS = ("ORG-0014", "ORG-0015")


def _trailhead_road_closed(origin_id, ctx):
    return origin_id in _LATE_OPENING_TRAILHEADS and ctx.day is not None and (ctx.day.month >= 11 or ctx.day.month <= 5)


def winter_closed_origin(origin, ctx, data):
    """冬期閉鎖中のブルーライン沿い（鉾立・山上の地域）にある出発地か。この日は出発地にできない"""
    if origin is None or origin.lat is None or origin.lon is None or ctx.day is None:
        return False
    near = [
        site
        for site in data.sites.values()
        if site.area == "hokodate_blueline" and abs(site.lat - origin.lat) < 0.02 and abs(site.lon - origin.lon) < 0.02
    ]
    return bool(near) and blueline_closed(ctx)


def closed_origin_question(st, closed, data, lang="ja", ctx=None):
    q = origin_question(st, data, lang, ctx=ctx)
    st.asked = [k for k in st.asked if k != "origin"]
    q.text = (
        f"{closed.label} is closed for the winter, so it can't be your starting point that day. Choose another starting point or search for a place."
        if lang == "en"
        else f"{closed.label}は冬期閉鎖のため、この日は出発地にできません。ほかの出発地を選ぶか、場所を検索してください。"
    )
    return q


def is_closed_origin_question(text):
    return bool(
        re.search(
            r"冬期閉鎖のため、この日は出発地にできません|closed for the winter, so it can't be your starting point",
            text or "",
        )
    )


_CHANGE_TAIL = r"する|して|しよう|したい|します|しました|変更|変え|かえ|お願い|替え"
# 出発地のあとに付く語（「鉾立の駐車場」「象潟口の5合目」「遊佐駅 instead」）。名前の照合では外して読み直す
_ORIGIN_NOISE_JA = re.compile(r"(?:の|にある)?(?:駐車場|登山口|[0-9]+合目|五合目|付近|あたり|周辺)$")
_ORIGIN_NOISE_EN = re.compile(r"\s+(?:instead|please|then|now|again|too|today|otherwise)$", re.I)


def stated_origin(text, data, lang="ja"):
    text = re.sub(
        r"(?:^|(?<=[、。,\s]))(?:朝|午前|午後)?\d{1,2}時(?:半|\d{1,2}分)?(?:に|ごろ|頃)?(?=[^、。,\s]+から)", "", text
    )
    text = re.sub(r"(.+?)(?:ってとこ)?泊まってるからそっから", r"\1から", text)
    candidates = [
        (m[1].strip(), False, bool(m[2])) for m in re.finditer(r"([^、。,.!?]{1,160}?)から(出発|行く)?", text)
    ]
    # 「出発地を遊佐駅にして」「スタートは象潟駅に変更」「遊佐駅を出発地に」（から、の無い形）
    candidates += [
        (m[1].strip(), False, True)
        for m in re.finditer(
            rf"(?:出発地|出発点|出発|スタート地点|スタート|始点|起点)(?:を|は|も)?([^、。,.!?]{{1,40}}?)(?:に|へ)(?:{_CHANGE_TAIL})",
            text,
        )
    ]
    candidates += [
        (m[1].strip(), False, True)
        for m in re.finditer(r"([^、。,.!?]{1,40}?)(?:を|は)(?:出発地|出発点|スタート地点|始点)(?:に|へ|として)", text)
    ]
    # 「出発は道の駅象潟だ」「遊佐町の吹浦駅集合です」（から・に の無い形）
    candidates += [
        (strip_origin_frame(m[0]), False, True)
        for m in re.finditer(
            r"(?:出発(?:地|点)?|スタート(?:地点)?|集合(?:場所)?)(?:は|を|も|が)[^、。,.!?]{1,40}", text
        )
    ]
    candidates += [
        (m[1].strip(), False, True)
        for m in re.finditer(r"([^、。,.!?]{1,40}?)(?:に)?集合(?:です|だ|します)?(?=[、。,.!?]|$)", text)
    ]
    candidates += [(m[1].strip(), True, False) for m in re.finditer(r"\bstaying at\s+([^,.!?]+)", text, re.I)]
    candidates += [
        (m[1].strip(), True, False)
        for m in re.finditer(r"\bfrom\s+((?:(?!\bfrom\b).){1,160}?)(?=\bfrom\b|[,.!?]|$)", text, re.I)
    ]
    candidates += [
        (m[1].strip(), True, False)
        for m in re.finditer(
            r"\b(?:start(?:ing)?|departure)\s+(?:point|place|location)\s+(?:to|at|from)\s+([^,.!?]+)", text, re.I
        )
    ]
    for phrase, english, _explicit in sorted(candidates, key=lambda item: not item[2]):
        if re.fullmatch(r"[\d\s:年月日時分半午前後apm.〜～-]+", phrase, re.I):
            continue
        found = _origin_phrase(phrase, english, data, lang)
        if found:
            return found
    return None


def _origin_phrase(phrase, english, data, lang):
    if outside_origin(phrase, data, bare=True):
        return None
    cleaned = _ORIGIN_NOISE_EN.sub("", phrase) if english else _ORIGIN_NOISE_JA.sub("", phrase)
    if cleaned and cleaned != phrase:
        found = _origin_phrase(cleaned, english, data, lang)
        if found:
            return found
    found = resolve_place(phrase, data, lang)
    if found:
        return found
    names = [name for o in data.origins for name in (o.label, re.split("「", o.label)[0], EN_ORIGINS.get(o.id, ""))]
    names += [
        name
        for site in data.sites.values()
        for name in (site.name, site.municipality, area_name(data, site.area, lang))
    ]
    n = fold_kana_drop_michinoeki(phrase)
    for name in sorted(
        set(names), key=lambda name: (-len(fold_kana_drop_michinoeki(name)), fold_kana_drop_michinoeki(name), name)
    ):
        alias = fold_kana_drop_michinoeki(name)
        if alias and (n.startswith(alias) if english else n.endswith(alias)):
            found = resolve_place(name, data, lang)
            if found:
                return found
    return None


def device_origin(st, here, lang):
    if active(st) and st.origin is None and here and 37.5 <= here.lat <= 41.5 and 138.5 <= here.lon <= 142.5:
        st.origin = Origin(
            kind="here",
            label="your current location" if lang == "en" else "現在地",
            lat=here.lat,
            lon=here.lon,
            status="device",
        )


def state_origin_label(origin, data, lang="ja"):
    if lang != "en":
        return origin.label
    if origin.kind == "here":
        return "your current location"
    for candidate in data.origins:
        if candidate.id == origin.ref:
            return origin.label if "(" in origin.label or "（" in origin.label else candidate.display_name(lang)
    if origin.ref in data.sites:
        return (
            origin.label if "(" in origin.label or "（" in origin.label else data.sites[origin.ref].display_name(lang)
        )
    return origin.label


def return_point(state_or_ctx):
    """帰りの行き先。現地解散なら None、それ以外は到着地、未指定なら出発地"""
    origin = state_or_ctx.origin
    if origin is not None and not origin.return_trip:
        return None
    return state_or_ctx.destination or origin


def same_point(a, b):
    """候補の参照または座標が同じ地点か"""
    return bool(a and b and ((a.ref and a.ref == b.ref) or (a.lat == b.lat and a.lon == b.lon)))


def destination_phrase(text):
    """到着の頼みから場所を取り出す。質問・出発の指定は除く"""
    if re.search(r"から|出発|[?？]|ですか|ますか|でしょうか|\b(?:from|can|could|where|would|should)\b", text, re.I):
        return None
    text = text.strip().rstrip("。！!.．")
    patterns = (
        r"(?:到着(?:地)?を|ゴールを)\s*(.+?)に(?:したい(?:です)?|して(?:ください)?)?$",
        r"(?:帰りは|最後は|終わりは|到着(?:地)?は)\s*(.+?)(?:まで(?:送って(?:ください)?)?|に戻りたい|で降ろして|で解散(?:したい)?|に(?:して|したい)?(?:です)?|です)?$",
        r"(.+?)に到着したい(?:です)?$",
        r"(.+?)で終わりたい(?:です)?$",
        r"(.+?)まで送って(?:ください)?$",
        r"\b(?:end at|finish at|drop us at)\s+(.+?)(?:\s+on the way back)?$",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            phrase = match[1].strip()
            # 「ゆっくり」「17時」などは場所ではなく時刻・ペースの言い方
            value = unicodedata.normalize("NFKC", phrase)
            if re.search(
                r"のんびり|ゆっくり|詰めず|ゆったり|(?:^|\s)\d|[\d一二三四五六七八九十〇零]+\s*時|\b(?:[ap]\.?m\.?|o['’]clock)\b",
                value,
                re.I,
            ):
                return None
            return phrase
    return None


def stated_destination(text, data, lang="ja"):
    phrase = destination_phrase(text)
    return resolve_place(phrase, data, lang) if phrase else None


# 範囲外と分かっている地名だけ（未知の固有名詞から範囲外とは推測しない）
OUTSIDE_PLACES = (
    ("北海道", "Hokkaido"),
    ("青森", "Aomori"),
    ("岩手", "Iwate"),
    ("宮城", "Miyagi"),
    ("福島", "Fukushima"),
    ("茨城", "Ibaraki"),
    ("栃木", "Tochigi"),
    ("群馬", "Gunma"),
    ("埼玉", "Saitama"),
    ("千葉", "Chiba"),
    ("東京", "Tokyo"),
    ("神奈川", "Kanagawa"),
    ("新潟", "Niigata"),
    ("富山", "Toyama"),
    ("石川", "Ishikawa"),
    ("福井", "Fukui"),
    ("山梨", "Yamanashi"),
    ("長野", "Nagano"),
    ("岐阜", "Gifu"),
    ("静岡", "Shizuoka"),
    ("愛知", "Aichi"),
    ("三重", "Mie"),
    ("滋賀", "Shiga"),
    ("京都", "Kyoto"),
    ("大阪", "Osaka"),
    ("兵庫", "Hyogo", "Hyōgo"),
    ("奈良", "Nara"),
    ("和歌山", "Wakayama"),
    ("鳥取", "Tottori"),
    ("島根", "Shimane"),
    ("岡山", "Okayama"),
    ("広島", "Hiroshima"),
    ("山口", "Yamaguchi"),
    ("徳島", "Tokushima"),
    ("香川", "Kagawa"),
    ("愛媛", "Ehime"),
    ("高知", "Kochi"),
    ("福岡", "Fukuoka"),
    ("佐賀", "Saga"),
    ("長崎", "Nagasaki"),
    ("熊本", "Kumamoto"),
    ("大分", "Oita", "Ōita"),
    ("宮崎", "Miyazaki"),
    ("鹿児島", "Kagoshima"),
    ("沖縄", "Okinawa"),
    ("札幌", "Sapporo"),
    ("仙台", "Sendai"),
    ("箱根", "Hakone"),
    ("日光", "Nikko", "Nikkō"),
    ("富士山", "Mount Fuji", "Mt Fuji", "Mt. Fuji"),
    ("パリ", "Paris"),
)


def outside_destination(text, data):
    """観光先が既知の範囲外の地名に当たるか。出発地や未知の名前は除く"""
    matches = re.finditer(
        r"(?:^|[、。\s])([^、。\s]{2,30}?)(?:の(?:観光|旅|日帰り)|で(?:観光|遊|過ご|日帰り|一日)|を観光)"
        r"|\b(?:in|around)\s+([A-Za-zÀ-ž]+(?:[. ]+[A-Za-zÀ-ž]+){0,3})",
        text,
        re.I,
    )
    for match in matches:
        place = (match[1] or match[2]).strip()
        for names in OUTSIDE_PLACES:
            for name in names:
                if name.isascii() or name[0].isascii():
                    if re.match(re.escape(name) + r"\b", place, re.I):
                        return True
                elif place in (name, name + "都", name + "道", name + "府", name + "県", name + "市"):
                    return True
    return False


def explicit_origin(text, data, lang="ja"):
    """直しの文の中の出発地。候補の出発点（駅・道の駅など）か「出発」の語があるときだけ。順番の言葉は出発地にしない"""
    if re.search(r"順番|順序|最初|先に|まず|午前は|午後は|\b(?:first|order|start with|begin with)\b", text or "", re.I):
        return None
    found = stated_origin(text, data, lang)
    if found and (
        found.kind == "station"
        or re.search(r"出発|\b(?:start(?:ing)? from|leav(?:e|ing) from|depart|set(?:ting)? off)\b", text, re.I)
    ):
        return found
    return None


def remember_origin(state, texts, data, lang="ja"):
    """読めた出発地を state に保持する（texts は古い発話から渡す）"""
    for text in texts:
        origin = stated_origin(text, data, lang)
        if origin:
            state.origin = origin
    return state
