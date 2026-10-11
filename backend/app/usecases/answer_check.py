"""LLM の文章の照合（docs/21_stage2_design.md §7.4。プランを返したターンだけ）。

LLM の説明文はためてから照合し、通ったら流す。違反があればコードの定型文に差し替える。
  - 体験名: 76件の名前・別称のうち、プラン（枠・入れなかった体験）にも発話にも無いもの
  - 数字: 「◯時」「◯分」「◯円」「◯m」「◯km」「◯日」「◯℃」「◯%」がプランの JSON・ツール結果・発話に無い
  - 曜日: 日付に添えた曜日が暦と合わない／プランの日と違う曜日（発話・プランに無いもの）
  - URL: check_links.json・体験の出典・プランのリンクに無い
  - 禁止表現: 12編 10.5（「安全です」「大丈夫です」など。prompts/system.py の絶対規則6）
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

    # 体験名
    name_ok = _nfkc(payload.model_dump_json() + "\n" + user_text)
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

    # 禁止表現
    for phrase in FORBIDDEN_PHRASES:
        if phrase in t:
            res.violations.append(("forbidden", phrase))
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
