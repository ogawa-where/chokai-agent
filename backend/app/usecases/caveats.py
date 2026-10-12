"""ふつうの答え（プランでない答え）に必ず添える安全上の注意を、コードで選ぶ。

評価の抜き取り検証（eval/stage2/fact_audit.md 3章「安全上の注意の抜け」）で、答えに入っていなかった注意:
  S044 一人で早朝に散策 → 早朝・深夜と単独での入山は遠慮（15編 8.1、GATE-SOLO-5）／早朝のクマ
  E02 桑ノ木台湿原 → 携帯電話は圏外（08編 1.4、10編 7.4、GATE-FAC-4）
  D06 竹嶋潟のカヌー → 小学3年生以下は保護者同伴（08編 3.1、GATE-AGE-2）
  E04 飛島に日帰り（10〜3月）→ 1日1航海で島の滞在は約3時間（09編 2.2、GATE-FERRY-2）
  E06 あがりこ大王を訪ねる → 中島台はクマの出る時期（15編 9.1、GATE-BEAR-2）

選び方（LLM は使わない。文は gate_rules.json の what・do をそのまま使い、言い換えない）:
  1. 問いの場所: 場所名・別称（aliases.json）・見どころ（plan_day._AREA_LANDMARKS）・読みで場所を引く。
     無ければ plan_day.area_mention（場所が1つの地域だけ）、placeless.associated_place の順に見る
  2. 問いの行為・話題: 一人・早朝・子ども・カヌー・日帰り・登山・湿原や森・雪・クマ・電波の語
  3. その場所の体験の gating_rule_ids（添える規則）と、行為の語・場所の zone・今の月で規則を選ぶ（CATALOG）
  4. 行く・する話でなければ（歴史・由来・数値だけの問い）出さない
  5. 答えにすでに要点の語があれば出さない（PRESENT）
  6. 段の重い順（stop > caution > check）、同じ段では「問いの語で決まった」→「その場所の規則」→ 一般の順で最大2件
     （同じ系統の規則は1件だけ。クマの BEAR-2 と BEAR-4 を両方は出さない）

クマの規則には、notices.json の秋田県の出没警報・注意報（期間内のもの）を添える（場所が秋田県のとき）。
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import datetime
from typing import Callable

logger = logging.getLogger(__name__)

MAX_CAVEATS = 2
LEVEL_RANK = {"stop": 0, "caution": 1, "check": 2}
OUTDOOR_ZONES = frozenset({"foothill", "mountain", "summit"})
MOUNTAIN_ZONES = frozenset({"mountain", "summit"})


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


# ---------------------------------------------------------------------------
# 問いの語
# ---------------------------------------------------------------------------

# 料金・人数の「1人」（「1人あたり」「大人1人につき」「1人500円」）は一人で行く話ではない
SOLO = re.compile(r"(?:一人|ひとり|独り|1人|単独|ソロ|おひとり)(?!あたり|当たり|につき|分|[0-9]|いくら|何円|ずつ|ひとり)")
EARLY = re.compile(r"早朝|朝早|夜明け|明け方|未明|深夜|夜中|夜間|ご来光|御来光|日の出|夕方|日没|薄暗")
KIDS = re.compile(r"子ども|子供|こども|子連れ|小学生|小学[1-3一二三]年|小[1-3一二三](?:の|と|を|が|は|$)|低学年|幼児|未就学|園児"
                  r"|保育園|幼稚園|キッズ|息子|娘")
PADDLE = re.compile(r"カヌー|カヤック|SUP|サップ|パドル|ボート遊び")
DAYTRIP = re.compile(r"日帰り|その日のうちに|当日中に|日中だけ")
CLIMB = re.compile(r"登山|登頂|山頂|頂上|新山|七高山|ご来光|御来光|登りたい|登る|登れ|登って|登り|縦走|山登り|登拝")
SUMMIT = re.compile(r"山頂|頂上|新山|七高山|登頂|ご来光|御来光|登拝|御室")
NATURE = re.compile(r"湿原|森|沢|渓谷|滝|散策|ハイキング|ハイク|トレッキング|山歩き|自然観察|ブナ|きのこ|キノコ|山菜|林道|遊歩道|木道")
SNOW = re.compile(r"スノーシュー|スノーハイク|雪山|雪上|バックカントリー|山スキー|春スキー|残雪|かんじき|冬山")
BEAR = re.compile(r"熊|クマ|くま(?:が|は|に|の|よけ|鈴)")
SIGNAL = re.compile(r"電波|圏外|携帯(?:電話)?(?:が|は|の)?(?:つなが|使え|入|通じ)|スマホ(?:が|は)?(?:つなが|使え)|通信")
# 行く・する話か（行為の相談・可否・注意の問い）
DOING = re.compile(
    r"行きたい|行って|行く|行け|行き|訪ね|訪れ|歩き|歩く|歩け|散策|登|ハイク|トレッキング|見に|借り|乗り|乗れ|体験"
    r"|参加|日帰り|泊ま|宿泊|入山|入れ|キャンプ|泳|したい|やりたい|予定|プラン|計画|つもり|大丈夫|危な|安全"
    r"|できますか|できる\?|どうすれば|注意|気をつけ|気を付け|出かけ|出掛け|遊び|渡り|渡る"
)
# 話の中心が歴史・由来・名前など（行く・する話ではない）
HISTORY = re.compile(r"歴史|由来|伝説|成り立ち|語源|起源|いわれ|謂れ|名前の意味|何年前|いつ頃|いつごろ|誰が|ゆかり|祭神|創建|開山")
# 歴史の語があっても、これがあれば行く話とみなす
STRONG_DOING = re.compile(r"たい|予定|つもり|行く|行って|行き|計画|プラン|日帰り|泊ま|大丈夫|注意|気をつけ|気を付け")


@dataclass(frozen=True)
class Caveat:
    rule_id: str
    level: str  # stop|caution|check
    what: str
    do: str
    why: str = ""
    link_label: str | None = None
    link_url: str | None = None
    note: str | None = None  # 随時情報（クマの警報・注意報）
    source: str = ""

    def text(self, lang: str = "ja") -> str:
        """規則の文（言い換えない）。lang="en"（日本語でない発話のターン）は確認先の書き方だけ英語にする。"""
        parts = [f"{self.what.rstrip('。')}。", f"{self.do.rstrip('。')}。"]
        if self.note:
            parts.append(f"{self.note.rstrip('。')}。")
        body = "".join(parts)
        if self.link_url:
            label = (self.link_label or "").strip()
            if lang == "en":
                body += f" (Check: {label + ' ' if label else ''}{self.link_url})"
            else:
                body += f"（確認先: {label + ' ' if label else ''}{self.link_url}）"
        return body


@dataclass
class _Ctx:
    question: str
    month: int
    day: Date
    sites: list = field(default_factory=list)  # activity_store.Site
    site_rules: frozenset[str] = frozenset()
    solo: bool = False
    early: bool = False
    kids: bool = False
    paddle: bool = False
    daytrip: bool = False
    climb: bool = False
    summit: bool = False
    nature: bool = False
    snow: bool = False
    bear: bool = False
    signal: bool = False

    @property
    def zones(self) -> set[str]:
        return {s.zone for s in self.sites}

    @property
    def outdoor(self) -> bool:
        """山・山麓の屋外の話か（場所の zone、場所が無ければ登山・自然の語）。"""
        if self.sites:
            return bool(self.zones & OUTDOOR_ZONES)
        return self.climb or self.nature or self.snow

    @property
    def island(self) -> bool:
        return "island" in self.zones


# ---------------------------------------------------------------------------
# 規則の選び方（id → 条件。条件は (当たるか, 問いの語で決まったか)）
# ---------------------------------------------------------------------------

Trigger = Callable[[_Ctx, object], tuple[bool, bool]]


def _months_ok(rule, month: int, months: tuple[int, ...] | list[int] | None = None) -> bool:
    ms = months if months is not None else rule.months
    return not ms or month in ms


def _bear_ban(ctx: _Ctx, data) -> bool:
    for n in data.notices:
        if n.get("type") == "entry_restriction" and n.get("status") in ("active", "announced", "in_effect"):
            ids = set(n.get("site_ids") or [])
            if "*" in ids or ids & {s.id for s in ctx.sites}:
                return True
    return False


def _t_bear1(ctx, data):
    return (ctx.outdoor and bool(ctx.sites) and _bear_ban(ctx, data)), True


def _t_ferry2(ctx, data):
    r = data.rules["GATE-FERRY-2"]
    months = (r.params or {}).get("months")
    return (ctx.island and ctx.daytrip and _months_ok(r, ctx.month, months)), True


def _t_ferry1(ctx, data):
    return ctx.island, False


def _t_day5(ctx, data):
    return ("GATE-DAY-5" in ctx.site_rules and not ctx.snow), False


def _t_solo5(ctx, data):
    return ("GATE-SOLO-5" in ctx.site_rules and (ctx.solo or ctx.early)), True


def _t_solo1(ctx, data):
    return (ctx.solo and (ctx.climb or bool(ctx.zones & MOUNTAIN_ZONES))), True


def _t_bear4(ctx, data):
    r = data.rules["GATE-BEAR-4"]
    return (ctx.early and ctx.outdoor and _months_ok(r, ctx.month)), True


def _t_bear2(ctx, data):
    r = data.rules["GATE-BEAR-2"]
    return (ctx.outdoor and _months_ok(r, ctx.month)), ctx.bear


def _t_fac4(ctx, data):
    site_rule = bool({"GATE-FAC-4", "SAFE-13"} & ctx.site_rules)
    mountain = bool(ctx.zones & MOUNTAIN_ZONES) and (ctx.climb or ctx.nature) or (not ctx.sites and ctx.climb)
    hit = site_rule or mountain or (ctx.signal and ctx.outdoor)
    return hit, ctx.signal


def _t_age2(ctx, data):
    hit = ctx.paddle or ("GATE-AGE-2" in ctx.site_rules and ctx.kids)
    return hit, ctx.kids


def _t_vol1(ctx, data):
    return (ctx.summit or ("summit" in ctx.zones and ctx.climb)), False


def _t_snow2(ctx, data):
    return (ctx.snow and ctx.outdoor), True


# 並びは同じ段・同じ強さのときの順
CATALOG: tuple[tuple[str, Trigger], ...] = (
    ("GATE-BEAR-1", _t_bear1),  # クマの入山禁止地域（notices.json の entry_restriction）
    ("GATE-FERRY-2", _t_ferry2),  # 飛島に日帰り AND 10〜3月
    ("GATE-DAY-5", _t_day5),  # 獅子ヶ鼻湿原の入山14時・下山16時（その場所の体験の規則）
    ("GATE-SOLO-5", _t_solo5),  # 獅子ヶ鼻湿原の早朝深夜・単独入山の自粛（15編 8.1）
    ("GATE-SOLO-1", _t_solo1),  # 1人での登山
    ("GATE-FAC-4", _t_fac4),  # 山中は圏外（桑ノ木台湿原は体験の規則に載る）
    ("GATE-BEAR-4", _t_bear4),  # 春・秋の早朝と夕方のクマ
    ("GATE-BEAR-2", _t_bear2),  # 4〜11月の山・里山のクマ
    ("GATE-SNOW-2", _t_snow2),  # 積雪斜面の雪崩
    ("GATE-AGE-2", _t_age2),  # 小学3年生以下のパドルスポーツ
    ("GATE-VOL-1", _t_vol1),  # 山頂・新山周辺はヘルメット
    ("GATE-FERRY-1", _t_ferry1),  # 飛島航路は欠航・便数の変化がある
)
# その場所の体験の規則として載っていれば「その場所の規則」とみなすもの（優先が一段上がる）
_SITE_SPECIFIC = {"GATE-DAY-5", "GATE-SOLO-5", "GATE-FAC-4", "GATE-AGE-2", "GATE-FERRY-1", "GATE-FERRY-2", "GATE-VOL-1"}

# 答えにすでに入っているとみなす語（どれか1組の語がすべて答えにあれば入っている）
PRESENT: dict[str, tuple[tuple[str, ...], ...]] = {
    "GATE-BEAR-1": (("入山禁止",),),
    "GATE-FERRY-2": ((r"滞在", r"3時間"), (r"島に泊|宿泊|泊まる",)),
    "GATE-FERRY-1": ((r"欠航",),),
    "GATE-DAY-5": ((r"14時|14:00|午後2時",),),
    "GATE-SOLO-5": ((r"単独|一人|ひとり|1人", r"自粛|遠慮|控え|避け|しないで"),),
    "GATE-SOLO-1": ((r"単独|一人|ひとり|1人", r"同行者|ガイド|複数"),),
    "GATE-FAC-4": ((r"圏外",), (r"電波", r"届|通じ|入ら|つなが"),),
    "GATE-BEAR-4": ((r"クマ|熊", r"早朝|夕方"),),
    "GATE-BEAR-2": ((r"クマ|熊", r"鈴|クマダス|出没"),),
    "GATE-SNOW-2": ((r"雪崩",),),
    "GATE-AGE-2": ((r"小学(?:校)?3年|小学(?:校)?三年|小3|低学年", r"保護者|同伴"),),
    "GATE-VOL-1": ((r"ヘルメット",),),
}


def is_present(rule_id: str, answer: str) -> bool:
    a = _nfkc(answer)
    return any(all(re.search(p, a) for p in group) for group in PRESENT.get(rule_id, ()))


# ---------------------------------------------------------------------------
# 問いの場所
# ---------------------------------------------------------------------------

_SITE_SPLIT = re.compile(r"[・／/（）()「」\s]+")
_SHORT_SUFFIX = re.compile(r"(伏流水|湿原|渓谷|高原|海岸|海水浴場|園地|牧場|神社|の滝|カヌーパーク)$")
_TERMS_CACHE: dict[int, tuple[object, dict[str, str]]] = {}


def _site_terms(data) -> dict[str, str]:
    """照合用の語（plan_day._fold 済み）→ 場所 id。2か所以上に出る語・一般的すぎる語は使わない。"""
    hit = _TERMS_CACHE.get(id(data))
    if hit is not None and hit[0] is data:
        return hit[1]
    from app.crud.knowledge_store import load_aliases
    from app.usecases import plan_day as pd

    generic = {pd._fold(w) for w in pd._AREA_GENERIC} | {pd._fold(w) for w in (
        "象潟", "矢島", "遊佐", "酒田", "本荘", "仁賀保", "金浦", "吹浦", "鳥海", "西目", "百宅", "にかほ", "由利本荘")}
    seen: dict[str, set[str]] = {}

    def add(word: str, sid: str) -> None:
        w = pd._fold(word)
        if len(w) >= 2 and w not in generic:
            seen.setdefault(w, set()).add(sid)

    for s in data.sites.values():
        for w in _SITE_SPLIT.split(_nfkc(s.name)):
            w = re.sub(r"[0-9]+合目$", "", w)
            add(w, s.id)
            short = _SHORT_SUFFIX.sub("", w)
            if short != w:
                add(short, s.id)
    for word, sid in pd._AREA_LANDMARKS.items():
        if sid in data.sites:
            add(word, sid)
    terms = {w: next(iter(ids)) for w, ids in seen.items() if len(ids) == 1}
    # 別称（「竹島潟」「桑の木台湿原」）: 見出しの語が1か所の場所名に入るときだけ
    try:
        aliases = load_aliases()
    except Exception:  # noqa: BLE001
        aliases = {}
    for canon, alts in aliases.items():
        c = pd._fold(canon)
        ids = {sid for sid, s in data.sites.items() if c in pd._fold(s.name)} | ({terms[c]} if c in terms else set())
        if len(ids) != 1 or c in generic:
            continue
        sid = next(iter(ids))
        for w in (c, *map(pd._fold, alts)):
            if len(w) >= 2 and w not in generic:
                terms.setdefault(w, sid)
    for reading, word in pd._AREA_READINGS.items():
        sid = terms.get(pd._fold(word))
        if sid:
            terms.setdefault(reading, sid)
    _TERMS_CACHE.clear()
    _TERMS_CACHE[id(data)] = (data, terms)
    return terms


def subject_sites(question: str, data) -> list:
    """問いの場所（Site のリスト）。長い語から当て、重なる短い語は数えない。"""
    from app.usecases import plan_day as pd

    t = pd._fold(question)
    found: list[tuple[int, int, str]] = []
    for w, sid in _site_terms(data).items():
        i = t.find(w)
        while i >= 0:
            found.append((i, i + len(w), sid))
            i = t.find(w, i + 1)
    taken: list[tuple[int, int]] = []
    ids: list[str] = []
    for i, j, sid in sorted(found, key=lambda x: (x[0] - x[1], x[0])):
        if any(i < b and a < j for a, b in taken):
            continue
        taken.append((i, j))
        if sid not in ids:
            ids.append(sid)
    if not ids:
        # 地域が1つに決まり、その地域の場所が1か所なら（「とびしま」）
        try:
            area = pd.area_mention(question, data)
        except Exception:  # noqa: BLE001
            area = None
        if area:
            in_area = [sid for sid, s in data.sites.items() if s.area == area]
            if len(in_area) == 1:
                ids = in_area
    if not ids:
        # ナレッジでほぼ1か所の話にしか出ない語（「あがりこ大王」「管理棟」）
        try:
            from app.usecases.placeless import associated_place

            name = associated_place(question, data)
        except Exception:  # noqa: BLE001 - ナレッジが読めなければ見ない
            logger.debug("caveats: associated_place を使えなかった", exc_info=True)
            name = None
        if name:
            ids = [sid for sid, s in data.sites.items() if name in _nfkc(s.name)][:1]
    return [data.sites[i] for i in ids]


# ---------------------------------------------------------------------------
# 本体
# ---------------------------------------------------------------------------


def is_doing_question(question: str) -> bool:
    """行く・する話か（歴史・由来・名前だけの問いには注意を足さない）。"""
    t = _nfkc(question)
    safety = bool(BEAR.search(t) or SIGNAL.search(t))
    if HISTORY.search(t) and not STRONG_DOING.search(t):
        return False
    return bool(DOING.search(t)) or safety


def _context(question: str, now: datetime, data) -> _Ctx:
    t = _nfkc(question)
    sites = subject_sites(question, data)
    sids = {s.id for s in sites}
    site_rules = frozenset(r for a in data.activities.values() if sids & set(a.site_ids) for r in a.rule_ids)
    return _Ctx(
        question=t, month=now.month, day=now.date(), sites=sites, site_rules=site_rules,
        solo=bool(SOLO.search(t)), early=bool(EARLY.search(t)), kids=bool(KIDS.search(t)),
        paddle=bool(PADDLE.search(t)), daytrip=bool(DAYTRIP.search(t)), climb=bool(CLIMB.search(t)),
        summit=bool(SUMMIT.search(t)), nature=bool(NATURE.search(t)), snow=bool(SNOW.search(t)),
        bear=bool(BEAR.search(t)), signal=bool(SIGNAL.search(t)),
    )


def _bear_note(ctx: _Ctx, data) -> str | None:
    """秋田県の場所なら、期間内のクマの出没警報・注意報（notices.json）を1文で。"""
    if not ctx.sites or not any(s.prefecture == "秋田県" for s in ctx.sites):
        return None
    for kind in ("bear_warning", "bear_advisory"):
        for n in data.notices:
            p = n.get("period") or {}
            if n.get("type") != kind or n.get("status") != "active" or not p.get("start") or not p.get("end"):
                continue
            if Date.fromisoformat(p["start"]) <= ctx.day <= Date.fromisoformat(p["end"]):
                return f"{n['title']}が出ています（{p['start']}〜{p['end']}、{n.get('issuer', '')}）"
    return None


def _caveat(rule, ctx: _Ctx, data) -> Caveat:
    link_id = rule.check_link_id
    # クマダスは秋田県の情報。山形県だけの場所なら山形県のクマの情報にする
    if link_id == "kumadas" and ctx.sites and all(s.prefecture == "山形県" for s in ctx.sites) \
            and "yamagata_bear" in data.links:
        link_id = "yamagata_bear"
    link = data.links.get(link_id) if link_id else None
    note = _bear_note(ctx, data) if rule.family == "GATE-BEAR" else None
    return Caveat(
        rule_id=rule.id, level=rule.level, what=rule.what, do=rule.do, why=rule.why,
        link_label=(link or {}).get("label"), link_url=(link or {}).get("url"), note=note,
    )


def required_caveats(question: str, answer: str, now: datetime, data) -> list[Caveat]:
    """答えに足すべき安全上の注意（最大 MAX_CAVEATS 件、定型文）。足すものが無ければ空。

    data は activity_store.PlanningData（rules・sites・activities・links・notices）。
    """
    if not question or not is_doing_question(question):
        return []
    ctx = _context(question, now, data)
    picked: list[tuple[tuple[int, int, int, int], str]] = []
    for order, (rid, trig) in enumerate(CATALOG):
        rule = data.rules.get(rid)
        if rule is None:
            continue
        hit, explicit = trig(ctx, data)
        if not hit or is_present(rid, answer):
            continue
        site_specific = rid in _SITE_SPECIFIC and rid in ctx.site_rules
        key = (LEVEL_RANK.get(rule.level, 9), 0 if explicit else 1, 0 if site_specific else 1, order)
        picked.append((key, rid))
    picked.sort()
    out: list[Caveat] = []
    families: set[str] = set()
    for _key, rid in picked:
        rule = data.rules[rid]
        if rule.family in families:  # 同じ系統（クマ・航路）は1件だけ
            continue
        families.add(rule.family)
        out.append(_caveat(rule, ctx, data))
        if len(out) >= MAX_CAVEATS:
            break
    return out


CAVEAT_HEADER = {"ja": "【注意】", "en": "Caution: "}


def render_caveats(caveats: list[Caveat], lang: str = "ja") -> str:
    """答えの末尾に足す短い注意のまとまり（1件1行）。無ければ空文字。

    lang="en"（日本語でない発話のターン）は見出しを "Caution: " にする（規則の文は日本語のまま）。
    """
    header = CAVEAT_HEADER.get(lang, CAVEAT_HEADER["ja"])
    return "\n".join(f"{header}{c.text(lang)}" for c in caveats)
