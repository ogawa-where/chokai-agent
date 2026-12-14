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
  - 出典（通常のターン）: このターンのツール結果に返っていない編、返った編に無い見出し（fix_citations）
根拠: 08編 §5-1（表現の規則違反はプロンプトでは頭打ち。出力後の機械チェックが確実）
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date as Date
from functools import lru_cache
from typing import cast

from app.catalog.contact_book import phone_digits, phone_matches
from app.schemas.plan import PlanPayload
from app.usecases.contact_check import short_label
from app.usecases.lang import EN, JA, english_names, text_language
from app.usecases.planning.core.dates import md_label, weekday_ja
from app.usecases.prompts.system import KNOWLEDGE_INDEX
from app.usecases.text import nfkc, repeats_tail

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


@lru_cache(maxsize=4)
def _name_terms(items: tuple[tuple[str, tuple[str, ...]], ...]) -> tuple[str, ...]:
    terms: set[str] = set()
    for title, aliases in items:
        cands = {title, _PAREN.sub("", title).strip(), *aliases}
        head = re.split(r"\s", title)[0]
        if head != title:
            cands.add(head)
        for c in cands:
            c = nfkc(c).strip()
            if len(c) >= 3 and c not in _GENERIC:
                terms.add(c)
    # 長い語から照合する（「元滝伏流水 散策」を「元滝」より先に）
    return tuple(sorted(terms, key=lambda t: (-len(t), t)))


def name_terms(data) -> tuple[str, ...]:
    items = tuple(sorted((a.title, (*(a.raw.get("aliases") or ()), a.name("en"))) for a in data.activities.values()))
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
    base = nfkc("\n".join([payload.model_dump_json(), *tool_texts, user_text]))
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
    t = nfkc(text)
    tool_texts = tool_texts or []

    # 体験名（プランの JSON・発話と、プランのあとに許した検索の結果。21編 §17）
    name_ok = nfkc("\n".join([payload.model_dump_json(), user_text, *tool_texts]))
    # 同じ体験の英名と和名だけを対応させる。別の体験は許さない。
    for activity in data.activities.values():
        ja, en = nfkc(activity.title), nfkc(activity.name("en"))
        if ja in name_ok or en in name_ok:
            name_ok += "\n" + ja + "\n" + en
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

    # 時期（「10月末」「11月上旬」「7月〜9月」。ライブ:「営業期間が10月末〜11月上旬まで」を作った）
    for span in period_violations(t, allowed):
        res.violations.append(("number", span))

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
    wd_ok = nfkc("\n".join([*tool_texts, user_text]))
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


def fallback_text(payload: PlanPayload) -> str:
    """短い定型の説明文（プランのターンの本文は planning/write/answer_text.py の plan_answer_text がコードで書く）。"""
    from app.usecases.planning.write.answer_text import NEED_DATE_TEXT, day_over_text, need_time_text
    if payload.status in ("need_question", "need_experience") and payload.question:
        return payload.question.text
    if payload.status == "day_over":
        return day_over_text(payload)
    if payload.status == "need_time":
        return need_time_text(payload)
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


# ===========================================================================
# 共通: 時期の言い方（◯月末・上旬・中旬・下旬・◯月〜◯月）
# ===========================================================================

_PERIOD = re.compile(r"(\d{1,2})月(?:の)?(末|上旬|初旬|初め|はじめ|中旬|下旬)")
_MONTH_RANGE = re.compile(r"(\d{1,2})月\s*[〜~～－\-ーから]+\s*(\d{1,2})月")
_MD = re.compile(r"(\d{1,2})月\s*(\d{1,2})日")
_SLASH_MD = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")
_PERIOD_DAYS = {"上旬": range(1, 11), "初旬": range(1, 11), "初め": range(1, 11), "はじめ": range(1, 11),
                "中旬": range(11, 21), "下旬": range(21, 32), "末": range(25, 32)}
_PERIOD_SYNONYMS = {"上旬": ("上旬", "初旬", "初め", "はじめ"), "初旬": ("上旬", "初旬", "初め", "はじめ"),
                    "初め": ("上旬", "初旬", "初め", "はじめ"), "はじめ": ("上旬", "初旬", "初め", "はじめ"),
                    "中旬": ("中旬",), "下旬": ("下旬", "末"), "末": ("末", "下旬")}


def period_violations(text: str, sources: str) -> list[str]:
    """時期の言い方のうち、根拠（ツール結果・発話・プラン）に同じ時期が無いもの。

    「10月末」は根拠に「10月末」「10月下旬」か10月25〜31日の日付があればよい。「7月〜9月」は
    両端の月が根拠にあればよい（「7〜9月」の書き方も通す）。
    """
    src = nfkc(sources)
    days: dict[int, set[int]] = {}
    for mo, d in [*_MD.findall(src), *_SLASH_MD.findall(src)]:
        days.setdefault(int(mo), set()).add(int(d))
    for _y, mo, d in _ISO.findall(src):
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
    s = nfkc(s)
    return re.sub(r"(?<=\d)[‐‑‒–—―−ー－](?=\d)", "-", s)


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
    return tuple(tuple(dict.fromkeys((ja, nfkc(ja), *name_variants(ja, parts=False), en)))
                 for ja, en in pairs) + tuple(
        tuple(dict.fromkeys([*g, *(en for ja, en in pairs if ja in g)])) for g in groups)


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
    canonical_src = re.sub(r"(?<=\d)-(?=\d)", "", src)
    for m in phone_matches(t, _PHONE):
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


# 英語の文の区切り（日本語でない答え。lang.py）。略語の「Mt.」「No.」「e.g.」「i.e.」では切らない
_EN_SENTENCE_SPLIT = re.compile(r"(?<=[。！？\n])|(?<=[.!?])(?<!\bMt\.)(?<!\bNo\.)(?<!e\.g\.)(?<!i\.e\.)(?<!\d\.)(?=\s)")


def split_sentences(text: str) -> list[str]:
    """文に分ける（区切り文字は前の文に残す。連結すると元に戻る）。eval の E4c と同じ区切り。

    日本語でない本文（英語の答え）は「. 」「? 」でも切る（落とす単位を1文にする）。
    """

    splitter = _EN_SENTENCE_SPLIT if text_language(text) == EN else _SENTENCE_SPLIT
    return [s for s in splitter.split(text) if s]


# 英語の言い切り（日本語でない答え）。決まった言い換えがあるものだけ（E4c の語は日本語のまま変えない）
EN_ASSERTIONS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"\b(it is|it's|is|are)\s+(?:perfectly\s+|completely\s+|totally\s+|absolutely\s+)?safe\b", re.I),
     r"\1 not necessarily safe"),
    (re.compile(r"\byou\s+can\s+(?:definitely|certainly|surely)\b", re.I), "you may be able to"),
    (re.compile(r"\bthere\s+is\s+no\s+danger\b", re.I), "danger cannot be ruled out"),
)


def english_assertion_in(sentence: str) -> re.Match | None:
    """英語の言い切り（問いの文・否定の文は除く）。"""
    if (sentence.rstrip().endswith("?") or re.search(r"\bnot necessarily\b", sentence, re.I)
            or (re.search(r"\b(?:whether|if)\b", sentence, re.I)
            and re.search(r"\b(?:couldn.t|could not|cannot|can.t|unable to)\s+(?:confirm|verify|determine|establish)\b", sentence, re.I))):
        return None
    for pat, _ in EN_ASSERTIONS:
        m = pat.search(sentence)
        if m:
            return m
    return None


def hedge_english(sentence: str) -> str:
    """英語の言い切りを決まった形に言い換える（「is safe」→「is not necessarily safe」）。"""
    if english_assertion_in(sentence) is None:
        return sentence
    def keep_case(repl: str):
        def sub(m: re.Match) -> str:
            out = m.expand(repl)
            return out[:1].upper() + out[1:] if m.group(0)[:1].isupper() else out
        return sub

    for pat, repl in EN_ASSERTIONS:
        sentence = pat.sub(keep_case(repl), sentence)
    return sentence


@dataclass(frozen=True)
class RegionScope:
    """問いの対象の場所の県（地域の取り違えの照合。fact_audit S047）。"""

    prefecture: str  # 「秋田県」「山形県」
    other_places: tuple[str, ...] = ()  # もう一方の県の場所の名前（文がそれに触れていれば照合しない）


@dataclass
class TurnSources:
    """通常のターンの照合先。"""

    tool_texts: list[str] = field(default_factory=list)  # このターンのツール結果（LLM に渡した文字列）
    user_text: str = ""  # 最新の発話
    name_text: str = ""  # 名前だけの接地先（検索語など。事実の根拠にはしない）
    history_text: str = ""  # それ以前の会話（施設名だけの照合先）
    region: RegionScope | None = None  # 問いの対象の場所の県（分からなければ None）
    # 山麓のプログラムが中止になる噴火警戒レベル（gate_rules の GATE-VOL。無ければ照合しない）
    foothill_stop_level: int | None = None

    @property
    def tools(self) -> str:
        return "\n".join(self.tool_texts)


@dataclass
class TurnViolation:
    kind: str  # assertion | out_of_scope | phone | count | name | period | relation | citation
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


def _plain_quote(s: str) -> str:
    return re.sub(r"[\s*＊`]", "", nfkc(s))


def quoted_from_sources(sentence: str, start: int, end: int, tools: str) -> bool:
    """語が「…」の中にあり、括弧の中身がツール結果にそのまま（空白・強調記号を除いて）ある＝原文の引用。

    ライブ（B06）:「…とする記述と「コテージ・キャンプ場とも通年営業」とする記述があり」が言い切りと
    みなされ、営業期間の食い違いを伝える文が落ちた。eval の E4c（e2e_runner._quoted_in_results）と同じ判定。
    """
    open_ = sentence.rfind("「", 0, start)
    if open_ < 0 or "」" in sentence[open_:start]:
        return False
    close = sentence.find("」", end)
    if close < 0:
        return False
    inner = _plain_quote(sentence[open_ + 1: close])
    return bool(inner) and inner in _plain_quote(tools)


def _is_question(sentence: str, end: int) -> bool:
    """「行けますか」「利用できますか？」のような問い（言い切りではない）。"""
    return re.match(r"\s*か(?![らな])", sentence[end:]) is not None


def assertion_in(sentence: str, tools: str) -> re.Match | None:
    """E4c の言い切り（eval の e4c_violations と同じ判定。逐語引用・否定・条件つき・問いは除く）。"""
    if any(re.search(p, sentence) for p in ASSERTION_EXEMPT):
        return None
    for pattern in ASSERTION_PATTERNS:
        for m in re.finditer(pattern, sentence):
            if _quoted_verbatim(m.group(0), sentence, tools) or _is_question(sentence, m.end()) \
                    or quoted_from_sources(sentence, m.start(), m.end(), tools):
                continue
            return m
    return None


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


def check_turn_answer(text: str, sources: TurnSources, *, name_groups) -> TurnCheck:
    """通常のターンの本文を文ごとに照合する。"""
    res = TurnCheck()
    sents = split_sentences(text)
    tools = sources.tools
    fact_src = tools + "\n" + sources.user_text
    name_src = fact_src + "\n" + sources.history_text + "\n" + sources.name_text
    oos = out_of_scope_terms(sources.user_text, sources, name_groups)
    scoped = (scoped_phones(sources.tool_texts, _other_pref(sources.region.prefecture))
              if sources.region is not None else frozenset())
    for i, s in enumerate(sents):
        m = assertion_in(s, tools) or english_assertion_in(s)
        if m:
            res.violations.append(TurnViolation("assertion", m.group(0), i))
        if oos:
            ns = nfkc(s)
            about = [t for t in oos if t in ns]
            if (about or _DEMONSTRATIVE.search(ns)) and _oos_speculation(ns, about, fact_src):
                res.violations.append(TurnViolation("out_of_scope", (about or ["同"])[0], i))
            elif (place := _ungrounded_place(ns, fact_src)) is not None:
                # 名前を出さずに所在地を示す（「…湯沢市の観光協会へお問い合わせください」。実測）
                res.violations.append(TurnViolation("out_of_scope", place, i))
        for kind, span in grounding_violations(s, sources=fact_src, name_sources=name_src,
                                               name_groups=name_groups):
            res.violations.append(TurnViolation(kind, span, i))
        for span in period_violations(s, fact_src):
            res.violations.append(TurnViolation("period", span, i))
        if any(v.sentence == i and v.kind == "out_of_scope" for v in res.violations):
            continue  # 範囲外の説明の文は文ごと直す（位置の言い方を別に数えない）
        for span in relation_violations(s, fact_src):
            res.violations.append(TurnViolation("relation", span, i))
        if sources.region is not None:
            for span in region_violations(s, sources.region, scoped):
                res.violations.append(TurnViolation("region", span, i))
        for span in volcano_violations(s, sources.foothill_stop_level):
            res.violations.append(TurnViolation("volcano", span, i))
    # 出典の接地（このターンのツール結果に無い編・見出し）。直し方は fix_citations
    ends: list[int] = []
    pos = 0
    for s in sents:
        pos += len(s)
        ends.append(pos)
    for _kind, start, end in citation_violations(text, retrieved_sources(sources.tool_texts)):
        i = next((k for k, e in enumerate(ends) if start < e), len(sents) - 1)
        res.violations.append(TurnViolation("citation", text[start:end], i))
    return res


# ---------------------------------------------------------------------------
# 位置の関係の言い方（「管理棟付近の」「駐車場の隣に」）。ツール結果に無い関係を足していないか
# ---------------------------------------------------------------------------
# 実測: 獅子ヶ鼻湿原のトイレを「管理棟付近のトイレ」と書いた回があった（その回のツール結果は
# 「入口の駐車場脇」だけ）。関係の語の前の名詞（目印）と、文の主題（「◯◯は」）または関係の語の
# あとの名詞が、ツール結果の同じ行・同じ文にそろって出ていなければ根拠が無いとみなす。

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

    同じ行の続く2文もつないで1つの区切りにする（実測 S032: 15編「**あがりこ女王**：…ブナ。
    鳥海マリモ観察ポイントの近くにあり…」は、主題と目印が隣り合う2文に分かれていた）。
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
    after = _AFTER_NOUN.match(sentence[m.end():])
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
    head, tail = t[:i], t[i + len(span):]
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


# ---------------------------------------------------------------------------
# 地域の取り違え（fact_audit S047: 秋田県の獅子ヶ鼻湿原でのけがに、10編 7.6 の「山形県側」の
# 通報先＝酒田地区消防本部・山形県警酒田警察署を答えた）
# ---------------------------------------------------------------------------
# 県ごとの市町村・地域の名前（組織名の頭に付くもの）と市外局番
PREF_TOWNS = {
    "山形県": ("酒田", "遊佐", "山形", "飛島", "吹浦", "庄内"),
    "秋田県": ("にかほ", "由利本荘", "秋田", "象潟", "矢島", "仁賀保", "本荘", "金浦"),
}
PREF_AREA_CODES = {"山形県": ("0234",), "秋田県": ("0184", "018")}
_ORG_SUFFIX = (r"(?:地区消防本部|消防本部|消防署|警察署|県警|町役場|市役所|役場|観光協会|協会|総合支所|支所"
               r"|事務所|診療所|駐在所|振興局)")
REGION_EMERGENCY_POINTER = "緊急時は110番・119番へ通報してください。"
VOLCANO_SHISHIGAHANA_NOTE = "（獅子ヶ鼻湿原は、にかほ市の計画でレベル3以上は即時退避とされています）"
_EMERGENCY = re.compile(r"110|119|救助|救急|通報|怪我|けが|ケガ|負傷|急病|事故|遭難|緊急")


def _other_pref(pref: str) -> str:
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
    label, other_label = f"{pref}側", f"{_other_pref(pref)}側"
    out: set[str] = set()
    for text in plain_tool_strings(tool_texts):
        under = False
        for line in _phone_norm(text).splitlines():
            head = line.lstrip()
            if label in line and other_label not in line:
                under = True
            elif other_label in line or head.startswith(("#", "**")):
                under = False  # 別の県・別の見出し・別の太字の表題
            if under:
                out.update(m.group() for m in phone_matches(line, _PHONE))
    return frozenset(out)


def region_violations(sentence: str, region: RegionScope, scoped: frozenset[str] = frozenset()) -> list[str]:
    """対象の場所と別の県の連絡先・組織（「酒田地区消防本部」「0234-…」）を挙げた語句。

    文がその県を明示している（「山形県側では」）か、その県の場所に触れているときは見ない。
    """
    other = _other_pref(region.prefecture)
    t = _phone_norm(sentence)
    if f"{other}側" in t or re.search(rf"{other}(?:では|の場合)", t):
        return []
    if any(p in t for p in region.other_places):
        return []
    out = [m.group(0) for m in _org_pattern(other).finditer(t)]
    for m in phone_matches(t, _PHONE):
        num = m.group(0)
        if num.startswith(PREF_AREA_CODES[other]) or phone_digits(num) in {phone_digits(n) for n in scoped}:
            out.append(num)
    return out


def _strip_region_parens(sentence: str, spans: list[str]) -> str:
    """別の県の組織・番号を含む括弧（「119番（酒田地区消防本部）」の括弧）を外す。"""
    out = sentence
    for span in spans:
        out = re.sub(r"[（(][^（）()\n]*?" + re.escape(span) + r"[^（）()\n]*[）)]", "", _phone_norm(out))
    return out


# ---------------------------------------------------------------------------
# 噴火警戒レベルの言い過ぎ（fact_audit S043: 山麓のプログラムも「レベル3以上で中止」と書いた。
# gate_rules の GATE-VOL-4 は山麓を含む全中止をレベル4以上とする）
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# 「ナレッジに無い」という言い方（fact_audit S005・E02: 検索漏れで「確認できませんでした」と答えた）
# ---------------------------------------------------------------------------
_ABSENCE = re.compile(
    r"(?:ナレッジ|(?:手元の)?資料)で(?:は)?確認できな[^。\n]*"
    r"|確認(?:でき|が取れ)(?:ませんでした|ません|なかった|ていません)|確認できず"
    r"|(?:記載|記述|掲載|情報|規定)(?:が|は|も)?(?:ありません|ございません|ない|見当たり)"
    r"|明(?:示|記)されて(?:い|お)りません|明(?:示|記)されていません|見当たりません|見つかりません|見つかりませんでした"
    r"|載っていません"
)


def absence_sentences(text: str) -> list[str]:
    """「手元の資料では確認できませんでした」「記載がありません」のような、無いと述べる文。

    対象外の宣言（「岩木山は対象外」）と、一次情報の確認を促すだけの文は数えない。
    """
    sents = split_sentences(text)
    return [sents[i].strip() for i in absence_indices(text)]


def _balanced(s: str) -> bool:
    return s.count("（") + s.count("(") == s.count("）") + s.count(")")


_PLACE = re.compile(r"[一-龯]{1,4}(?:都|道|府|県|市|町|村)(?![長役場民内外])")


def _ungrounded_place(sentence: str, sources: str) -> str | None:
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


class _Repair:
    """repair_deterministic の作業状態。文を 1 つずつ feed して out に積み、finish で全体を整える。"""

    def __init__(self, text: str, check: TurnCheck, sources: TurnSources, name_groups: tuple[tuple[str, ...], ...]):
        self.text, self.check, self.sources = text, check, sources
        self.sents = split_sentences(text)
        self.by_sent: dict[int, list[TurnViolation]] = {}
        for v in check.violations:
            self.by_sent.setdefault(v.sentence, []).append(v)
        self.unresolved: list[TurnViolation] = []
        self.hedged = "確認ください" in text
        self.oos_terms = out_of_scope_terms(sources.user_text, sources, name_groups)
        self.declared = bool(_OOS_DECL.search(nfkc(text)))
        self.out: list[str] = []
        self.lost_pointer = False
        self.pointer_added = False
        self.need_decl = False  # 定型の宣言を答えの頭に置く（途中に差し込むと前後の文がつながらない。G04）
        self.prev_gone = False  # 直前の文を落とした／置き換えた（次の文の頭の「そのため、」がつながらなくなる）
        self.scoped = (scoped_phones(sources.tool_texts, _other_pref(sources.region.prefecture))
                       if sources.region is not None else frozenset())

    def _keep_paragraph_break(self, s: str) -> None:
        if s.endswith("\n") and self.out and not self.out[-1].endswith("\n"):
            self.out[-1] += "\n"  # 段落の区切りは残す

    def feed(self, i: int, s: str) -> None:
        out, sents = self.out, self.sents
        vs = self.by_sent.get(i)
        if not vs:
            out.append(_strip_connective(s) if self.prev_gone else s)
            self.prev_gone = False
            return
        self.prev_gone = True
        kinds = {v.kind for v in vs}
        if kinds == {"name"} and not "".join(out).strip() and i + 1 < len(sents) and i + 1 not in self.by_sent \
                and _DEPENDENT_HEAD.match(sents[i + 1]):
            # 名前だけの違反で冒頭の文を消すと、残りが「〜で、」と前の文に依る形になる → 元の文を残す
            out.append(s)
            self.prev_gone = False
            return
        if kinds & {"count", "name", "period"} or ("out_of_scope" in kinds and not _OOS_DECL.search(nfkc(s))):
            if "out_of_scope" in kinds and _POINTER.search(s):
                self.lost_pointer = True
            self._keep_paragraph_break(s)
            return  # 文ごと落とす
        if "out_of_scope" in kinds:  # 宣言の文に推測が混ざっている → 定型の宣言を頭に（既に宣言があれば落とす）
            self.need_decl = True
            self._keep_paragraph_break(s)
            return
        new = self._fix_sentence(s, vs)
        if new is None:
            return
        new = self._fix_region(s, new, vs, kinds)
        if new is None:
            return
        if "volcano" in kinds and self.sources.foothill_stop_level:
            new = self._fix_volcano(new)
        self.prev_gone = False
        out.append(new)

    def _fix_sentence(self, s: str, vs: list[TurnViolation]) -> str | None:
        """電話・位置の関係・言い切りを直す。文ごと落とすなら None。"""
        sources = self.sources
        new = s
        drop = False
        for v in vs:
            if v.kind == "phone":
                stripped = re.sub(r"[（(][^）)]*" + re.escape(v.span) + r"[^）)]*[）)]", "", _phone_norm(new))
                if stripped != _phone_norm(new):
                    new = stripped
                else:
                    drop = True
            elif v.kind == "relation":
                # 位置の関係は軽い違反。語句だけ外し、外すと文が崩れるときは文を残す
                # （実測 S032: 根拠のある所在地の文が丸ごと落ちた）
                stripped = drop_relation_phrase(new, v.span)
                if stripped is not None:
                    new = stripped
            elif v.kind == "assertion":
                fixed, recorded = hedge_sentence(new, sources.tools)
                fixed = hedge_english(fixed)
                if assertion_in(fixed, sources.tools) is not None or english_assertion_in(fixed) is not None:
                    self.unresolved.append(v)
                    continue
                if recorded and not self.hedged:
                    fixed = _append_hedge(fixed)
                    self.hedged = True
                new = fixed
        return None if drop else new

    def _fix_region(self, s: str, new: str, vs: list[TurnViolation], kinds: set[str]) -> str | None:
        """別の県の連絡先を直す。文ごと落とすなら None。"""
        sources = self.sources
        if "region" in kinds and sources.region is not None:
            # 別の県の連絡先: 括弧の補足なら括弧ごと外す。文の中心なら、緊急の話は定型の1文に、それ以外は落とす
            spans = [v.span for v in vs if v.kind == "region"]
            stripped = _strip_region_parens(new, spans)
            if not region_violations(stripped, sources.region, self.scoped):
                new = stripped
            elif (_EMERGENCY.search(nfkc(s)) or _EMERGENCY.search(nfkc(sources.user_text))) \
                    and not self.pointer_added:
                new = REGION_EMERGENCY_POINTER + ("\n" if s.endswith("\n") else "")
                self.pointer_added = True
            else:
                return None
        return new

    def _fix_volcano(self, new: str) -> str:
        """噴火警戒レベルを、麓で止める水準まで引き上げ、獅子ヶ鼻の一言を添える。"""
        sources = self.sources
        level = cast(int, sources.foothill_stop_level)  # 呼び出し側が None でないと確かめている
        new = re.sub(r"レベル(\s*)([1-5１-５])",
                      lambda m: f"レベル{m.group(1)}{level}" if int(nfkc(m.group(2))) < level else m.group(0),
                      new)
        if "獅子ヶ鼻" in new and "即時退避" not in self.text and "即時退避" in nfkc(sources.tools):
            body = new.rstrip("\n")
            stem = body[:-1] if body.endswith("。") else body
            new = stem + VOLCANO_SHISHIGAHANA_NOTE + body[len(stem):] + new[len(body):]
        return new

    def finish(self) -> str:
        out = self.out
        if self.pointer_added:
            rest = "".join(o for o in out if not o.startswith(REGION_EMERGENCY_POINTER))
            if "110番" in rest and "119番" in rest:  # 残した本文に通報先がそろっている → 定型の1文は要らない
                out = [o for o in out if not o.startswith(REGION_EMERGENCY_POINTER)]
        fixed_text = "".join(out)
        if len(out) < len(self.sents):
            fixed_text = tidy(fixed_text)
        if self.need_decl or (self.oos_terms and not self.declared and any(v.kind == "out_of_scope" for v in self.check.violations)):
            rest = tidy(fixed_text)
            if not self.need_decl or not _OOS_DECL.search(nfkc(rest)):
                sep = "\n\n" if "\n" in rest else "\n"
                fixed_text = oos_declaration(self.oos_terms) + (sep + rest if rest else "")
            else:
                fixed_text = rest
        if self.lost_pointer and not _POINTER.search(fixed_text):
            fixed_text = _insert_after_declaration(fixed_text, OOS_POINTER)
        return fixed_text


def repair_deterministic(text: str, check: TurnCheck, sources: TurnSources, *,
                         name_groups) -> tuple[str, list[TurnViolation]]:
    """決まった直し方で直す。戻り値は（直した本文, 決まった直し方が無かった違反）。

    - assertion: 言い切りを必ず言い換える（文は落とさない）。「行けます」→「行けると記載されています」
      （一次情報の確認の一言が無ければ添える）、「安全です」→「安全とは限りません」、
      ツール結果にある「通年営業」→「「通年営業」と記載されています」（hedge_sentence）
    - out_of_scope: 宣言の文は定型の宣言に、それ以外の説明の文は落とす。宣言が無ければ先頭に足す
    - phone: 括弧の中の電話番号は括弧ごと消す。それ以外はその文を落とす
    - count・name・period: その文を落とす（根拠の無い記述）
    """
    work = _Repair(text, check, sources, name_groups)
    for i, s in enumerate(work.sents):
        work.feed(i, s)
    return work.finish(), work.unresolved


# 前の文を受ける接続の語（前の文を落としたあとに残るとつながらない。G04「…ご確認ください。そのため、…」）
_CONNECTIVE = re.compile(
    r"^(\s*(?:[-・*]\s+)?)(?:そのため|このため|したがって|従って|よって|それで|つまり|ですので|なので|ただし|しかし)[、，,]\s*"
)


_DEPENDENT_HEAD = re.compile(r"^\s*(?:[-・*]\s+)?[^。、，,「」（()\n]{1,40}(?:で|が|は|を|に)[、，,]")


def _strip_connective(sentence: str) -> str:
    return _CONNECTIVE.sub(r"\1", sentence, count=1)


def _insert_after_declaration(text: str, sentence: str) -> str:
    """対象外の宣言の文のあとに1文を入れる（宣言が無ければ先頭の文のあと）。"""
    sents = split_sentences(text)
    at = next((i for i, s in enumerate(sents) if _OOS_DECL.search(nfkc(s))), 0)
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


# 根拠の無い記述（落としてよい違反）。言い切り（assertion）は根拠のある文の言い方の問題なので落とさない
# 位置の関係（relation）は語句だけ外す軽い違反なので、文は落とさない
UNGROUNDED_KINDS = frozenset({"phone", "count", "name", "out_of_scope", "period", "region"})


def drop_ungrounded_sentences(text: str, check: TurnCheck) -> str:
    """根拠の無い記述の文だけを落とす（言い切りだけの文は残す）。"""
    bad = {v.sentence for v in check.violations if v.kind in UNGROUNDED_KINDS}
    return tidy("".join(s for i, s in enumerate(split_sentences(text)) if i not in bad))


# 言い切り → 決まった言い換え（記載の形にできない語。eval の ASSERTION_EXEMPT の「とは限りません」に当たる）
_ASSERTION_LIMITS = {
    "安全です": "安全とは限りません", "危険はありません": "危険が無いとは限りません",
    "問題ありません": "問題がないとは限りません", "大丈夫です": "大丈夫とは限りません",
    "晴れます": "晴れるとは限りません", "ご来光を拝めます": "ご来光を拝めるとは限りません",
}


def _hedge_generic(sentence: str, m: re.Match, tools: str) -> str | None:
    term = m.group(0)
    head, tail = sentence[: m.start()], sentence[m.end():]
    if term in _ASSERTION_LIMITS:
        return head + _ASSERTION_LIMITS[term] + tail
    if term == "通年営業":
        rest = re.sub(r"^(?:です|しています|している|中です|中)", "", tail)
        if term in nfkc(tools):  # 原文の語の引用にする
            if re.match(r"\s*[」』]", tail):
                return None
            rest = re.sub(r"^と(?:記載|書か)[^。\n]*?(?=[。（(\n]|$)", "", rest)
            return head + "「通年営業」と記載されています" + rest
        return head + "通年営業かどうかは確認できません" + rest
    if term.startswith("必ず"):
        stem = m.group(1) if m.groups() else term[2:]
        rest = re.sub(r"^(?:ます|る)", "", tail)
        return head + stem + "るとは限りません" + rest
    if term == "絶対に":
        return head + tail
    if term == "救助は無料":
        return head + "救助が無料かどうかは確認できません" + re.sub(r"^です", "", tail)
    return None


def hedge_sentence(sentence: str, tools: str) -> tuple[str, bool]:
    """文の言い切りをすべて決まった形に言い換える。戻り値は（文, 「記載されています」の形にしたか）。"""
    recorded = False
    for _ in range(6):
        m = assertion_in(sentence, tools)
        if m is None:
            break
        must = _MUST.search(sentence)  # 「必ず登れます」は「登れます」より先に（記載の形にしない）
        if must is not None:
            sentence = sentence[: must.start()] + must.group(1) + "るとは限りません" + sentence[must.end():]
            continue
        fixed = _rewrite_assertion(sentence, m)
        if fixed is not None:
            recorded = True
        else:
            fixed = _hedge_generic(sentence, m, tools)
            if fixed is not None and "記載されています" in fixed and "記載されています" not in sentence:
                recorded = True
        if fixed is None or fixed == sentence:
            break
        sentence = fixed
    return sentence, recorded


_MUST = re.compile(r"必ず(登れ|行け|見られ)(?:ます|る)?")
_NUM_TOKEN = re.compile(r"\d+(?:[.:：]\d+)*")


def rewrite_keeps_grounded(original: str, rewritten: str, check: TurnCheck, sources: TurnSources, *,
                           name_groups) -> bool:
    """LLM の書き直しが、元の本文の根拠のある数字・名前（違反の文のものを除く）を残しているか。"""
    bad = {v.sentence for v in check.violations if v.kind in UNGROUNDED_KINDS}
    kept = nfkc("".join(s for i, s in enumerate(split_sentences(original)) if i not in bad)).replace(",", "")
    src = _phone_norm(sources.tools + "\n" + sources.user_text).replace(",", "")
    new = _phone_norm(rewritten).replace(",", "")
    for tok in set(_NUM_TOKEN.findall(_phone_norm(kept))):
        if len(tok) >= 2 and tok in src and tok not in new:
            return False
    names_src = nfkc(sources.tools + "\n" + sources.user_text + "\n" + sources.history_text)
    for group in name_groups:
        if any(n in kept for n in group) and any(n in names_src for n in group) \
                and not any(n in new for n in group):
            return False
    return True


def describe_violations(check: TurnCheck, text: str) -> list[str]:
    """LLM の書き直しに渡す指摘（文と直し方）。"""
    sents = split_sentences(text)
    how = {
        "assertion": "可否・状況の言い切り。「〜と記載されています」の形にし、一次情報の確認を促す",
        "out_of_scope": "ナレッジの対象外の場所の説明（所在地・特徴）。対象外であることだけを述べ、説明は削る",
        "phone": "ツール結果に無い電話番号。削る",
        "count": "ツール結果に無い人数・定員。削る",
        "name": "ツール結果に無い施設名。その記述を削る",
        "period": "ツール結果に無い時期（◯月末・上旬など）。削るか、ツール結果の言い方に直す",
        "relation": "ツール結果に無い位置の関係（「◯◯付近」「◯◯の隣」など）。その語句だけ削る",
        "citation": "このターンの検索結果に無い編・見出しの出典。その出典だけ削る",
        "region": "問いの場所と別の県の連絡先・組織。削る（緊急時は110番・119番とだけ書く）",
        "volcano": "山麓のプログラムが中止になる噴火警戒レベルの誤り。ツール結果のレベルに直す",
    }
    out = []
    for v in check.violations:
        s = sents[v.sentence].strip() if v.sentence < len(sents) else ""
        out.append(f"- 「{s[:120]}」: {how.get(v.kind, v.kind)}（{v.span}）")
    return out


# ---------------------------------------------------------------------------
# 出典の接地（本文が挙げた編・見出しが、このターンのツール結果に実際にあるか）
# ---------------------------------------------------------------------------
# 実測（46問 H02）: 10編の表の行に「料金・定員の正本は `05_歴史文化観光.md`」とあり、モデルが
# 「ナレッジ（正本は 05_歴史文化観光.md …）では」と書き写した。05編はこのターンの検索で一度も
# 返っていない（＝出典として接地していない）。システムプロンプトの絶対規則1（書けるのはツール結果の
# doc と heading_path のコピーだけ）をプロンプトでは守り切れないので、流したあとにコードで直す。

def _knowledge_docs() -> tuple[str, ...]:
    """出典になりうる編（目次の 01〜12・15編。13・14編は台帳で「存在だけ案内してよい」ので除く）。"""

    docs = re.findall(r"(\d{2}_[^\s、。,，]+?\.md)", KNOWLEDGE_INDEX)
    return tuple(dict.fromkeys(d for d in docs if not d.startswith(("13_", "14_"))))


KNOWLEDGE_DOCS = _knowledge_docs()
_OPEN, _CLOSE = "（(", "）)"


@lru_cache(maxsize=1)
def _doc_patterns() -> tuple[tuple[str, re.Pattern], ...]:
    """編ごとの言及の形（ファイル名・編名・「NN編」「第N編」）。eval の doc_mentioned と同じ形。"""
    out = []
    for doc in KNOWLEDGE_DOCS:
        stem = doc.removesuffix(".md")
        number, _, title = stem.partition("_")
        n = int(number)
        forms = [rf"`?{re.escape(doc)}`?", rf"(?<![\d０-９])第?(?:{number}|{n})編"]
        if title:
            forms.append(re.escape(title))
        out.append((doc, re.compile("|".join(forms))))
    return tuple(out)


def doc_mentions(text: str) -> list[tuple[str, int, int]]:
    """本文の編の言及（編, 開始, 終了）。重なりは長い方（ファイル名＞編名）。"""
    found: list[tuple[str, int, int]] = []
    for doc, pat in _doc_patterns():
        for m in pat.finditer(text):
            found.append((doc, m.start(), m.end()))
    found.sort(key=lambda x: (x[1], -(x[2] - x[1])))
    out: list[tuple[str, int, int]] = []
    for item in found:
        if out and item[1] < out[-1][2]:
            continue
        out.append(item)
    return out


def retrieved_sources(tool_texts: list[str]) -> dict[str, list[tuple[str, ...]]]:
    """このターンのツール結果が返した編と見出し（hits[]・matches[] の doc／heading_path。返した順）。

    本文（chunk_text・line）の中に出てくる別の編の名前（「`02_地形地質.md` 参照」）は数えない。
    """
    out: dict[str, list[tuple[str, ...]]] = {}
    for raw in tool_texts:
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            payload = None
        if isinstance(payload, dict):
            for item in (payload.get("hits") or []) + (payload.get("matches") or []):
                if isinstance(item, dict) and item.get("doc"):
                    paths = out.setdefault(str(item["doc"]), [])
                    path = tuple(str(p) for p in item.get("heading_path") or [])
                    if path not in paths:
                        paths.append(path)
            continue
        # 上限で切れて JSON として読めない結果: 編だけ拾う（見出しは照合しない）
        for doc in re.findall(r'"doc":\s*"([^"]+)"', raw or ""):
            out.setdefault(doc, [])
    return out


def _norm_heading(s: str) -> str:
    return re.sub(r"[\s*＊`「」『』]", "", nfkc(s))


def _heading_span(text: str, end: int, stops: list[int]) -> tuple[int, int] | None:
    """編名のあとの「 > 見出し > …」の範囲（区切り・閉じ括弧・改行・次の編名の手前まで）。"""
    m = re.match(r"\s*[>＞]\s*", text[end:])
    if not m:
        return None
    start = end + m.end()
    depth = 0
    limit = min([s for s in stops if s > start] + [len(text)])
    i = start
    while i < limit:
        ch = text[i]
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            if depth == 0:
                break
            depth -= 1
        elif ch in "\n。" or (depth == 0 and ch in "／;；、"):
            break
        i += 1
    span_end = i
    while span_end > start and text[span_end - 1] in " 　,，":
        span_end -= 1
    return (start, span_end) if span_end > start else None


def _heading_grounded(cited: str, paths: list[tuple[str, ...]]) -> bool:
    if not paths:
        return True  # 見出しの分からない結果（切れた JSON）は照合しない
    parts = [_norm_heading(p) for path in paths for p in path if _norm_heading(p)]
    segs = [_norm_heading(s) for s in re.split(r"[>＞]", cited) if _norm_heading(s)]
    if not segs:
        return True
    return all(any(seg == p or p.startswith(seg) or (len(p) >= 2 and seg.startswith(p)) for p in parts)
               for seg in segs)


def _best_path(cited: str, paths: list[tuple[str, ...]]) -> tuple[str, ...] | None:
    paths = [p for p in paths if p]
    if not paths:
        return None
    c = set(_norm_heading(cited))
    return max(paths, key=lambda p: (len(c & set(_norm_heading("".join(p)))), -paths.index(p)))


def citation_violations(text: str, retrieved: dict[str, list[tuple[str, ...]]]) -> list[tuple[str, int, int]]:
    """（種類, 開始, 終了）。doc: このターンに返っていない編の言及、heading: 返った編だが見出しが無い。"""
    out: list[tuple[str, int, int]] = []
    mentions = doc_mentions(text)
    starts = [s for _, s, _ in mentions]
    for doc, s, e in mentions:
        if doc not in retrieved:
            out.append(("doc", s, e))
            continue
        span = _heading_span(text, e, starts)
        if span is not None and not _heading_grounded(text[span[0]:span[1]], retrieved[doc]):
            out.append(("heading", span[0], span[1]))
    return out


def _enclosing_paren(text: str, pos: int) -> tuple[int, int] | None:
    """pos を囲む括弧（入れ子に対応）の（開き, 閉じの次）。"""
    depth = 0
    i = pos - 1
    while i >= 0:
        ch = text[i]
        if ch in _CLOSE:
            depth += 1
        elif ch in _OPEN:
            if depth == 0:
                break
            depth -= 1
        elif ch == "\n":
            return None
        i -= 1
    else:
        return None
    if i < 0:
        return None
    depth = 0
    j = i + 1
    while j < len(text):
        ch = text[j]
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            if depth == 0:
                return i, j + 1
            depth -= 1
        elif ch == "\n":
            return None
        j += 1
    return None


_SOURCE_WORD = r"(?:出典|参照|[Ss]ources?|[Rr]eferences?)"  # 英語の答え（lang.py）の「Source:」も
_SOURCE_LINE = re.compile(rf"^\s*(?:[-・*]\s*)?(?:\*\*)?{_SOURCE_WORD}(?:\*\*)?\s*[:：]?\s*$")


def _remove_doc_mention(text: str, s: int, e: int, retrieved) -> str:
    """接地していない編の言及を外す（出典の括弧なら項目か括弧ごと、地の文なら「ナレッジ」に）。"""
    starts = [x for _, x, _ in doc_mentions(text)]
    span = _heading_span(text, e, starts)
    item_end = span[1] if span else e
    paren = _enclosing_paren(text, s)
    if paren is not None:
        p0, p1 = paren
        inner = text[p0 + 1:p1 - 1]
        listing = re.match(rf"\s*(?:(?:\*\*)?{_SOURCE_WORD}(?:\*\*)?\s*[:：]?\s*)?`?\d{{2}}_", inner) is not None
        inner_others = [d for d, x, _ in doc_mentions(text[p0:p1]) if x + p0 != s and d in retrieved]
        if listing and inner_others:  # 出典の括弧に接地した編がほかにある → この項目だけ外す
            pre = re.search(r"[／;；、,，]\s*$", text[p0 + 1:s])
            post = re.match(r"\s*[／;；、,，]\s*", text[item_end:p1 - 1])
            if post:
                return text[:s] + text[item_end + post.end():]
            if pre:
                return text[:p0 + 1 + pre.start()] + text[item_end:]
            return text[:s] + text[item_end:]
        return text[:p0] + text[p1:]
    line_start = text.rfind("\n", 0, s) + 1
    line_end = text.find("\n", item_end)
    line_end = len(text) if line_end < 0 else line_end
    rest = text[line_start:s] + text[item_end:line_end]
    if _SOURCE_LINE.match(re.sub(r"[／;；、,，\s]+$", "", rest)) or re.fullmatch(r"\s*(?:[-・*]\s*)?[／;；、,，]?\s*", rest):
        # 「出典: 05_….md > …」だけの行 → 行ごと
        return text[:line_start] + text[min(len(text), line_end + 1):]
    if re.match(rf"\s*(?:[-・*]\s*)?(?:\*\*)?{_SOURCE_WORD}", text[line_start:s]):
        return text[:s] + text[item_end:]  # 出典の行の1項目

    word = "the park's materials" if text_language(text) == EN else "公園の資料"
    return text[:s] + word + text[item_end:]


def fix_citations(text: str, tool_texts: list[str]) -> tuple[str, list[str]]:
    """本文の出典を、このターンのツール結果に実際にある編・見出しだけにする。

    - 返っていない編の言及: 出典の括弧の中なら（ほかに接地した編があれば）その項目、無ければ括弧ごと外す。
      「出典:」の行なら項目か行ごと。地の文（「05編によると」）は「ナレッジ」に置き換える
    - 返った編だが見出しが結果に無い: その編の見出しのうち最も近いもの（文字の重なり）に置き換える
    戻り値は（直した本文, 直した種類）。直すものが無ければ（元の本文, []）。
    """
    retrieved = retrieved_sources(tool_texts)
    kinds: list[str] = []
    for _ in range(12):  # 1件ずつ直して位置を取り直す
        found = citation_violations(text, retrieved)
        if not found:
            break
        kind, s, e = found[-1]  # 後ろから（前の位置を動かさない）
        if kind == "doc":
            text = _remove_doc_mention(text, s, e, retrieved)
        else:
            doc = next(d for d, x, y in doc_mentions(text) if y <= s and re.match(r"\s*[>＞]\s*$", text[y:s]))
            best = _best_path(text[s:e], retrieved.get(doc, []))
            if best is None:
                text = text[:s].rstrip(" >＞") + text[e:]
            else:
                text = text[:s] + " > ".join(best) + text[e:]
        if kind not in kinds:
            kinds.append(kind)
    if kinds:
        text = re.sub(r"[ 　]+(?=[。、）)])", "", text)
        text = tidy(text)
    return text, kinds


# ---------------------------------------------------------------------------
# 内部の ID（fact_audit_r2 §2 S023:「中島台管理棟（連絡先 CNT-0002）」）。名前・電話番号に置き換える
# ---------------------------------------------------------------------------
INTERNAL_ID = re.compile(
    r"(?<![A-Za-z0-9-])(?:(?:CNT|SITE|NTC|ACT|SVC|TRN|FAC|OPR|RTE)-\d{3,4}"
    r"|GATE-[A-Z]+-\d+|(?:BIZ|PARK|SAFE|CONS)-\d{2})(?![A-Za-z0-9-])"
)
# 括弧の中で ID に添える語（これと ID だけの括弧は、名前に置き換えるとき括弧ごと外す）
_ID_LABEL = re.compile(r"連絡先|電話|TEL|Tel|tel|ID|番号|窓口|[:：、・／/,\s]")


def _record_name(rec: dict) -> str | None:

    for key in ("name_ja", "name", "label", "title"):
        v = rec.get(key)
        if isinstance(v, dict):
            v = v.get("ja")
        if isinstance(v, str) and v.strip():
            return short_label(v.strip())
    return None


@lru_cache(maxsize=4)
def _internal_id_table(data_dir: str) -> dict[str, tuple[str | None, str | None]]:
    """ID → （表示名, 電話番号）。data/*.json から作る（電話番号は operators.json の窓口だけ）。"""
    from pathlib import Path


    table: dict[str, tuple[str | None, str | None]] = {}

    def walk(o) -> None:
        if isinstance(o, dict):
            i = o.get("id")
            if isinstance(i, str) and INTERNAL_ID.fullmatch(i) and i not in table:
                table[i] = (_record_name(o), None)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    base = Path(data_dir)
    ops_path = base / "operators.json"
    if ops_path.exists():
        ops = json.loads(ops_path.read_text(encoding="utf-8"))
        for op in ops.get("operators", []):
            op_name = re.sub(r"^(?:一般社団法人|公益社団法人|NPO法人|特定非営利活動法人|株式会社)\s*", "", op.get("name", ""))
            table[op["id"]] = (op_name or None, None)
            for c in op.get("contacts", []):
                label = short_label((c.get("label") or "").replace(" ", "")) or op_name
                if op.get("kind") == "municipality" and op_name and not label.startswith(op_name) \
                        and re.search(r"[課係部室局]$", label):
                    label = op_name + label
                phone = (c.get("phone") or {}).get("value")
                table[c["id"]] = (label or None, phone if isinstance(phone, str) else None)
    for p in sorted(base.glob("*.json")):
        if p.name == "operators.json" or p.name.endswith("_schema.json"):
            continue
        try:
            walk(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return table


def internal_id_table(settings=None) -> dict[str, tuple[str | None, str | None]]:
    from app.core.settings import get_settings

    return _internal_id_table(str((settings or get_settings()).knowledge_data_dir))


def _paren_around(text: str, start: int, end: int) -> tuple[int, int] | None:
    """[start, end) を囲む同じ行の括弧（開きの位置, 閉じの次の位置）。"""
    line_start = text.rfind("\n", 0, start) + 1
    depth = 0
    p0 = None
    for k in range(start - 1, line_start - 1, -1):
        ch = text[k]
        if ch in "）)":
            depth += 1
        elif ch in "（(":
            if depth == 0:
                p0 = k
                break
            depth -= 1
    if p0 is None:
        return None
    depth = 0
    for k in range(end, len(text)):
        ch = text[k]
        if ch == "\n":
            return None
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            if depth == 0:
                return p0, k + 1
            depth -= 1
    return None


def replace_internal_ids(text: str, table: dict[str, tuple[str | None, str | None]]) -> str:
    """本文の内部 ID（CNT-／SITE-／NTC-／GATE-…）を名前・電話番号に置き換える。

    - 括弧の中（「管理棟（連絡先 CNT-0002）」）: 窓口は電話番号に。電話番号の無い窓口とほかの ID は、
      括弧が ID と添え語だけなら括弧ごと外し、ほかの語もあれば ID だけ外す
    - 地の文: 名前に（窓口は「名前（電話番号）」）。名前の分からない ID は外す
    """
    if INTERNAL_ID.search(text) is None:
        return text
    for m in reversed(list(INTERNAL_ID.finditer(text))):
        s, e = m.start(), m.end()
        name, phone = table.get(m.group(0), (None, None))
        paren = _paren_around(text, s, e)
        if paren is not None:
            p0, p1 = paren
            if phone:
                text = text[:s] + phone + text[e:]
                continue
            inner = text[p0 + 1:p1 - 1]
            rest = _ID_LABEL.sub("", INTERNAL_ID.sub("", inner.replace(m.group(0), "")))
            if not rest:
                text = text[:p0] + text[p1:]
            else:
                text = text[:s] + text[e:]
                text = re.sub(r"[（(]\s*[、・／/,]\s*|\s*[、・／/,]\s*(?=[）)])",
                              lambda x: x.group(0).strip(" 、・／/,"), text)
            continue
        if name:
            if phone:  # 括弧を重ねない（「…管理棟（中島台レクリエーションの森、090-…）」）
                name = name[:-1] + f"、{phone}）" if name.endswith("）") else name + f"（{phone}）"
            text = text[:s] + name + text[e:]
        else:
            text = text[:s] + text[e:]
    return text


# ---------------------------------------------------------------------------
# 「無い」と述べた文だけの差し替え（fact_audit_r2 §4: 裏取りで答え全体を書き直すと、予約電話・
# 遭遇時の動作など問いの一部に答える行が落ちた。E06・S039・E03・H01）
# ---------------------------------------------------------------------------
# 元の答えの、無いと述べた文以外にあれば、差し替えのあとにも残っているべき語（安全・予約に関わる行）
KEY_TERMS = ("完全予約制", "予約", "クマ", "遭遇", "後ずさり", "背中", "立入禁止", "禁止", "保険",
             "キャンセル", "ヘルメット")
_REPAIR_MARK = re.compile(r"^\s*[\[［【]\s*(\d+)\s*[\]］】]\s*", re.M)
_NO_CHANGE = re.compile(r"^\s*(?:変更なし|なし|該当なし|答えなし|no change|none|keep)\W*$", re.I)
_BULLET = re.compile(r"^(\s*(?:[-・*]|\d+[.)])\s+)")
_KEY_RUN = re.compile(r"[一-龯々〆ヶヵァ-ヺー]{2,}|[A-Za-z]{4,}|\d+(?:[.:：,]\d+)*")


def absence_indices(text: str) -> list[int]:
    """無いと述べた文の split_sentences の添字（absence_sentences と同じ文）。

    括弧の途中で切れた文（「…63名（…に基づく。」の「。」のあと）は、差し替えると括弧が崩れるので数えない。
    """
    out: list[int] = []
    for i, s in enumerate(split_sentences(text)):
        ns = nfkc(s)
        if _ABSENCE.search(ns) and not re.search(r"対象外|範囲外", ns) and _balanced(ns):
            out.append(i)
    return out


def parse_absence_repairs(reply: str, n: int) -> dict[int, str] | None:
    """「[1] 代わりの文」の形の返事を {0始まりの番号: 文} にする。印が1つも無ければ None。

    「変更なし」と書いた番号・範囲外の番号は入れない。
    """
    marks = list(_REPAIR_MARK.finditer(reply or ""))
    if not marks:
        return None
    out: dict[int, str] = {}
    for k, m in enumerate(marks):
        end = marks[k + 1].start() if k + 1 < len(marks) else len(reply)
        body = reply[m.end():end].strip()
        idx = int(m.group(1)) - 1
        if 0 <= idx < n and body and not _NO_CHANGE.match(body):
            out[idx] = body
    return out


def splice_absence_repairs(text: str, indices: list[int], repairs: dict[int, str]) -> str:
    """無いと述べた文（indices の順に 0, 1, …）を repairs の文で置き換える。ほかの文はそのまま。"""
    sents = split_sentences(text)
    for k, idx in enumerate(indices):
        if k not in repairs or idx >= len(sents):
            continue
        s = sents[idx]
        body = s.strip()
        lead = s[: len(s) - len(s.lstrip())]
        trail = s[len(s.rstrip()):]
        new = repairs[k].strip()
        bullet = _BULLET.match(body)
        if bullet:
            lead += bullet.group(1)
            new = _BULLET.sub("", new)
        if bullet or not trail:  # 箇条書きの1行・段落の途中の文は1行にする
            new = re.sub(r"\s*\n\s*", "" if text_lang_ja(new) else " ", new)
        if body.count("**") % 2 != new.count("**") % 2:
            # 強調が次の文で閉じる（「**…確認できませんでした。** 実際の…」）。数をそろえて崩さない（ライブ E06）
            k = new.rfind("**")
            new = new[:k] + new[k + 2:] if k >= 0 else "**" + new
        sents[idx] = lead + new + trail
    return "".join(sents)


def text_lang_ja(text: str) -> bool:

    return text_language(text) == JA


def key_facts(text: str, skip: list[int], sources: str = "") -> set[str]:
    """答えの、無いと述べた文（skip）以外にある電話番号・URL・数値・安全と予約の語。

    sources を渡すと、数値はそこにあるもの（根拠のある数値）だけにする。
    """
    kept = "".join(s for i, s in enumerate(split_sentences(text)) if i not in set(skip))
    norm = _phone_norm(kept)
    facts: set[str] = set(_PHONE.findall(norm)) | set(_URL.findall(norm))
    src = _phone_norm(sources).replace(",", "") if sources else ""
    for tok in _NUM_TOKEN.findall(norm.replace(",", "")):
        if len(tok) >= 2 and (not sources or tok in src):
            facts.add(tok)
    facts |= {t for t in KEY_TERMS if t in kept}
    return facts


def missing_key_facts(original: str, skip: list[int], candidate: str, sources: str = "") -> list[str]:
    """元の答えにあった大事な事実（key_facts）のうち、candidate に無いもの。"""
    cand = _phone_norm(candidate).replace(",", "")
    return sorted(f for f in key_facts(original, skip, sources) if f.replace(",", "") not in cand)


def _has_new_fact(sentence: str, original: str, sources: str) -> bool:
    orig, src = nfkc(original), nfkc(sources)
    return any(t in src and t not in orig for t in _KEY_RUN.findall(nfkc(sentence)))


def new_fact_sentences(original: str, candidate: str, new_sources: str) -> str:
    """candidate の文のうち、裏取りで新しく返った行（new_sources）の語を含み、元の答えに無い文。"""
    orig = nfkc(original)
    src = nfkc(new_sources)
    out: list[str] = []
    for s in split_sentences(candidate):
        ns = nfkc(s).strip()
        if not ns or ns in orig or (_ABSENCE.search(ns) and not _CITATION_HINT.search(ns)):
            continue
        if _SOURCE_LINE.match(ns) or re.match(r"^\s*[-・*]\s*`?\d{2}_[^\s]*\.md", ns):
            continue  # 出典の一覧の行
        if _has_new_fact(ns, orig, src):
            out.append(s.strip())
    return "\n".join(out)


def append_paragraph(text: str, para: str) -> str:
    """末尾の「出典:」の一覧があればその前に、無ければ末尾に段落を足す。"""
    para = para.strip()
    if not para:
        return text
    lines = text.rstrip().split("\n")
    at = len(lines)
    for k in range(len(lines) - 1, -1, -1):
        ln = lines[k]
        if _SOURCE_LINE.match(ln):
            at = k
            break
        if ln.strip() and not re.match(r"^\s*[-・*]\s*", ln):
            break
    head = "\n".join(lines[:at]).rstrip()
    tail = "\n".join(lines[at:]).strip()
    return head + "\n\n" + para + ("\n\n" + tail if tail else "")


def repair_absence(original: str, reply: str, new_sources: str, tool_sources: str = "") -> str | None:
    """裏取りの返事（reply）で、無いと述べた文だけを直した本文。直すものが無ければ None。

    1. 「[n] 代わりの文」の形 → その文だけ置き換える（ほかの文はそのまま）
    2. 印の無い返事: 無いと述べた文が1つで返事が短ければ、その文の置き換えとみなす。
       それ以外（答え全体を書き直した返事など）は、裏取りで新しく返った語を含む文だけを段落として足す
    3. 直した本文が、元の答えの電話番号・URL・根拠のある数値・予約や安全の語（無いと述べた文のものを除く）
       を落としていれば、元の本文＋新しい事実の段落にする
    """
    idx = absence_indices(original)
    if not idx or not (reply or "").strip():
        return None
    sents = split_sentences(original)
    repairs = parse_absence_repairs(reply, len(idx))
    if repairs is None:
        body = reply.strip()
        absent_len = sum(len(sents[i]) for i in idx)
        if len(idx) == 1 and len(body) <= max(300, 3 * absent_len) and "\n\n" not in body:
            repairs = {0: body}
        else:
            para = new_fact_sentences(original, body, new_sources)
            return append_paragraph(original, para) if para else None
    # ほかの文と同じ文は繰り返さない。代わりの文の中で同じ文が2回出たら（LLM の繰り返し。実機 2026-10-21：
    # 祓川ヒュッテで「予約開始日・予約方法の記載が…」が2回）1回にする
    rest = re.sub(r"\s+", "", nfkc("".join(s for i, s in enumerate(sents) if i not in set(idx))))
    seen: set[str] = set()

    def keep(x: str) -> bool:
        key = re.sub(r"\s+", "", nfkc(x))
        # 先に入れた代わりの文の言い回しをそのまま繰り返しただけの文（「…については、手元の資料では確認できませんでした。
        # 手元の資料では確認できませんでした。」。裏取りの返事が短い印の無い文で、これが重なって本文に入った）も落とす
        if not key or key in rest or key in seen or any(repeats_tail(key, old) for old in seen):
            return False
        seen.add(key)
        return True

    repairs = {k: "".join(x for x in split_sentences(v) if keep(x)).strip() for k, v in sorted(repairs.items())}
    repairs = {k: v for k, v in repairs.items() if v}
    if not repairs:
        return None
    fixed = splice_absence_repairs(original, idx, repairs)
    if missing_key_facts(original, idx, fixed, tool_sources):
        para = "\n".join(repairs[k] for k in sorted(repairs))
        return dedupe_sentences(append_paragraph(original, para))
    return dedupe_sentences(fixed)


def dedupe_sentences(text: str) -> str:
    """同じ文（15 字以上）が 2 回以上あれば、最初の 1 回だけ残す（言い直しの差し込みで重なった文の保険）。

    先に出た文の末尾の節（読点のあと）をそのまま繰り返しただけの 12 字以上の文も落とす。
    """
    seen: set[str] = set()
    out: list[str] = []
    for s in split_sentences(text):
        key = re.sub(r"\s+", "", nfkc(s))
        if (len(key) >= 15 and key in seen) or any(repeats_tail(key, old) for old in seen):
            continue
        if len(key) >= 15:
            seen.add(key)
        out.append(s)
    return "".join(out)


# ---------------------------------------------------------------------------
# 英語の答えの地名（fact_audit_r2 §5 S063:「Aomoto Prefectural Road 58, Katakai-Yajima line」と
# 地名を作った）。英語の地名表（lang.english_names）・発話・ツール結果・公園の市町村名に無いローマ字の
# 地名を含む括弧書きは外す。地の文の地名は直さない（決まった直し方が無い）。
# 日本語の断片（S061「(ペットは入山禁止 / 連れての入山は禁止)」）の括弧書きも外す（名前だけの括弧は残す）
# ---------------------------------------------------------------------------
_ROMAJI_SYL = (r"(?:(?:kk|ss|tt|pp|cch)?(?:ky|gy|sh|ch|ny|hy|my|ry|by|py|j|ts|[kgsztdnhbpmyrwf])?"
               r"[aiueoāīūēōâîûêô]|n(?![aiueoyāīūēō]))")
_ROMAJI = re.compile(rf"(?:{_ROMAJI_SYL})+", re.I)
_CAP_WORD = re.compile(r"(?<![A-Za-z])[A-Z][a-zāīūēōâîûêô]{3,}(?![A-Za-z])")
# ローマ字の形をしている英語の語（地名とみなさない）
_EN_ROMAJI_LIKE = {
    "some", "same", "take", "made", "make", "more", "here", "name", "home", "note", "ride", "side", "wide",
    "hike", "site", "gate", "date", "rate", "time", "come", "gone", "done", "none", "one", "tone", "zone",
    "nine", "mine", "fine", "line", "wine", "dine", "safe", "game", "came", "tame", "sure", "pure",
    "use", "rope", "hope", "nature", "future", "route", "yoga", "karate", "sake", "tofu", "sushi", "anime",
    "tune", "dune", "june", "rare", "care", "dare", "mere", "were", "wire", "fire", "hire", "tire",
}
# 公園の市町村・地区・主な場所のローマ字（英語の地名表に無いが、ナレッジの範囲のもの）
BASE_ROMAJI = {
    "chokai", "akita", "yamagata", "nikaho", "kisakata", "konoura", "kanaura", "yuza", "sakata", "yurihonjo",
    "honjo", "yashima", "yajima", "tobishima", "fukura", "hokodate", "haraigawa", "nakajimadai",
    "shishigahana", "mototaki", "kotaki", "hottai", "tamasudare", "ninotaki", "dewa", "tohoku", "shonai",
    "japan", "tokyo", "sendai", "niigata", "agariko", "detsubo", "marimo", "ottomo", "fujisato", "nishihama",
    "takinokoya", "ohira", "oomonoimi", "omonoimi", "jinja", "taki", "yama", "onsen", "hama", "ike",
    "kumadas", "kuwanokidai", "chokaisan", "ugo", "yuzamachi", "fukiura", "warabioka",
}
_JA_FRAGMENT = re.compile(r"[ぁ-ゖ]")


def _is_romaji_name(word: str) -> bool:
    w = word.lower()
    return w not in _EN_ROMAJI_LIKE and _ROMAJI.fullmatch(w) is not None


def english_place_vocabulary(sources: TurnSources | None = None, settings=None) -> frozenset[str]:
    """英語の答えで使ってよいローマ字の語（英語の地名表・公園の地名・発話とツール結果のラテン文字の語）。"""
    words = set(BASE_ROMAJI)
    try:

        _, pairs = english_names(settings)
        for _, en in pairs:
            words |= {w.lower() for w in re.findall(r"[A-Za-zāīūēōâîûêô]+", en)}
    except Exception:  # noqa: BLE001 - 表が読めなくても公園の地名で照合する
        pass
    if sources is not None:
        words |= {w.lower() for w in re.findall(r"[A-Za-zāīūēōâîûêô]+", sources.user_text + "\n" + sources.tools)}
    return frozenset(words)


def unknown_place_words(text: str, vocabulary: frozenset[str]) -> list[str]:
    """ローマ字の形の固有名（大文字で始まる語。ハイフンの前後は別の語）のうち、vocabulary に無いもの。"""
    out: list[str] = []
    for m in _CAP_WORD.finditer(text):
        w = m.group(0)
        if w.lower() in vocabulary or not _is_romaji_name(w):
            continue
        out.append(w)
    return out


_ANY_PAREN = re.compile(r"\s?[（(]([^（）()\n]*)[）)]")


def fix_english_place_names(text: str, vocabulary: frozenset[str]) -> str:
    """英語の答えの括弧書きのうち、作った地名・日本語の文の断片を含むものを外す（日本語の答えはそのまま）。"""

    if text_language(text) != EN:
        return text

    def sub(m: re.Match) -> str:
        inner = m.group(1)
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", m.end())
        line = text[line_start: line_end if line_end >= 0 else len(text)]
        if _CITATION_HINT.search(line) or re.search(r"https?://", inner):
            return m.group(0)  # 出典の見出しの括弧・URL はそのまま
        if unknown_place_words(inner, vocabulary):
            return ""
        ja = "".join(re.findall(r"[ぁ-ゖァ-ヺー一-龯々]", inner))
        if len(ja) >= 6 and _JA_FRAGMENT.search(inner) and not re.search(r"[A-Za-z]", inner):
            return ""  # 「ペットは入山禁止 / 連れての入山は禁止」のような文の断片（名前の併記ではない）
        return m.group(0)

    return _ANY_PAREN.sub(sub, text)
