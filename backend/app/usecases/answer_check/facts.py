"""数字・日付・電話番号・施設名・位置関係の主張を、出典の文章と照合する。"""

from __future__ import annotations

import re
from functools import lru_cache

from app.catalog.contact_book import phone_digits, phone_matches
from app.usecases.answer_check.common import ISO_DATE, PHONE_NUMBER, phone_norm
from app.usecases.text import nfkc

# 共通: 時期の言い方（◯月末・上旬・中旬・下旬・◯月〜◯月）

_PERIOD = re.compile(r"(\d{1,2})月(?:の)?(末|上旬|初旬|初め|はじめ|中旬|下旬)")


_MONTH_RANGE = re.compile(r"(\d{1,2})月\s*[〜~～－\-ーから]+\s*(\d{1,2})月")


_MD = re.compile(r"(\d{1,2})月\s*(\d{1,2})日")


_SLASH_MD = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")


_PERIOD_DAYS = {
    "上旬": range(1, 11),
    "初旬": range(1, 11),
    "初め": range(1, 11),
    "はじめ": range(1, 11),
    "中旬": range(11, 21),
    "下旬": range(21, 32),
    "末": range(25, 32),
}


_PERIOD_SYNONYMS = {
    "上旬": ("上旬", "初旬", "初め", "はじめ"),
    "初旬": ("上旬", "初旬", "初め", "はじめ"),
    "初め": ("上旬", "初旬", "初め", "はじめ"),
    "はじめ": ("上旬", "初旬", "初め", "はじめ"),
    "中旬": ("中旬",),
    "下旬": ("下旬", "末"),
    "末": ("末", "下旬"),
}


def period_violations(text: str, sources: str) -> list[str]:
    """時期の言い方のうち、根拠（ツール結果・発話・プラン）に同じ時期が無いもの。

    「10月末」は根拠に「10月末」「10月下旬」か10月25〜31日の日付があればよい。「7月〜9月」は
    両端の月が根拠にあればよい（「7〜9月」の書き方も通す）。
    """
    src = nfkc(sources)
    days: dict[int, set[int]] = {}
    for mo, d in [*_MD.findall(src), *_SLASH_MD.findall(src)]:
        days.setdefault(int(mo), set()).add(int(d))
    for _y, mo, d in ISO_DATE.findall(src):
        days.setdefault(int(mo), set()).add(int(d))

    def has(pattern: str) -> bool:
        return re.search(r"(?<!\d)" + pattern, src) is not None

    out: list[str] = []
    t = nfkc(text)
    for m in _PERIOD.finditer(t):
        mo, word = int(m.group(1)), m.group(2)
        if any(has(f"{mo}月(?:の)?{w}") for w in _PERIOD_SYNONYMS[word]):
            continue
        if days.get(mo, set()) & set(_PERIOD_DAYS[word]):
            continue
        out.append(m.group(0))
    for m in _MONTH_RANGE.finditer(t):
        a, b = int(m.group(1)), int(m.group(2))
        if (has(f"{a}月") or has(rf"{a}\s*[〜~～－\-]\s*{b}月")) and has(f"{b}月"):
            continue
        out.append(m.group(0))
    return out


_COUNT = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d+)\s*(名|人)")


# 施設名から外す語（地名・区域の言い方。施設名の照合にすると誤検出が多い）
_NAME_SKIP_SUFFIX = ("町", "市", "村", "駅", "会場", "中腹", "合目", "山頂")


_NAME_SKIP = {"鳥海山", "出羽富士", "出羽の富士", "秋田富士", "庄内富士", "四季の森", "鳥海温泉"}


@lru_cache(maxsize=4)
def _fact_name_groups(site_names: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    """施設・山小屋・神社などの名前の組（同じ組の別称はどれが根拠にあってもよい）。

    出典: catalog/aliases.json（grep の表記ゆれ辞書）の見出しと別称、data/site_geo.json の場所名
    （「・」「（）」「／」で区切った各部分）。3字未満と地名・区域の言い方は除く。
    """
    from app.catalog.knowledge_store import load_aliases  # crud の辞書を読むだけ（LLM には触れない）

    groups: list[set[str]] = []
    for head, alts in load_aliases().items():
        groups.append({nfkc(head), *(nfkc(a) for a in alts)})
    for name in site_names:
        for part in re.split(r"[・／/（）()「」\s]", nfkc(name)):
            if part:
                groups.append({part})
    out: list[tuple[str, ...]] = []
    for g in groups:
        g = {n for n in g if len(n) >= 3 and n not in _NAME_SKIP and not n.endswith(_NAME_SKIP_SUFFIX)}
        if g:
            out.append(tuple(sorted(g, key=lambda t: (-len(t), t))))
    return tuple(out)


def fact_name_groups(data) -> tuple[tuple[str, ...], ...]:
    groups = _fact_name_groups(tuple(sorted(s.name for s in data.sites.values())))
    pairs = [(s.name, s.display_name("en")) for s in data.sites.values()]
    pairs += [(a.title, a.name("en")) for a in data.activities.values()]
    pairs += [(s.name.get("ja", ""), s.name.get("en", "")) for s in data.lunch_spots.values()]
    # 完全な名前を先に照合し、別の体験との部分一致で許可しない。
    pairs.sort(key=lambda pair: -max(map(len, pair)))
    # 照合の側（name_sources）は NFKC にそろえるので、全角の括弧を含む和名も NFKC の形を組に入れる
    return tuple(tuple(dict.fromkeys((ja, nfkc(ja), *name_variants(ja, parts=False), en))) for ja, en in pairs) + tuple(
        tuple(dict.fromkeys([*g, *(en for ja, en in pairs if ja in g)])) for g in groups
    )


def known_place_names(data) -> str:
    """既知の地名・別名と体験／昼食名の部分。設備などの事実の根拠にはしない。"""
    groups = _fact_name_groups(tuple(sorted(site.name for site in data.sites.values())))
    geographic = re.compile(r"(?:山|岳|峠|原|森|滝|川|池|湖|沼|湿原|海岸|浜|岬|様|伏流水)$")
    names = [name for group in groups if any(geographic.search(n) for n in group) for name in group]
    names += [site.display_name("en") for site in data.sites.values() if geographic.search(site.name)]
    titles = [a.title for a in data.activities.values()]
    titles += [spot.name.get("ja", "") for spot in data.lunch_spots.values()]
    titles += list(getattr(data, "areas", {}).values())
    names += [part for title in titles for part in re.split(r"[・\s]", title) if len(part) >= 3]
    names += [v for title in titles for v in name_variants(title)]
    return "\n".join(names)


_NAME_TAIL = re.compile(r"[\s　]*(?:周遊|散策|見学|体験|ツアー|観光|巡り|めぐり|ウォーク|ハイク|日帰りプラン)$")


_NAME_PAREN = re.compile(r"[\s　]*[（(][^（）()]*[）)]")


def name_variants(title: str, *, parts: bool = True) -> list[str]:
    """名前の照合用の形。NFKC・括弧書きを外した形・周遊などの語尾を外した形、その各部分（3字以上）。"""
    base = nfkc(title)
    forms = {base}
    for f in list(forms):  # noqa: PERF101 - 反復中に forms へ足すので複製が要る
        forms.add(_NAME_PAREN.sub("", f).strip())
    for f in list(forms):  # noqa: PERF101 - 同上
        forms.add(_NAME_TAIL.sub("", f).strip())
    out = set(forms)
    if parts:
        for f in forms:
            out.update(re.split(r"[・／/\s]", f))
    return sorted((v for v in out if len(v) >= 3), key=lambda v: (-len(v), v))


def grounding_violations(
    text: str, *, sources: str, name_sources: str, name_groups: tuple[tuple[str, ...], ...]
) -> list[tuple[str, str]]:
    """電話番号・「◯名／◯人」・施設名が根拠（ツール結果・発話など）に無いものを返す。

    - 電話番号: `\\d{2,4}-\\d{2,4}-\\d{3,4}`（ハイフンの揺れはそろえる）
    - 人数: 「30名」「30人」（名と人は同じ扱い。「1人」「1名」は1人あたりの言い方なので見ない）
    - 施設名: 名前の組のどれか1つが name_sources に出ていればよい
    """
    out: list[tuple[str, str]] = []
    t = phone_norm(text)
    src = phone_norm(sources).replace(",", "")
    canonical_src = re.sub(r"(?<=\d)-(?=\d)", "", src)
    for m in phone_matches(t, PHONE_NUMBER):
        # 根拠側の区切りを除いた数字境界で比較する（番号の部分一致は認めない）。
        if not re.search(r"(?<!\d)" + re.escape(phone_digits(m.group())) + r"(?!\d)", canonical_src):
            out.append(("phone", m.group(0)))
    for m in _COUNT.finditer(t):
        num = m.group(1).replace(",", "")
        if num == "1":
            continue
        if f"{num}名" not in src and f"{num}人" not in src:
            out.append(("count", f"{num}{m.group(2)}"))
    names_src = nfkc(name_sources)
    rest = nfkc(text)
    for group in name_groups:
        hit = next((n for n in group if n in rest), None)
        if hit is None:
            continue
        if not any(n in names_src for n in group):
            out.append(("name", hit))
        for n in group:
            rest = rest.replace(n, "＿")
    return out


# 位置の関係の言い方（「管理棟付近の」「駐車場の隣に」）。ツール結果に無い関係を足していないか。
# 獅子ヶ鼻湿原のトイレを「管理棟付近のトイレ」と書いた回があった（ツール結果は「入口の駐車場脇」だけ）。
# 関係の語の前の名詞（目印）と、文の主題（「◯◯は」）または関係の語のあとの名詞が、
# ツール結果の同じ行・同じ文にそろって出ていなければ根拠が無いとみなす。

_RUN = r"[一-龯々〆ヶヵァ-ヺー]"


_RELATION = re.compile(
    rf"(?<!{_RUN})(?P<anchor>{_RUN}{{2,}}?)(?P<no>の)?(?P<rel>付近|隣|横|近く|向かい|奥|手前)(?![一-龯])"
)


_AFTER_NOUN = re.compile(rf"^(?:に)?(?:ある|の)\s*(?P<noun>{_RUN}{{2,}})")


_TOPIC = re.compile(rf"(?P<noun>{_RUN}{{2,}})(?:は|が|も)")


# 目印にしない語（位置の言い方そのもの・漠然とした語）
_RELATION_SKIP = {"すぐ", "この", "その", "あの", "入口付近", "周辺", "場所", "付近", "近く"}


def _segments(sources: str) -> list[str]:
    """ツール結果を行・文に分ける（JSON の中の改行は \\n のまま入っているので両方で切る）。

    同じ行の続く2文もつないで1つの区切りにする（「**あがりこ女王**：…ブナ。鳥海マリモ観察ポイントの
    近くにあり…」のように、主題と目印が隣り合う2文に分かれるため）。
    """
    text = nfkc(sources).replace("\\n", "\n")
    out: list[str] = []
    for line in text.split("\n"):
        sents = [seg for seg in line.split("。") if seg.strip()]
        out.extend(sents)
        out.extend(a + "。" + b for a, b in zip(sents, sents[1:]))
    return out


# 目印の語の後ろに付く、場所の呼び方の語（「鳥海マリモ観察ポイント」の芯は「鳥海マリモ」）
_ANCHOR_SUFFIX = re.compile(r"(?:観察ポイント|観察地点|観察デッキ|ポイント|エリア|地点|付近|周辺|一帯|入口|前)$")


def _anchor_forms(anchor: str) -> list[str]:
    """目印の語と、その芯の名詞（呼び方の語を外したもの。2文字以上のときだけ）。"""
    out = [anchor]
    core = _ANCHOR_SUFFIX.sub("", anchor)
    if core != anchor and len(core) >= 2:
        out.append(core)
    return out


def _relation_subjects(sentence: str, m: re.Match) -> list[str]:
    """関係の語が修飾する名詞（「管理棟付近の**トイレ**」）と、文の主題（「**トイレ**は」）。"""
    out: list[str] = []
    after = _AFTER_NOUN.match(sentence[m.end() :])
    if after:
        out.append(after.group("noun"))
    topic = _TOPIC.search(sentence[: m.start()])
    if topic:
        out.append(topic.group("noun"))
    return [n for n in out if n != m.group("anchor")]


def relation_violations(sentence: str, sources: str) -> list[str]:
    """根拠の無い位置の関係（「管理棟付近」）の語句。主題が分からない文は見ない（誤検出を避ける）。"""
    t = nfkc(sentence)
    out: list[str] = []
    segs: list[str] | None = None
    for m in _RELATION.finditer(t):
        anchor = m.group("anchor")
        if anchor in _RELATION_SKIP or len(anchor) < 2:
            continue
        subjects = _relation_subjects(t, m)
        if not subjects:
            continue
        if segs is None:
            segs = _segments(sources)
        forms = _anchor_forms(anchor)
        if any(any(a in seg for a in forms) and any(sub in seg for sub in subjects) for seg in segs):
            continue
        out.append(m.group(0))
    return out


def drop_relation_phrase(sentence: str, span: str) -> str | None:
    """位置の関係の語句だけを外す。外せない（文の唯一の場所の言い方）ときは None（文はそのまま残す）。

    - 「管理棟付近のトイレ」→「トイレ」（後ろの名詞を修飾する形）
    - 「入口の駐車場脇、管理棟付近にあります」→「入口の駐車場脇にあります」（並べた形）
    - 「入口（管理棟付近）にあります」→「入口にあります」（括弧の補足）
    """
    t = sentence
    i = t.find(span)
    if i < 0:
        return None
    head, tail = t[:i], t[i + len(span) :]
    if head.endswith("**") and tail.startswith("**"):  # 強調ごと外す（「、**鳥海マリモの近く**にある」）
        head, tail = head[:-2], tail[2:]
    if re.match(r"^\s*[）)]", tail) and re.search(r"[（(]\s*$", head):
        return re.sub(r"[（(]\s*$", "", head) + re.sub(r"^\s*[）)]", "", tail)
    if tail.startswith("の") and _AFTER_NOUN.match(tail):
        return head + tail[1:]
    if re.search(r"[、・,]\s*$", head):
        return re.sub(r"[、・,]\s*$", "", head) + tail
    if re.search(r"[、・]", tail[:1]):  # 「管理棟付近、駐車場脇にあります」
        return head + tail[1:]
    return None
