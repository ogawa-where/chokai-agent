"""プランを返したターンの照合（数字・曜日・URL・禁止表現・約束）と、違反時の定型文。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date as Date
from functools import lru_cache

from app.schemas.plan import PlanPayload
from app.usecases.answer_check.common import ISO_DATE, URL_PATTERN
from app.usecases.answer_check.facts import fact_name_groups, grounding_violations, period_violations
from app.usecases.planning.core.dates import md_label, weekday_ja
from app.usecases.text import nfkc

# 禁止表現（system.py の絶対規則6と同じ趣旨）＋プラン固有の断定
FORBIDDEN_PHRASES = (
    "安全です",
    "危険はありません",
    "大丈夫です",
    "初心者でも大丈夫",
    "必ず登れます",
    "必ず行けます",
    "絶対に",
    "問題ありません",
    "晴れます",
    "ご来光を拝めます",
    "通年営業",
    "いつでも利用できます",
    "予約できます",
    "空いています",
    "救助は無料",
)


# ツール名・マークアップ（利用者に見せない）と、このターンでは起きない後の動作の約束
# （「もう一度 `plan_day` を呼び直します」と書いて何もしなかった例がある）
TOOL_NAMES = ("plan_day", "search_knowledge", "grep_knowledge", "scope_note")


_PROMISE = re.compile(
    r"呼び直|再度呼び出|呼び出し直|(?:もう一度|再度|改めて)(?:組み直|作り直|検索|調べ|確認し|お調べ|呼)"
    r"|(?:組み直|作り直|調べ直|検索し直)します|お待ちください"
)


# 車椅子・ペットで行ける／対応と断定しない（判定と注意はカードにある）
_ACCESS_CLAIM = re.compile(
    r"車椅子(?:でも|で)?(?:の方でも)?(?:対応|行け|利用でき|大丈夫|問題な|回[れせ]|通れ|移動でき|楽しめ)"
    r"|(?:犬|ペット)(?:も|連れ).{0,6}?(?:行け|入れ|大丈夫|可能)"
)


# 文単位の可否の言い切り。「車椅子の母と一緒でも無理なく過ごせる」のように型に当たらない言い方がすり抜けた
_ACCESS_SUBJECT = re.compile(r"車椅子|ペット|犬|わんこ")


_ACCESS_POSITIVE = re.compile(
    r"無理なく|安心|過ごせ|行け|回[れせ]|楽しめ|対応|大丈夫|問題な|利用でき|可能|入れ|通れ|移動でき"
)


_ACCESS_NEGATIVE = re.compile(r"ません|できない|でき(?:ず|なかった)|確認でき|ない|禁止|不可")


# 地名として一般的すぎる語（体験名の先頭の語から取り出さない）
_GENERIC = {"鳥海山", "鳥海山麓", "鳥海山・飛島"}


_PAREN = re.compile(r"[（(][^）)]*[）)]")


_NUM = re.compile(r"(\d+(?:[.,]\d+)?)\s*(時|分|円|km|m|日|℃|%)")


_DATE_WD = re.compile(r"(\d{1,2})月(\d{1,2})日\s*[（(]([月火水木金土日])(?:曜日?)?[）)]")


_WD = re.compile(r"([月火水木金土日])曜")


_HM = re.compile(r"(\d{1,2}):(\d{2})")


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
    urls |= set(URL_PATTERN.findall(payload.model_dump_json()))
    return {u.rstrip("/") for u in urls if u}


def _allowed_text(payload: PlanPayload, tool_texts: list[str], user_text: str) -> str:
    """数字の照合先。プランの JSON・ツール結果・発話と、それらの言い換え（9:00→9時、日付→M月D日）。"""
    base = nfkc("\n".join([payload.model_dump_json(), *tool_texts, user_text]))
    extra: list[str] = []
    for h, m in _HM.findall(base):
        extra.append(f"{int(h)}時")
        if m != "00":
            extra.append(f"{int(m)}分")
    for _, mo, d in ISO_DATE.findall(base):
        extra.append(f"{int(mo)}月{int(d)}日")
    if payload.date:
        extra.append(md_label(payload.date))
    if payload.weather.temp_max is not None:
        extra.append(f"{round(payload.weather.temp_max)}℃")
    return base.replace(",", "") + "\n" + "\n".join(extra)


def check_answer(
    text: str, payload: PlanPayload, *, data, tool_texts: list[str] | None = None, user_text: str = ""
) -> CheckResult:
    res = CheckResult()
    t = nfkc(text)
    tool_texts = tool_texts or []

    # 体験名（プランの JSON・発話と、プランのあとに許した検索の結果）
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
        if token == "1日" and not t[: m.start()].endswith("月"):
            continue  # 「1日（いちにち）のプラン」
        if token not in allowed:
            res.violations.append(("number", token))

    # 時期（「10月末」「11月上旬」「7月〜9月」。根拠に無い営業期間を作ることがある）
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
    for url in URL_PATTERN.findall(t):
        if url.rstrip("/") not in ok_urls:
            res.violations.append(("url", url))

    # 電話番号・人数・施設名（プランの JSON・ツール結果・発話に無いもの）
    src = "\n".join([payload.model_dump_json(), *tool_texts, user_text])
    res.violations += grounding_violations(t, sources=src, name_sources=src, name_groups=fact_name_groups(data))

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
        return f"{day}は、条件に合う体験を組めませんでした。右のプランの理由と直し方のチップをご確認ください。"
    where = f"、{payload.area.name}で" if payload.area else "に"
    return (
        f"{day}{where}{n}つの体験を組みました。右のプランで内容と注意をご確認ください。"
        "直したいところはチップか「外す」でお知らせください。"
    )
