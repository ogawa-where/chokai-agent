"""場所の書かれていない設備・きまりの質問（「トイレはどこ？」「犬を連れて入れますか」）。

公園全体では答えが場所ごとに違う。公園全体の一覧や一般論で答えると、現地にいる人の役に立たない
（獅子ヶ鼻湿原の評価 S017・S001。ツール結果の07編の山中トイレの表や「公的ルールは確認できない」だけを返した）。

- 表示中のプランがある → プランの場所のことと読み、場所ごとに調べて答える
- プランが無い → 場所ごとの答え（最大4か所）と、公園全体のきまりがあればそれを述べ、どの場所か1つ聞き返す。
  候補の場所はコードが選ぶ（ナレッジの同じ行に「問いの語」と「場所の名前」が出る編の数 → その場所の体験の数。
  行に名前が無ければ見出し・編の題の場所）
- 交通・予約・締切の問い（「乗合タクシーは何時までに予約」）は設備の問いとみなさない（S010）
- 場所の名前でなくても、ナレッジでほぼ1か所の話にしか出ない語（「管理棟」「出つぼ」）があれば、
  その場所を言ったとみなす（associated_place。S020・S023）

候補の場所ごとの検索はコードが先に1回で済ませる（chat_turn の presearch。queries を1本ずつ別に
検索して1つのツール結果にまとめる）。LLM は書くだけ（以前は場所ごとに LLM が search を呼び、
1ターン約25〜55秒かかった）。システムプロンプトの末尾に、結果の読み方と答え方の指示を足す。
先の検索で何も当たらなければ、従来どおり LLM に場所ごとに検索させる（block(presearched=False)）。
聞き返しの1文が本文に無ければ、コードが最後に足す（chat_turn）。
"""
from __future__ import annotations

import logging
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app.core.settings import Settings, get_settings
from app.crud.activity_store import get_planning_data
from app.crud.knowledge_store import corpus_files
from app.schemas.plan import PlanPayload
from app.usecases.answer_check import fact_name_groups

logger = logging.getLogger(__name__)

MAX_CANDIDATES = 4
# 先の検索で、場所ごとに返すヒットの数（4か所×2件。ツール結果の上限 6,000字に収まる量）
PRESEARCH_TOP_K = 2

# 問いの語 → ナレッジの行で探す語（場所が無いと答えが決まらない設備・きまり）
TOPICS: tuple[tuple[str, re.Pattern, str], ...] = (
    ("トイレ", re.compile(r"トイレ|お手洗い|便所|化粧室"), r"トイレ"),
    ("ペット", re.compile(r"ペット|犬|わんこ|ワンちゃん|猫"), r"ペット|犬"),
    ("駐車場", re.compile(r"駐車場|駐車|車を(?:停|止|と)め"), r"駐車場"),
    # 施設の開いている時間の問いだけ（「何時までに予約」「何時の便」は交通・締切の問い。S010）
    ("開館時間", re.compile(r"営業時間|開館|閉館|休館|定休|何時から|何時まで(?!に)|開いて|閉ま(?:る|り|って)"
                         r"|営業して"), r"開館|営業時間|定休|休館"),
    ("売店", re.compile(r"売店|自販機|自動販売機|飲み物を買"), r"売店|自動販売機|自販機"),
    ("水場", re.compile(r"水場|飲み水|飲料水|給水|水道"), r"水場|給水|飲み水|飲料水"),
    ("更衣室・シャワー", re.compile(r"更衣室|シャワー|着替え"), r"更衣室|シャワー"),
    ("携帯の電波", re.compile(r"電波|圏外|携帯(?:が|は)?(?:つなが|使え|入)"), r"電波|圏外"),
    ("入場料", re.compile(r"入場料|入館料|入園料|入山料"), r"入場料|入館料|入園料|入山料"),
)
# 先の検索のクエリ（「◯◯の」に続ける語。無ければ表示名）
_QUERY_PHRASE = {
    "ペット": "ペット・犬の同伴", "開館時間": "開館時間・営業時間", "売店": "売店・自動販売機",
    "携帯の電波": "携帯電話の電波",
}
# 公園全体（場所の名前とみなさない語）
_PARK_WIDE = ("鳥海国定公園", "国定公園", "公園内", "公園の中")
# 発話の地名らしい語（既知の名前に無い場所も「場所を言った」とみなす。answer_check._OOS_TERM と同じ考え方）
_PLACE_LIKE = re.compile(
    r"(?:[一-龯々〆]+(?:[ヶヵケノ][一-龯々〆]+)*|[ァ-ヺー]{2,})"
    r"(?:山|岳|温泉|湖|沼|滝|神社|寺|島|川|高原|湿原|峠|駅|岬|海岸|渓谷|池|牧場|園地|小屋|山荘|ヒュッテ"
    r"|キャンプ場|海水浴場|口|合目|展望台|センター|館)"
)
_PLACE_STOP = {"登山口", "入口", "出口", "窓口", "人口", "火口", "河口", "合目", "開館", "閉館", "休館", "入館", "何合目"}
# プランの相談（場所を聞き返さない。plan_day に任せる）
_PLAN_REQUEST = re.compile(
    r"プラン|日帰り|行きたい|行こうと|出かけ|過ごし|コース|組んで|おすすめ|オススメ|どこに行|どこへ行|予定"
    r"|明日|明後日|あさって|今日|今度の|来週|週末|土曜|日曜|祝日|連休|\d{1,2}月\d{1,2}日"
)
_QUESTION = re.compile(r"[？?]|(?:です|ます|ある|あります|でしょう|できる|いい|よい)か|教えて|知りたい|どこ|ありますか|いけ")
# 設備・きまりの問いではない（交通・予約・締切・時刻の問い）。問いの語があっても場所を聞き返さない
# （実測 S010「乗合タクシーは何時までに予約すれば」を開館時間の問いと読み、無関係な施設の時間を検索した）
_NOT_FACILITY = re.compile(
    r"予約|締切|締め切|〆切|申し?込|最終便|始発|終発|[0-9一二三四五六七八九十]+便|便(?:は|が|の|を|に|で|数|名)"
    r"|バス|タクシー|運行|運航|運休|電車|列車|新幹線|フェリー|定期船|ダイヤ|時刻表|発車|出発|到着|乗り場|までに"
)
# 市町村・地域の語（場所の候補の照合では使わない。「象潟」が「象潟口」「象潟町」に当たる）
_TOWN_WORDS = {"象潟", "矢島", "遊佐", "酒田", "本荘", "仁賀保", "金浦", "吹浦", "鳥海", "鳥海山", "西目", "百宅"}
# 使えない・休止の行（その場所の答えにならない）
_CLOSED = re.compile(r"(?:使用|利用)(?:不可|できません)|営業を?中止|休止")


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


@dataclass
class PlacelessHint:
    """場所の書かれていない質問への指示（システムプロンプトの末尾に足す）。"""

    topic: str
    places: list[str] = field(default_factory=list)
    from_plan: bool = False

    def queries(self) -> list[str]:
        """先の検索のクエリ（場所ごとに1本。自立した短い文）。"""
        phrase = _QUERY_PHRASE.get(self.topic, self.topic)
        return [f"{p}の{phrase}" for p in self.places]

    def block(self, presearched: bool = True, may_search: bool = False) -> str:
        """may_search: 先の検索のあと、ツール無しの生成が空だった（ツールを呼ぼうとした）ときの再生成用。
        先の検索結果を読んだうえで、足りなければ検索してよいことにする。"""
        names = "・".join(self.places)
        if presearched and may_search:
            how = ("場所ごとの検索結果は直前のツール結果にあります。まずそれを読み、足りないときだけ "
                   "search_knowledge で追加の検索をしてよい。その場所の記述だけを根拠にする"
                   "（別の場所の記述を当てはめない）。")
        elif presearched:
            how = ("場所ごとの検索結果は直前のツール結果にあります（これ以上は検索しない）。"
                   "その場所の記述だけを根拠にする（別の場所の記述を当てはめない）。")
        else:
            how = (f"場所ごとに search_knowledge を1回ずつ呼ぶ（queries は「{self.places[0]} {self.topic}」"
                   "の形で1本。同時に呼んでよい）。検索はこの候補の分だけにする。")
        if self.from_plan:
            return (
                "## 場所の書かれていない質問\n"
                f"この質問（{self.topic}）には場所の名前がありません。表示中のプランの場所（{names}）のことと読む"
                "（発話が枠（午前・午後など）を指していれば、その枠の場所だけ）。" + how +
                "場所ごとに1〜2文で出典を添えて答える。ツール結果に無い場所は"
                "「ナレッジでは確認できませんでした」と1行で書く。公園全体の一覧は作らない。"
            )
        return (
            "## 場所の書かれていない質問\n"
            f"この質問（{self.topic}）には場所の名前がなく、答えは場所によって違います。"
            f"候補の場所は {names}。" + how + "答えは次の順で短く書く:\n"
            "1. 公園全体に共通するきまりが検索結果にあれば、それを1文で（無ければ何も書かない）\n"
            "2. 候補の場所ごとに1行（「- 場所: 内容（出典: 編名 > 見出し）」）。記述の無い場所には"
            "触れない（「確認できませんでした」と書かない）\n"
            "3. 最後に1文で、どちらの場所のことかを聞き返す（例:「どちらの場所のことですか？」）\n"
            "公園全体の一覧表は作らない。"
        )

    def clarification(self, lang: str = "ja") -> str:
        """本文に聞き返しが無いときにコードが足す1文（lang="en" は日本語でない発話のターン。lang.py）。"""
        if lang == "en":
            if self.from_plan:
                return "If you mean another place, please tell me its name."
            return (f"Which place do you mean? (e.g., {' / '.join(self.places)}) "
                    "If you tell me the place name, I will look it up in detail.")
        if self.from_plan:
            return "ほかの場所のことでしたら、場所の名前を教えてください。"
        names = "・".join(self.places)
        return f"どちらの場所のことですか？（例: {names}）場所の名前を教えていただければ、詳しくお調べします。"


def topic_of(text: str) -> tuple[str, str] | None:
    """問いの語（表示名, ナレッジで探す語の正規表現）。場所が要る設備・きまりの問いでなければ None。"""
    t = _nfkc(text)
    for label, pattern, kw in TOPICS:
        if pattern.search(t):
            return label, kw
    return None


@lru_cache(maxsize=4)
def _place_terms(names: tuple[str, ...], groups: tuple[tuple[str, ...], ...]) -> frozenset[str]:
    out: set[str] = {n for g in groups for n in g}
    for name in names:
        for part in re.split(r"[・／/（）()「」\s]", _nfkc(name)):
            part = re.sub(r"[0-9]+合目$", "", part)
            if len(part) >= 2:
                out.add(part)
    return frozenset(out)


def known_place_terms(data) -> frozenset[str]:
    names = tuple(sorted([s.name for s in data.sites.values()] + list(data.areas.values())))
    return _place_terms(names, fact_name_groups(data))


def names_place(text: str, data) -> bool:
    """発話・前の会話に場所の名前があるか（既知の名前、または地名らしい語）。公園全体の言い方は数えない。"""
    t = _nfkc(text)
    for w in _PARK_WIDE:
        t = t.replace(w, "")
    if any(term in t for term in known_place_terms(data)):
        return True
    return any(m.group(0) not in _PLACE_STOP for m in _PLACE_LIKE.finditer(t))


def is_placeless_question(user_text: str, history: list[str], data) -> tuple[str, str] | None:
    """場所が要る設備・きまりの問いで、発話にも直前の会話にも場所が無いか。当たれば問いの語を返す。"""
    t = _nfkc(user_text)
    if not user_text or _PLAN_REQUEST.search(t) or not _QUESTION.search(t) or _NOT_FACILITY.search(t):
        return None
    topic = topic_of(user_text)
    if topic is None or names_place(user_text, data):
        return None
    # 場所の名前でなくても、ナレッジでほぼ1か所の話にしか出ない語（「管理棟」「出つぼ」）は、その場所を言ったとみなす
    if associated_place(user_text, data, topic_label=topic[0]) is not None:
        return None
    # 直前のやりとり（利用者の1つ前の発話と、それへの答え）に場所があれば、その場所の話の続き
    if any(names_place(h, data) for h in history[-2:]):
        return None
    return topic


def _site_terms(name: str, groups) -> set[str]:
    parts = {p for p in re.split(r"[・／/（）()「」\s]", _nfkc(name)) if len(p) >= 2}
    parts = {re.sub(r"[0-9]+合目$", "", p) for p in parts}
    parts = {p for p in parts if len(p) >= 2 and p not in _TOWN_WORDS}
    out = set(parts)
    for g in groups:
        if set(g) & parts:
            out |= set(g)
    return out


def _short_name(name: str) -> str:
    """表示・検索用の短い名前（括弧を外す。「中島台レクリエーションの森・獅子ヶ鼻湿原」→「獅子ヶ鼻湿原」）。"""
    base = re.sub(r"[（(][^）)]*[）)]", "", _nfkc(name)).strip()
    if "・" in base:
        parts = [p for p in base.split("・") if p]
        # 「◯◯の森・獅子ヶ鼻湿原」のように後ろが固有の名前のときは後ろ、それ以外は前
        return parts[-1] if parts[0].endswith(("の森", "口")) else parts[0]
    return base


_HEADING = re.compile(r"^(#{1,3})\s+(.*)$")


class _Index:
    """ナレッジの行の索引（lru_cache のキーにするので、同一性で比べる）。"""

    __slots__ = ("rows", "blob")

    def __init__(self, rows: list[tuple[str, str, frozenset, frozenset]]):
        self.rows = tuple(rows)
        self.blob = "\n".join(line for _p, line, _ls, _c in rows)


@lru_cache(maxsize=4)
def _line_index(files: tuple[str, ...], site_names: tuple[tuple[str, str, int], ...],
                groups: tuple[tuple[str, ...], ...]) -> _Index:
    """ナレッジの各行（編, 行, 行に名前の出る場所, 行に無ければ見出し・編の題の場所）。

    15編（獅子ヶ鼻湿原フィールドガイド）の「管理棟」の行のように、行に場所の名前が無くても
    その節・編がその場所の話であることが多い。見出しは近い順（###→##→#）に見て、最初に場所の出たもの。
    """
    terms = {sid: _site_terms(name, groups) for sid, name, _ in site_names}

    def sites_in(text: str) -> frozenset:
        return frozenset(sid for sid, ts in terms.items() if any(t in text for t in ts)) if text else frozenset()

    out: list[tuple[str, str, frozenset, frozenset]] = []
    for path in files:
        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        heads = ["", "", ""]  # #・##・### の見出し
        head_sites = [frozenset(), frozenset(), frozenset()]
        for raw in lines:
            line = _nfkc(raw)
            m = _HEADING.match(line)
            if m:
                level = len(m.group(1)) - 1
                heads[level] = m.group(2)
                head_sites[level] = sites_in(m.group(2))
                for lower in range(level + 1, 3):
                    heads[lower], head_sites[lower] = "", frozenset()
            ctx = next((ss for ss in reversed(head_sites) if ss), frozenset())
            out.append((path, line, sites_in(line), ctx))
    return _Index(out)


def _index_for(data, settings: Settings | None = None):
    s = settings or get_settings()
    files = tuple(str(p) for p in corpus_files(s))
    counts: dict[str, int] = defaultdict(int)
    for a in data.activities.values():
        for sid in a.site_ids:
            counts[sid] += 1
    sites = tuple(sorted((sid, site.name, counts.get(sid, 0)) for sid, site in data.sites.items()))
    return _line_index(files, sites, fact_name_groups(data)), sites


@lru_cache(maxsize=32)
def _ranked_sites(keyword: str, index, site_names: tuple[tuple[str, str, int], ...]) -> tuple[str, ...]:
    """問いの語と場所の名前が同じ行に出る編の数で場所を並べる（同点は体験の数）。

    行に場所の名前が無ければ、その行の見出し・編の題の場所に数える（15編の「水場（飲料水）の有無」の行。S052）。
    """
    pat = re.compile(keyword)
    docs: dict[str, set[str]] = defaultdict(set)
    for path, line, line_sites, ctx in index.rows:
        sites = line_sites or ctx
        if not sites or not pat.search(line) or _CLOSED.search(line):
            continue
        for sid in sites:
            docs[sid].add(path)
    n_act = {sid: n for sid, _, n in site_names}
    ranked = sorted(docs, key=lambda sid: (-len(docs[sid]), -n_act[sid], sid))
    return tuple(ranked)


# 語がほぼ1か所の話にしか出ないとみなす割合と、最低の行数
ASSOC_SHARE = 0.8
ASSOC_MIN_LINES = 5
_TERM_CHAR = re.compile(r"[一-龯々〆ァ-ヺ]")
_KANJI = re.compile(r"[一-龯々〆]")
_KATA = re.compile(r"[ァ-ヺー]")
_HIRA = re.compile(r"[ぁ-ゖ]")
_PARTICLE = set("のはがをにへとでもやかよねさ")
_FOLLOW = set("のはがをにへとでもや")


def _same_class(a: str, b: str) -> bool:
    return bool((_KANJI.match(a) and _KANJI.match(b)) or (_KATA.match(a) and _KATA.match(b)))


def _word_like(t: str, i: int, j: int) -> bool:
    """t[i:j] が語の切れ目で切れているか（漢字・カタカナの続きの途中で切らない。助詞で始まり・終わらない）。"""
    term = t[i:j]
    if term[0] in _PARTICLE or term[-1] in _PARTICLE:
        return False
    if i > 0 and _same_class(t[i - 1], t[i]):
        return False
    if j < len(t) and _same_class(t[j - 1], t[j]):
        return False
    if _HIRA.match(term[-1]) and j < len(t) and (_HIRA.match(t[j]) and t[j] not in _FOLLOW):
        return False  # 「見られます(か)」のような活用の途中
    if _HIRA.match(term[0]) and i > 0 and _HIRA.match(t[i - 1]) and t[i - 1] not in _FOLLOW:
        return False
    return True


@lru_cache(maxsize=256)
def _term_site(term: str, index) -> str | None:
    """ナレッジで term が出る行（場所の分かる行）の ASSOC_SHARE 以上が1か所の話なら、その場所の id。"""
    per_site: dict[str, int] = defaultdict(int)
    n = 0
    for _path, line, line_sites, ctx in index.rows:
        if term not in line:
            continue
        sites = line_sites or ctx
        if not sites:
            continue
        n += 1
        for sid in sites:
            per_site[sid] += 1
    if n < ASSOC_MIN_LINES or not per_site:
        return None
    sid, top = max(per_site.items(), key=lambda kv: (kv[1], kv[0]))
    return sid if top / n >= ASSOC_SHARE else None


def associated_place(user_text: str, data, *, topic_label: str | None = None,
                     settings: Settings | None = None) -> str | None:
    """発話の語のうち、ナレッジでほぼ1か所の話にしか出ない語（設備・見どころ）があれば、その場所の短い名前。

    例: 「管理棟」の行の約9割は獅子ヶ鼻湿原（中島台）の話、「出つぼ」も同じ（S020・S023）。
    語の候補は発話の2〜10文字の部分（漢字かカタカナを含む）。問いの語（「何時から」「水場」など）や
    公園全体の言い方に重なる部分は使わない。長い語を先に見る。
    """
    t = _nfkc(user_text)
    for w in _PARK_WIDE:
        t = t.replace(w, "　" * len(w))
    blocked = [False] * len(t)
    for _label, pattern, _kw in TOPICS:
        for m in pattern.finditer(t):
            for k in range(m.start(), m.end()):
                blocked[k] = True
    try:
        index, _sites = _index_for(data, settings)
    except Exception:  # noqa: BLE001 - ナレッジが読めなければ見ない
        logger.exception("placeless: ナレッジの行を読めなかった")
        return None
    blob = index.blob
    seen: set[str] = set()
    for length in range(min(10, len(t)), 1, -1):
        for i in range(len(t) - length + 1):
            term = t[i:i + length]
            if term in seen or any(blocked[i:i + length]) or not _TERM_CHAR.search(term) \
                    or not _word_like(t, i, i + length):
                continue
            seen.add(term)
            if not re.fullmatch(r"[一-龯々〆ァ-ヺーぁ-ゖ]+", term) or term not in blob:
                continue
            sid = _term_site(term, index)
            if sid is not None and sid in data.sites:
                return _short_name(data.sites[sid].name)
    return None


def candidate_places(keyword: str, data, settings: Settings | None = None,
                     limit: int = MAX_CANDIDATES) -> list[str]:
    """問いの語について、ナレッジに記述のある場所を最大 limit 件（短い名前）。"""
    index, sites = _index_for(data, settings)
    out: list[str] = []
    for sid in _ranked_sites(keyword, index, sites):
        name = _short_name(data.sites[sid].name)
        if name and name not in out:
            out.append(name)
        if len(out) >= limit:
            break
    return out


def plan_places(payload: PlanPayload | None, data, limit: int = MAX_CANDIDATES) -> list[str]:
    """表示中のプランの体験の場所（枠の順。短い名前）。"""
    if payload is None:
        return []
    out: list[str] = []
    for slot in payload.slots:
        act = data.activities.get(slot.activity_id) if slot.activity_id else None
        if act is None:
            continue
        for sid in act.site_ids:
            site = data.sites.get(sid)
            name = _short_name(site.name) if site else ""
            if name and name not in out:
                out.append(name)
    return out[:limit]


def placeless_hint(user_text: str, history: list[str], *, payload: PlanPayload | None = None,
                   settings: Settings | None = None) -> PlacelessHint | None:
    """場所の書かれていない設備・きまりの問いなら、足す指示を返す。違えば None。"""
    s = settings or get_settings()
    try:
        data = get_planning_data(s)
    except Exception:  # noqa: BLE001 - データが読めなければ従来どおり
        logger.exception("placeless: 場所のデータを読めなかった")
        return None
    topic = is_placeless_question(user_text, history, data)
    if topic is None:
        return None
    label, keyword = topic
    places = plan_places(payload, data)
    if places:
        return PlacelessHint(topic=label, places=places, from_plan=True)
    try:
        places = candidate_places(keyword, data, s)
    except Exception:  # noqa: BLE001
        logger.exception("placeless: 候補の場所を選べなかった")
        return None
    if not places:
        return None
    return PlacelessHint(topic=label, places=places)


_ASKS_BACK = re.compile(r"(?:どちら|どこ|どの)[^。\n]{0,30}(?:[？?]|ですか|でしょうか|ください)|教えてください|お知らせください"
                       r"|(?i:\b(?:which|what)\b[^.\n]{0,40}\b(?:place|location|area|spot)\b[^.\n]{0,40}\?"
                       r"|please (?:tell|let) me)")


def asks_back(text: str) -> bool:
    """本文の最後のほうに聞き返しがあるか。"""
    tail = _nfkc(text)[-160:]
    return bool(_ASKS_BACK.search(tail))


__all__ = [
    "PRESEARCH_TOP_K", "PlacelessHint", "associated_place", "asks_back", "candidate_places", "is_placeless_question", "placeless_hint",
    "plan_places", "topic_of",
]
