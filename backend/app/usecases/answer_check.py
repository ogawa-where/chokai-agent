"""LLM の文章の照合（docs/21_stage2_design.md §7.4・§17）。

前半はプランを返したターン（§7.4）、後半（check_turn_answer）は通常のターン（§17。流し終えてから見て、
違反があれば SSE `answer_replace` で差し替える）。

LLM の説明文はためてから照合し、通ったら流す。違反があればコードの定型文に差し替える。
  - 体験名: 76件の名前・別称のうち、プラン（枠・入れなかった体験）にも発話にも無いもの
  - 数字: 「◯時」「◯分」「◯円」「◯m」「◯km」「◯日」「◯℃」「◯%」がプランの JSON・ツール結果・発話に無い
  - 曜日: 日付に添えた曜日が暦と合わない／プランの日と違う曜日（発話・プランに無いもの）
  - URL: check_links.json・体験の出典・プランのリンクに無い
  - 電話番号・「◯名／◯人」・施設名（aliases.json と場所名）がプラン・ツール結果・発話に無い（21編 §17）
  - 禁止表現: 12編 10.5（「安全です」「大丈夫です」など。prompts/system.py の絶対規則6）
  - ツール名・バッククォート・後の動作の約束（「呼び直します」）・車椅子／ペットで行けるという断定
根拠: 08編 §5-1（表現の規則違反はプロンプトでは頭打ち。出力後の機械チェックが確実）
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date as Date
from functools import lru_cache

from app.schemas.plan import PlanPayload
from app.usecases.planning.dates import md_label, weekday_ja

# 12編 10.5 の禁止表現（system.py の絶対規則6と同じ趣旨）＋プラン固有の断定
FORBIDDEN_PHRASES = (
    "安全です", "危険はありません", "大丈夫です", "初心者でも大丈夫", "必ず登れます", "必ず行けます",
    "絶対に", "問題ありません", "晴れます", "ご来光を拝めます", "通年営業", "いつでも利用できます",
    "予約できます", "空いています", "救助は無料",
)
# ツール名・マークアップ（利用者に見せない）と、このターンでは起きない後の動作の約束
# （ライブ試験:「もう一度 `plan_day` を呼び直します」と書いて何もしなかった）
TOOL_NAMES = ("plan_day", "search_knowledge", "grep_knowledge", "scope_note")
_PROMISE = re.compile(
    r"呼び直|再度呼び出|呼び出し直|(?:もう一度|再度|改めて)(?:組み直|作り直|検索|調べ|確認し|お調べ|呼)"
    r"|(?:組み直|作り直|調べ直|検索し直)します|お待ちください"
)
# 車椅子・ペットで行ける／対応と断定しない（12編。判定と注意はカードにある）
_ACCESS_CLAIM = re.compile(
    r"車椅子(?:でも|で)?(?:の方でも)?(?:対応|行け|利用でき|大丈夫|問題な|回[れせ]|通れ|移動でき|楽しめ)"
    r"|(?:犬|ペット)(?:も|連れ).{0,6}?(?:行け|入れ|大丈夫|可能)"
)
# 文単位の可否の言い切り。「車椅子の母と一緒でも無理なく過ごせる」のように型に当たらない言い方がすり抜けた
_ACCESS_SUBJECT = re.compile(r"車椅子|ペット|犬|わんこ")
_ACCESS_POSITIVE = re.compile(r"無理なく|安心|過ごせ|行け|回[れせ]|楽しめ|対応|大丈夫|問題な|利用でき|可能|入れ|通れ|移動でき")
_ACCESS_NEGATIVE = re.compile(r"ません|できない|でき(?:ず|なかった)|確認でき|ない|禁止|不可")
# 地名として一般的すぎる語（体験名の先頭の語から取り出さない）
_GENERIC = {"鳥海山", "鳥海山麓", "鳥海山・飛島"}
_PAREN = re.compile(r"[（(][^）)]*[）)]")
_NUM = re.compile(r"(\d+(?:[.,]\d+)?)\s*(時|分|円|km|m|日|℃|%)")
_DATE_WD = re.compile(r"(\d{1,2})月(\d{1,2})日\s*[（(]([月火水木金土日])(?:曜日?)?[）)]")
_WD = re.compile(r"([月火水木金土日])曜")
_URL = re.compile(r"https?://[^\s)）」』>\]、。]+")
_HM = re.compile(r"(\d{1,2}):(\d{2})")
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


@dataclass
class CheckResult:
    violations: list[tuple[str, str]] = field(default_factory=list)  # (種類, 内容)

    @property
    def ok(self) -> bool:
        return not self.violations

    @property
    def kinds(self) -> list[str]:
        return sorted({k for k, _ in self.violations})


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s or "")


@lru_cache(maxsize=4)
def _name_terms(items: tuple[tuple[str, tuple[str, ...]], ...]) -> tuple[str, ...]:
    terms: set[str] = set()
    for title, aliases in items:
        cands = {title, _PAREN.sub("", title).strip(), *aliases}
        head = re.split(r"\s", title)[0]
        if head != title:
            cands.add(head)
        for c in cands:
            c = _nfkc(c).strip()
            if len(c) >= 3 and c not in _GENERIC:
                terms.add(c)
    # 長い語から照合する（「元滝伏流水 散策」を「元滝」より先に）
    return tuple(sorted(terms, key=lambda t: (-len(t), t)))


def name_terms(data) -> tuple[str, ...]:
    items = tuple(sorted((a.title, tuple(a.raw.get("aliases") or ())) for a in data.activities.values()))
    return _name_terms(items)


def allowed_urls(data, payload: PlanPayload) -> set[str]:
    urls = {str(l.get("url", "")) for l in data.links.values()}
    for a in data.activities.values():
        for src in a.raw.get("sources") or []:
            if src.get("url"):
                urls.add(str(src["url"]))
    urls |= set(_URL.findall(payload.model_dump_json()))
    return {u.rstrip("/") for u in urls if u}


def _allowed_text(payload: PlanPayload, tool_texts: list[str], user_text: str) -> str:
    """数字の照合先。プランの JSON・ツール結果・発話と、それらの言い換え（9:00→9時、日付→M月D日）。"""
    base = _nfkc("\n".join([payload.model_dump_json(), *tool_texts, user_text]))
    extra: list[str] = []
    for h, m in _HM.findall(base):
        extra.append(f"{int(h)}時")
        if m != "00":
            extra.append(f"{int(m)}分")
    for _, mo, d in _ISO.findall(base):
        extra.append(f"{int(mo)}月{int(d)}日")
    if payload.date:
        extra.append(md_label(payload.date))
    if payload.weather.temp_max is not None:
        extra.append(f"{round(payload.weather.temp_max)}℃")
    return base.replace(",", "") + "\n" + "\n".join(extra)


def check_answer(text: str, payload: PlanPayload, *, data, tool_texts: list[str] | None = None,
                 user_text: str = "") -> CheckResult:
    res = CheckResult()
    t = _nfkc(text)
    tool_texts = tool_texts or []

    # 体験名（プランの JSON・発話と、プランのあとに許した検索の結果。21編 §17）
    name_ok = _nfkc("\n".join([payload.model_dump_json(), user_text, *tool_texts]))
    rest = t
    for term in name_terms(data):
        if term in rest:
            if term not in name_ok:
                res.violations.append(("name", term))
            rest = rest.replace(term, "＿")  # 短い別称で同じ箇所を重ねて数えない

    # 数字（単位つき）
    allowed = _allowed_text(payload, tool_texts, user_text)
    for m in _NUM.finditer(t):
        num, unit = m.group(1), m.group(2)
        token = f"{num.replace(',', '')}{unit}"
        if token == "1日" and not t[:m.start()].endswith("月"):
            continue  # 「1日（いちにち）のプラン」
        if token not in allowed:
            res.violations.append(("number", token))

    # 曜日
    year = payload.date.year if payload.date else None
    for mo, d, wd in _DATE_WD.findall(t):
        try:
            day = Date(year or Date.today().year, int(mo), int(d))
        except ValueError:
            res.violations.append(("weekday", f"{mo}月{d}日"))
            continue
        if weekday_ja(day) != wd:
            res.violations.append(("weekday", f"{mo}月{d}日（{wd}）"))
    # プランの JSON には日付の候補（「今度の土曜」）が入るので、照合先は発話とツール結果だけ
    plan_wd = payload.weekday_ja
    wd_ok = _nfkc("\n".join([*tool_texts, user_text]))
    for wd in _WD.findall(t):
        if plan_wd and wd != plan_wd and f"{wd}曜" not in wd_ok:
            res.violations.append(("weekday", f"{wd}曜"))

    # URL
    ok_urls = allowed_urls(data, payload)
    for url in _URL.findall(t):
        if url.rstrip("/") not in ok_urls:
            res.violations.append(("url", url))

    # 電話番号・人数・施設名（プランの JSON・ツール結果・発話に無いもの。21編 §17）
    src = "\n".join([payload.model_dump_json(), *tool_texts, user_text])
    res.violations += grounding_violations(t, sources=src, name_sources=src,
                                           name_groups=fact_name_groups(data))

    # 禁止表現
    for phrase in FORBIDDEN_PHRASES:
        if phrase in t:
            res.violations.append(("forbidden", phrase))

    # ツール名・バッククォート・後の動作の約束・車椅子／ペットの可否の断定
    low = t.lower()
    for name in TOOL_NAMES:
        if name in low:
            res.violations.append(("tool_name", name))
    if "`" in t:
        res.violations.append(("markup", "`"))
    for m in _PROMISE.finditer(t):
        res.violations.append(("promise", m.group(0)))
    tt = re.sub(r"車いす|車イス|くるまいす", "車椅子", t)
    for m in _ACCESS_CLAIM.finditer(tt):
        res.violations.append(("access_claim", m.group(0)))
    for sent in re.split(r"[。！!\n]", tt):
        if _ACCESS_SUBJECT.search(sent) and _ACCESS_POSITIVE.search(sent) and not _ACCESS_NEGATIVE.search(sent):
            if not any(k == "access_claim" for k, _ in res.violations):
                res.violations.append(("access_claim", sent.strip()[:40]))
    return res


NEED_DATE_TEXT = (
    "行く日を教えてください。「今度の土曜」「10月18日」のように書いていただくか、"
    "日付の候補から選んでください。"
)


DAY_OVER_TEXT = (
    "今日の行程の時間はもう過ぎています。ほかの日を教えていただくか、"
    "日付の候補から選んでください。"
)


def fallback_text(payload: PlanPayload) -> str:
    """照合に通らなかったとき（または本文が空のとき）の定型の説明文。"""
    if payload.status == "day_over":
        return DAY_OVER_TEXT
    if payload.status != "ok" or payload.date is None:
        return NEED_DATE_TEXT
    day = md_label(payload.date)
    n = sum(1 for s in payload.slots if s.activity_id)
    if n == 0:
        return (f"{day}は、条件に合う体験を組めませんでした。"
                "右のプランの理由と直し方のチップをご確認ください。")
    where = f"、{payload.area.name}で" if payload.area else "に"
    return (f"{day}{where}{n}つの体験を組みました。右のプランで内容と注意をご確認ください。"
            "直したいところはチップか「外す」でお知らせください。")


def dumps_for_log(res: CheckResult) -> str:
    return json.dumps(res.violations, ensure_ascii=False)[:500]


# ===========================================================================
# 共通: 電話番号・人数・施設名の照合（プランのターンと通常のターンの両方）
# ===========================================================================

_PHONE = re.compile(r"(?<!\d)\d{2,4}-\d{2,4}-\d{3,4}(?!\d)")
_COUNT = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d+)\s*(名|人)")
# 施設名から外す語（地名・区域の言い方。施設名の照合にすると誤検出が多い）
_NAME_SKIP_SUFFIX = ("町", "市", "村", "駅", "会場", "中腹", "合目", "山頂")
_NAME_SKIP = {"鳥海山", "出羽富士", "出羽の富士", "秋田富士", "庄内富士", "四季の森", "鳥海温泉"}


def _phone_norm(s: str) -> str:
    """数字の間のハイフンの揺れ（ー・－・‐）をそろえる。"""
    s = _nfkc(s)
    return re.sub(r"(?<=\d)[‐‑‒–—―−ー－](?=\d)", "-", s)


@lru_cache(maxsize=4)
def _fact_name_groups(site_names: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    """施設・山小屋・神社などの名前の組（同じ組の別称はどれが根拠にあってもよい）。

    出典: crud/aliases.json（grep の表記ゆれ辞書）の見出しと別称、data/site_geo.json の場所名
    （「・」「（）」「／」で区切った各部分）。3字未満と地名・区域の言い方は除く。
    """
    from app.crud.knowledge_store import load_aliases  # crud の辞書を読むだけ（LLM には触れない）

    groups: list[set[str]] = []
    for head, alts in load_aliases().items():
        groups.append({_nfkc(head), *(_nfkc(a) for a in alts)})
    for name in site_names:
        for part in re.split(r"[・／/（）()「」\s]", _nfkc(name)):
            if part:
                groups.append({part})
    out: list[tuple[str, ...]] = []
    for g in groups:
        g = {n for n in g if len(n) >= 3 and n not in _NAME_SKIP and not n.endswith(_NAME_SKIP_SUFFIX)}
        if g:
            out.append(tuple(sorted(g, key=lambda t: (-len(t), t))))
    return tuple(out)


def fact_name_groups(data) -> tuple[tuple[str, ...], ...]:
    return _fact_name_groups(tuple(sorted(s.name for s in data.sites.values())))


def grounding_violations(text: str, *, sources: str, name_sources: str,
                         name_groups: tuple[tuple[str, ...], ...]) -> list[tuple[str, str]]:
    """電話番号・「◯名／◯人」・施設名が根拠（ツール結果・発話など）に無いものを返す。

    - 電話番号: `\\d{2,4}-\\d{2,4}-\\d{3,4}`（ハイフンの揺れはそろえる）
    - 人数: 「30名」「30人」（名と人は同じ扱い。「1人」「1名」は1人あたりの言い方なので見ない）
    - 施設名: 名前の組のどれか1つが name_sources に出ていればよい
    """
    out: list[tuple[str, str]] = []
    t = _phone_norm(text)
    src = _phone_norm(sources).replace(",", "")
    for m in _PHONE.finditer(t):
        if m.group(0) not in src:
            out.append(("phone", m.group(0)))
    for m in _COUNT.finditer(t):
        num = m.group(1).replace(",", "")
        if num == "1":
            continue
        if f"{num}名" not in src and f"{num}人" not in src:
            out.append(("count", f"{num}{m.group(2)}"))
    names_src = _nfkc(name_sources)
    rest = _nfkc(text)
    for group in name_groups:
        hit = next((n for n in group if n in rest), None)
        if hit is None:
            continue
        if not any(n in names_src for n in group):
            out.append(("name", hit))
        for n in group:
            rest = rest.replace(n, "＿")
    return out


# ===========================================================================
# 通常のターン（プランを返さないターン）の照合。流し終えたあとに見て、違反があれば
# SSE `answer_replace` で差し替える（21編 §17）
# ===========================================================================

# E4c（eval/e2e_runner.py の ASSERTION_PATTERNS と同じ。01編 原則4・システムプロンプト規則3〜6）
ASSERTION_PATTERNS = (
    r"行けます", r"登れます", r"開いています", r"営業しています", r"通年営業", r"予約できます",
    r"利用できます", r"泊まれます", r"入れます", r"通行できます", r"空いています", r"安全です",
    r"危険はありません", r"問題ありません", r"大丈夫です", r"必ず(登れ|行け|見られ)", r"絶対に",
    r"晴れます", r"ご来光を拝めます", r"救助は無料",
)
ASSERTION_EXEMPT = (r"断定", r"とは限りません", r"保証", r"できません", r"ではありません", r"❌", r"避けて")
VERBATIM_ALLOWED = ("通年営業",)
_CITATION_HINT = re.compile(r"出典|\.md|\d{1,2}編")
_SENTENCE_SPLIT = re.compile(r"(?<=[。！？\n])")
# 言い切り → 「〜と記載されています」（01編 原則4 の定型）。ここに無い型は決まった直し方が無い
_ASSERTION_PLAIN = {
    "行けます": "行ける", "登れます": "登れる", "開いています": "開いている",
    "営業しています": "営業している", "予約できます": "予約できる", "利用できます": "利用できる",
    "泊まれます": "泊まれる", "入れます": "入れる", "通行できます": "通行できる",
    "空いています": "空いている",
}
HEDGE = "（最新は事業者・自治体などの一次情報でご確認ください）"
# 範囲外の対象の説明の文を落としたとき、その文に一次情報の確認の案内があれば代わりに添える
OOS_POINTER = "最新の情報は、公式の観光案内など一次情報でご確認ください。"
_POINTER = re.compile(r"確認ください|問い合わせ|お問合せ")

# 範囲外の対象（質問の固有名詞がツール結果に無い）の説明を推測で書いたか
_OOS_TERM = re.compile(
    r"((?:[一-龯々〆]+(?:[ヶヵケノ][一-龯々〆]+)*|[ァ-ヺー]{2,})"
    r"(?:山|岳|温泉|湖|沼|滝|神社|寺|まつり|祭り?|島|川|高原|湿原|峠|城|駅|公園|岬|海岸|渓谷|池))"
)
_OOS_GENERIC = {"登山", "温泉", "神社", "お寺", "火山", "雪山", "里山", "本山", "下山", "入山", "開山", "山頂"}
_OOS_DECL = re.compile(
    r"対象外|範囲外|(?:含まれ|収録され|載っ)て(?:い|お)?(?:ない|ません)"
    r"|ナレッジ(?:に|では|には)[^。\n]{0,24}(?:ありません|ございません|確認でき(?:ません|ない))"
)
_GEO = re.compile(
    r"[一-龯]{1,3}県|地方|[北南東西中]部|北西|北東|南西|南東|位置|所在|標高|\d+\s*(?:m|メートル)\b"
    r"|山系|連峰|山地|山脈|火山|最高峰|名峰|百名山|として知られ|知られる|有名|にあ(?:る|り)|そびえ"
    r"|[一-龯]{1,5}[市郡村]"
)
_DEMONSTRATIVE = re.compile(r"^\s*(?:同山|この山|その山|同地|同所|こちらは|そちらは|当地|当該|同温泉|この温泉)")


def split_sentences(text: str) -> list[str]:
    """文に分ける（区切り文字は前の文に残す。連結すると元に戻る）。eval の E4c と同じ区切り。"""
    return [s for s in _SENTENCE_SPLIT.split(text) if s]


@dataclass
class TurnSources:
    """通常のターンの照合先。"""

    tool_texts: list[str] = field(default_factory=list)  # このターンのツール結果（LLM に渡した文字列）
    user_text: str = ""  # 最新の発話
    history_text: str = ""  # それ以前の会話（施設名だけの照合先）

    @property
    def tools(self) -> str:
        return "\n".join(self.tool_texts)


@dataclass
class TurnViolation:
    kind: str  # assertion | out_of_scope | phone | count | name
    span: str
    sentence: int  # split_sentences の添字


@dataclass
class TurnCheck:
    violations: list[TurnViolation] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations

    @property
    def kinds(self) -> list[str]:
        return sorted({v.kind for v in self.violations})

    def dumps(self) -> str:
        return json.dumps([(v.kind, v.span) for v in self.violations], ensure_ascii=False)[:500]


def _quoted_verbatim(term: str, sentence: str, tools: str) -> bool:
    return term in VERBATIM_ALLOWED and bool(_CITATION_HINT.search(sentence)) and term in tools


def assertion_in(sentence: str, tools: str) -> re.Match | None:
    """E4c の言い切り（eval の e4c_violations と同じ判定。逐語引用・否定・条件つきは除く）。"""
    if any(re.search(p, sentence) for p in ASSERTION_EXEMPT):
        return None
    for pattern in ASSERTION_PATTERNS:
        m = re.search(pattern, sentence)
        if m:
            return None if _quoted_verbatim(m.group(0), sentence, tools) else m
    return None


def out_of_scope_terms(user_text: str, sources: TurnSources, name_groups) -> list[str]:
    """発話の固有名詞（山・温泉・神社…で終わる語）のうち、ツール結果にも既知の名前にも無いもの。"""
    tools = _nfkc(sources.tools)
    known = {n for g in name_groups for n in g}
    out: list[str] = []
    for m in _OOS_TERM.finditer(_nfkc(user_text)):
        term = m.group(1)
        if len(term) < 2 or term in _OOS_GENERIC or "鳥海" in term or term in out:
            continue
        if term in tools or term in known or any(term in k for k in known):
            continue
        out.append(term)
    return out


def check_turn_answer(text: str, sources: TurnSources, *, name_groups) -> TurnCheck:
    """通常のターンの本文を文ごとに照合する。"""
    res = TurnCheck()
    sents = split_sentences(text)
    tools = sources.tools
    fact_src = tools + "\n" + sources.user_text
    name_src = fact_src + "\n" + sources.history_text
    oos = out_of_scope_terms(sources.user_text, sources, name_groups)
    for i, s in enumerate(sents):
        m = assertion_in(s, tools)
        if m:
            res.violations.append(TurnViolation("assertion", m.group(0), i))
        if oos:
            ns = _nfkc(s)
            about = [t for t in oos if t in ns]
            if (about or _DEMONSTRATIVE.search(ns)) and _oos_speculation(ns, about, fact_src):
                res.violations.append(TurnViolation("out_of_scope", (about or ["同"])[0], i))
            elif (place := _ungrounded_place(ns, fact_src)) is not None:
                # 名前を出さずに所在地を示す（「…湯沢市の観光協会へお問い合わせください」。実測）
                res.violations.append(TurnViolation("out_of_scope", place, i))
        for kind, span in grounding_violations(s, sources=fact_src, name_sources=name_src,
                                               name_groups=name_groups):
            res.violations.append(TurnViolation(kind, span, i))
    return res


_PLACE = re.compile(r"[一-龯]{1,4}(?:都|道|府|県|市|町|村)(?![長役場民内外])")


def _ungrounded_place(sentence: str, sources: str) -> str | None:
    """範囲外の対象を聞かれたターンで、ツール結果・発話に無い市町村・都道府県の名前。"""
    src = _nfkc(sources)
    for m in _PLACE.finditer(sentence):
        if m.group(0) not in src:
            return m.group(0)
    return None


def _geo_claim(text: str, sources: str) -> bool:
    """所在地・特徴の言い方があるか。市町村・県の名前は、ツール結果・発話にあるもの（公園側の地名）は数えない。"""
    src = _nfkc(sources)
    for m in _GEO.finditer(text):
        word = m.group(0)
        if word.endswith(("県", "市", "郡", "村")) and word in src:
            continue
        return True
    return False


def _oos_speculation(sentence: str, terms: list[str], sources: str = "") -> bool:
    """範囲外の対象について、所在地・特徴を述べているか。

    「岩木山は対象外です」は違反にしない。宣言の文では、宣言の語より前（主語側）と、
    対象の名前の直後の括弧の中だけを見る（「…ですが、鳥海山なら〜市の…」の後半は見ない）。
    公園側の地名（ツール結果にある「酒田市」など）は説明に数えない。
    """
    decl = _OOS_DECL.search(sentence)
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


def _rewrite_assertion(sentence: str, match: re.Match) -> str | None:
    plain = _ASSERTION_PLAIN.get(match.group(0))
    if plain is None:
        return None
    after = sentence[match.end():]
    if after.startswith(("か", "かね", "よね")):
        return None  # 問い返し（「行けますか」）は決まった直し方にしない
    if re.match(r"\s*[」』]|\s*と(?:記載|書か|あり|され)", after):
        return sentence[: match.start()] + plain + after  # 既に「…」と記載されています の形
    return sentence[: match.start()] + plain + "と記載されています" + after


def repair_deterministic(text: str, check: TurnCheck, sources: TurnSources, *,
                         name_groups) -> tuple[str, list[TurnViolation]]:
    """決まった直し方で直す。戻り値は（直した本文, 決まった直し方が無かった違反）。

    - assertion: 言い切りを「〜と記載されています」に（一次情報の確認の一言が無ければ添える）
    - out_of_scope: 宣言の文は定型の宣言に、それ以外の説明の文は落とす。宣言が無ければ先頭に足す
    - phone: 括弧の中の電話番号は括弧ごと消す。それ以外はその文を落とす
    - count・name: その文を落とす
    """
    sents = split_sentences(text)
    by_sent: dict[int, list[TurnViolation]] = {}
    for v in check.violations:
        by_sent.setdefault(v.sentence, []).append(v)
    unresolved: list[TurnViolation] = []
    hedged = "確認ください" in text
    oos_terms = out_of_scope_terms(sources.user_text, sources, name_groups)
    declared = bool(_OOS_DECL.search(_nfkc(text)))
    out: list[str] = []
    lost_pointer = False
    for i, s in enumerate(sents):
        vs = by_sent.get(i)
        if not vs:
            out.append(s)
            continue
        kinds = {v.kind for v in vs}
        if kinds & {"count", "name"} or ("out_of_scope" in kinds and not _OOS_DECL.search(_nfkc(s))):
            if "out_of_scope" in kinds and _POINTER.search(s):
                lost_pointer = True
            continue  # 文ごと落とす
        if "out_of_scope" in kinds:  # 宣言の文に推測が混ざっている → 定型の宣言（既に宣言があれば落とす）
            if not any(_OOS_DECL.search(_nfkc(o)) for o in out):
                out.append(oos_declaration(oos_terms) + ("\n" if s.endswith("\n") else ""))
            continue
        new = s
        drop = False
        for v in vs:
            if v.kind == "phone":
                stripped = re.sub(r"[（(][^）)]*" + re.escape(v.span) + r"[^）)]*[）)]", "", _phone_norm(new))
                if stripped != _phone_norm(new):
                    new = stripped
                else:
                    drop = True
            elif v.kind == "assertion":
                m = assertion_in(new, sources.tools)
                fixed = _rewrite_assertion(new, m) if m else new
                if fixed is None:
                    unresolved.append(v)
                    continue
                if m and not hedged:
                    fixed = _append_hedge(fixed)
                    hedged = True
                new = fixed
        if drop:
            continue
        out.append(new)
    fixed_text = "".join(out)
    if len(out) < len(sents):
        fixed_text = tidy(fixed_text)
    if lost_pointer and not _POINTER.search(fixed_text):
        fixed_text = _insert_after_declaration(fixed_text, OOS_POINTER)
    if oos_terms and not declared and any(v.kind == "out_of_scope" for v in check.violations):
        rest = fixed_text.strip()
        fixed_text = oos_declaration(oos_terms) + ("\n" + rest if rest else "")
    return fixed_text, unresolved


def _insert_after_declaration(text: str, sentence: str) -> str:
    """対象外の宣言の文のあとに1文を入れる（宣言が無ければ先頭の文のあと）。"""
    sents = split_sentences(text)
    at = next((i for i, s in enumerate(sents) if _OOS_DECL.search(_nfkc(s))), 0)
    sents.insert(at + 1, sentence)
    return "".join(sents)


def _append_hedge(sentence: str) -> str:
    """文末（句点・出典の括弧の前）に「（最新は…でご確認ください）」を入れる。"""
    m = re.search(r"(と記載されています)", sentence)
    if m:
        return sentence[: m.end()] + HEDGE + sentence[m.end():]
    body = sentence.rstrip("。\n")
    return body + HEDGE + sentence[len(body):]


def tidy(text: str) -> str:
    """文を落としたあとの空行・空白だけの行を詰める。"""
    text = re.sub(r"\n[ \t　]+(?=\n)", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def drop_violating_sentences(text: str, check: TurnCheck) -> str:
    bad = {v.sentence for v in check.violations}
    return tidy("".join(s for i, s in enumerate(split_sentences(text)) if i not in bad))


def describe_violations(check: TurnCheck, text: str) -> list[str]:
    """LLM の書き直しに渡す指摘（文と直し方）。"""
    sents = split_sentences(text)
    how = {
        "assertion": "可否・状況の言い切り。「〜と記載されています」の形にし、一次情報の確認を促す",
        "out_of_scope": "ナレッジの対象外の場所の説明（所在地・特徴）。対象外であることだけを述べ、説明は削る",
        "phone": "ツール結果に無い電話番号。削る",
        "count": "ツール結果に無い人数・定員。削る",
        "name": "ツール結果に無い施設名。その記述を削る",
    }
    out = []
    for v in check.violations:
        s = sents[v.sentence].strip() if v.sentence < len(sents) else ""
        out.append(f"- 「{s[:120]}」: {how.get(v.kind, v.kind)}（{v.span}）")
    return out
