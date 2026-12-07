"""回答の連絡先・固有名の照合（決定的。LLM を使わない）。

事実監査（eval/stage2/fact_audit.md §4）でくり返し出た2つの型を捕まえる。

  phone_owner  電話番号に付けた組織名が、ナレッジでその番号に結び付く名前（別名を含む）のどれでもない
               D03「遊佐鳥海観光協会(0234-72-5886)」→ 0234-72-5886 は遊佐町役場企画課観光物産係
               E06・S012「にかほ市観光協会(0184-43-2030)」→ にかほ市観光二次アクセス協議会事務局（象潟合同交通内）
  name_form    市町村名・部署名の字の誤り
               S033「かほ市」→ にかほ市、S054「由利本荘市矢島産業課」→ 矢島産業建設課

台帳・語彙は catalog/contact_book.py（get_contact_book()）。ここは純粋な関数だけ。
answer_check への組み込みは呼び出し側で行う: `contact_violations(answer, get_contact_book())`。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.catalog.contact_book import (
    ContactBook,
    area_only,
    dept_units,
    get_contact_book,
    near_department,
    norm_chars,
    org_like,
    phone_mentions,
    same_org,
)


@dataclass
class Violation:
    kind: str  # 'phone_owner' | 'name_form'
    span: str  # 回答の該当箇所（原文のまま）
    start: int  # 回答中の位置（原文の文字位置）
    end: int
    found: str  # 回答にあった名前（phone_owner）／誤った表記（name_form）
    suggestion: str  # 正しいとみられる名前・表記
    number: str | None = None  # phone_owner の番号
    detail: str = ""
    owners: list[str] = field(default_factory=list)  # 番号の持ち主（ナレッジにある名前すべて）
    found_numbers: list[str] = field(default_factory=list)  # 回答の名前に結び付く番号（あれば）

    @property
    def fixed_span(self) -> str:
        """span の中の誤りを suggestion に置き換えたもの（置換で直すときに使う）。

        名前の括弧書きのすぐあとに番号の括弧が続くときは、1つの括弧にまとめる
        （S013「…事務局（象潟合同交通内）（0184-43-2030）」→「…事務局（象潟合同交通内、0184-43-2030）」）。
        """
        return self.fixed_span_with(self.suggestion)

    def fixed_span_with(self, suggestion: str) -> str:
        i = self.span.find(self.found)
        if i < 0:
            return self.span
        after = self.span[i + len(self.found):]
        if self.kind == "phone_owner" and suggestion.endswith(("）", ")")):
            m = re.match(r"\s*[（(]([^（）()]*)[）)]", after)
            if m:
                return self.span[:i] + suggestion[:-1] + "、" + m.group(1) + "）" + after[m.end():]
        return self.span[:i] + suggestion + after


def short_label(name: str) -> str:
    """名前の括弧書きの注を最初の「。」までにする（operators.json の label は注が長い）。

    「にかほ市観光二次アクセス協議会事務局（象潟合同交通内。同社公式では富士タクシー営業所の電話）」
    →「にかほ市観光二次アクセス協議会事務局（象潟合同交通内）」
    """
    return re.sub(r"（([^（）。]*)。[^（）]*）", r"（\1）", name or "").strip()


def _inside_paren(text: str, pos: int) -> bool:
    """pos が同じ行の閉じていない括弧の中か。"""
    line = text[text.rfind("\n", 0, pos) + 1:pos]
    return line.count("（") + line.count("(") > line.count("）") + line.count(")")


# ---------------------------------------------------------------------------
# 電話番号→持ち主
# ---------------------------------------------------------------------------


def _numbers_of(name: str, book: ContactBook) -> list[str]:
    return sorted(n for n, e in book.entries.items() if any(same_org(name, o) for o in e.owners))


def phone_owner_violations(text: str, book: ContactBook) -> list[Violation]:
    out: list[Violation] = []
    t = norm_chars(text)
    for pm in phone_mentions(text):
        entry = book.owners_of(pm.number)
        if entry is None:
            continue  # ナレッジに無い番号は別の検査（照合）の範囲
        # 前の名前・直後の括弧書き（「A または B（X／Y）」は X・Y の両方）。市町村名だけのものは照合しない
        found = [n for n in pm.names if org_like(n) and not area_only(n)]
        if pm.after:
            found += [x for x in (y.strip() for y in pm.after.split("/")) if org_like(x) and not area_only(x)]
        if not found:
            continue
        cands = found + [p for f in found if "・" in f for p in f.split("・") if org_like(p)]
        if any(same_org(f, o) for f in cands for o in entry.owners):
            continue
        name = found[0]
        s = t.rfind(name, 0, pm.start)
        s = s if s >= 0 else pm.start
        e = pm.end + (1 if t[pm.end:pm.end + 1] == ")" else 0)
        alt = [n for n in _numbers_of(name, book) if n != pm.number]
        detail = f"{pm.number} の持ち主は「{entry.primary}」（ナレッジ: " + "、".join(
            f"{f}:{ln}" for f, ln in entry.sources[:3]
        ) + "）"
        if alt:
            detail += f"。「{name}」の番号は {'／'.join(alt[:3])}"
        out.append(
            Violation(
                kind="phone_owner",
                span=text[s:e],
                start=s,
                end=e,
                found=name,
                suggestion=short_label(entry.primary),
                number=pm.number,
                detail=detail,
                owners=list(entry.owners),
                found_numbers=alt,
            )
        )
    return out


# ---------------------------------------------------------------------------
# 市町村名・部署名の表記
# ---------------------------------------------------------------------------

# (誤りの形, 正しい形, 説明)。脱字・誤字・市町の取り違え・県の取り違え
_MUNI_RULES: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"(?<![にニ仁])かほ市"), "にかほ市", "「にかほ市」の脱字"),
    (re.compile(r"ニカホ市"), "にかほ市", "市名はひらがな"),
    (re.compile(r"由利本庄"), "由利本荘", "「荘」の誤字"),
    (re.compile(r"(?<![一-龥])本荘市(?!民)"), "由利本荘市", "本荘市は2005年に由利本荘市"),
    (re.compile(r"遊佐市"), "遊佐町", "遊佐は町"),
    (re.compile(r"由利本荘町"), "由利本荘市", "由利本荘は市"),
    (re.compile(r"にかほ町"), "にかほ市", "にかほは市"),
    (re.compile(r"仁賀保市"), "にかほ市", "仁賀保は旧町名。現在はにかほ市"),
    (re.compile(r"象潟市(?!民)"), "にかほ市象潟", "象潟はにかほ市の地区"),
    (re.compile(r"酒田町"), "酒田市", "酒田は市"),
    (re.compile(r"秋田県(?=\s*(?:遊佐町|酒田市|飽海郡))"), "山形県", "遊佐町・酒田市は山形県"),
    (re.compile(r"山形県(?=\s*(?:にかほ市|由利本荘市))"), "秋田県", "にかほ市・由利本荘市は秋田県"),
]


def _context(text: str, a: int, b: int, width: int = 12) -> tuple[str, int, int]:
    s = max(0, a - width)
    e = min(len(text), b + width)
    while s > 0 and text[s - 1] not in "。\n" and a - s < width:
        s -= 1
    return text[s:e], s, e


def name_form_violations(text: str, book: ContactBook) -> list[Violation]:
    out: list[Violation] = []
    t = norm_chars(text)
    for pat, good, why in _MUNI_RULES:
        for m in pat.finditer(t):
            span, s, e = _context(text, m.start(), m.end())
            out.append(
                Violation(
                    kind="name_form",
                    span=span,
                    start=m.start(),
                    end=m.end(),
                    found=text[m.start():m.end()],
                    suggestion=good,
                    detail=why,
                )
            )
    known = book.departments
    for unit, a, b in dept_units(text):
        if unit in known or any(unit in k for k in known):
            continue
        good = book.suspect_departments.get(unit) or near_department(unit, known)
        if not good:
            continue
        span, s, e = _context(text, a, b)
        out.append(
            Violation(
                kind="name_form",
                span=span,
                start=a,
                end=b,
                found=text[a:b],
                suggestion=good,
                detail=f"部署名「{unit}」はナレッジに無い（近い表記：{good}）",
            )
        )
    return out


# ---------------------------------------------------------------------------


def contact_violations(text: str, data: ContactBook | None = None) -> list[Violation]:
    """回答本文の連絡先・固有名の誤り。data を省くとナレッジから作った台帳（キャッシュ）を使う。"""
    book = data if data is not None else get_contact_book()
    out = phone_owner_violations(text, book) + name_form_violations(text, book)
    return sorted(out, key=lambda v: v.start)


def fix_contacts(text: str, data: ContactBook | None = None) -> tuple[str, list[str]]:
    """回答の連絡先・固有名の誤りを決まった形で直す。戻り値は（直した本文, 理由の種類）。

    phone_owner: 番号の前の組織名を、ナレッジでその番号に結び付く名前に置き換える（fixed_span）
    name_form:   誤った表記を正しい表記に置き換える（「かほ市」→「にかほ市」）
    重なる指摘は先に出たものだけ。後ろから置き換えるので位置はずれない。
    """
    vs = contact_violations(text, data)
    if not vs:
        return text, []
    edits: list[tuple[int, int, str, str]] = []
    for v in vs:
        if v.kind == "phone_owner":
            # 括弧の中の名前なら、名前の括弧書きを外す（括弧の中に括弧を入れない）
            sug = re.sub(r"[（(][^（）()]*[）)]$", "", v.suggestion) if _inside_paren(text, v.start) else v.suggestion
            new = v.fixed_span_with(sug or v.suggestion)
        else:
            if text[v.start:v.end] != v.found:
                continue
            new = v.suggestion
        if new == text[v.start:v.end] or any(v.start < e and s < v.end for s, e, _, _ in edits):
            continue
        edits.append((v.start, v.end, new, v.kind))
    out = text
    for s, e, new, _ in sorted(edits, key=lambda x: -x[0]):
        out = out[:s] + new + out[e:]
    kinds = sorted({k for *_, k in edits})
    return out, kinds
