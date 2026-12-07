"""電話番号→持ち主の台帳と、組織名・部署名の語彙（catalog層。読み取り専用）。

事実監査（eval/stage2/fact_audit.md §4）でくり返し出た誤り
  - 電話番号の持ち主の取り違え（D03・E06・S012・B03）
  - 地名・部署名の字の誤り（S033「かほ市」・S054「矢島産業課」）
を決定的に捕まえるための資料を作る。照合そのものは usecases/contact_check.py。

読むもの:
  chokai_knowledge/data/operators.json       事業者の窓口（label・phone.value）
  chokai_knowledge/data/access_services.json phone 欄の「番号（持ち主）」
  chokai_knowledge/{01〜12,15}_*.md          表の行（番号のあるセルの前の文字列、なければ行の先頭セル）と
                                             地の文（「名称（番号）」「名称 TEL 番号」「名称：番号」）

台帳: {番号: ContactEntry(owners=[見た名前…], sources=[(ファイル, 行 or ID)…])}
一つの番号に別名（遊佐町役場企画課観光物産係＝遊佐町企画課観光物産係…）が並ぶのは正常。
別名どうしかは same_org() で見る（包含・市町村を除いた残りの包含・括弧内の別名）。

依存規則: この層は LLM・上位層を一切知らない。参照するのは core.settings のみ。
文字列処理（番号の取り出し・名前の取り出し・別名判定）は回答側の照合でも同じものを使う。
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app.core.settings import Settings, get_settings

# ---------------------------------------------------------------------------
# 正規化
# ---------------------------------------------------------------------------


def norm_chars(text: str) -> str:
    """1文字ずつ NFKC（全角数字・全角括弧・全角ハイフン→半角）。長さを変えないので位置がそのまま使える。"""
    out = []
    for c in text:
        n = unicodedata.normalize("NFKC", c)
        out.append(n if len(n) == 1 else c)
    return "".join(out)


_DASH = r"[-‐‑‒–—―−ｰー－]"
PHONE_RE = re.compile(rf"(?<![\d\-])0\d{{1,4}}{_DASH}\d{{1,4}}{_DASH}\d{{3,4}}(?![\d])")
# 郵便番号（〒018-0121）は 0 始まりの3桁-4桁なので PHONE_RE に掛からない（2区切り）。


# 区切りのない番号は電話の明示ラベルが直前8字以内にある場合だけ認識する。
_PLAIN_PHONE = re.compile(r"(?<![\d-])0\d{9,10}(?![\d-])")
_PHONE_LABEL = re.compile(r"電話|\bTEL\b|☎", re.IGNORECASE)


def phone_matches(text: str, separated: re.Pattern[str] = PHONE_RE) -> list[re.Match[str]]:
    """日付・ID を電話扱いせず、従来の区切り番号と明示された数字列を返す。"""
    matches = list(separated.finditer(text))
    for match in _PLAIN_PHONE.finditer(text):
        prefix = text[max(0, match.start() - 12):match.start()]
        labels = list(_PHONE_LABEL.finditer(prefix))
        if labels:
            tail = prefix[labels[-1].end():]
            if len(tail) <= 8 and not re.search(r"[\n\r]|\bID\b|識別|日付", tail, re.IGNORECASE):
                matches.append(match)
    return sorted(matches, key=lambda m: m.start())


def phone_digits(raw: str) -> str:
    """区切りと全角の違いを除き、番号を数字で比較する。"""
    return "".join(re.findall(r"\d", norm_chars(raw)))


def normalize_number(raw: str) -> str:
    """'０２３４ー７２ー５８８６' → '0234-72-5886'"""
    return "-".join(re.findall(r"\d+", norm_chars(raw)))


# ---------------------------------------------------------------------------
# 名前の取り出し
# ---------------------------------------------------------------------------

MUNICIPALITIES = ("秋田県", "山形県", "由利本荘市", "にかほ市", "酒田市", "遊佐町", "鶴岡市", "秋田市", "山形市")
_LEGAL = re.compile(
    r"一般社団法人|一般財団法人|公益社団法人|公益財団法人|特定非営利活動法人|NPO法人|株式会社|有限会社|\(株\)|\(有\)|\(一社\)"
)
# 名前の前に付く言い方（ここまでを捨てる）
_CUT_MARKERS = re.compile(
    r".*(?:は|が|を|へ|も|や|と|まで|から|より|および|及び|または|又は|ほか|なら|では|には|である|している|必ず|ため|ので|して|場合|前に|後に|際に|時に|=|:|—|–|→)"
)
# 名前ではない語（表のセル・地の文の切れ端）
_JUNK = re.compile(
    r"営業|中止|休業|定休|確認|予約制|有無|その他|メール|ページ|連絡先|主体|名称|言えません|情報|表記|公表値|開通|経緯|条件|"
    r"期間|料金|所在|相違|FAX|次の手"
)
_LEAD_WORDS = re.compile(
    r"^(?:(?:平日|土日祝|土日|通常期|冬期|夏期|予約|申込|問合せ先?|問い合わせ先?|お問い合わせ|連絡先|照会先|窓口|電話(?:番号)?|TEL|Tel|tel|代表|"
    r"次の照会先|提携先として案内されている|提携先)[\s:]*)+"
)
_TRAIL_WORDS = re.compile(
    r"(?:[\s:・]|TEL|Tel|tel|電話(?:番号)?|代表(?:番号)?|代表|FAX|掲載(?:番号)?|掲載|の掲載番号|問合せ|問い合わせ|予約|窓口|直通|番号|"
    r"へ|に|の|は|を)+$"
)
_ADDRESS = re.compile(r"〒|字|丁目|番地|郡|\d+-\d+|[町村]\S*\d")
GENERIC = {
    "TEL", "FAX", "電話", "問合せ", "予約", "代表", "事務局", "施設", "店舗", "本社", "窓口", "管理人", "管理棟",
    "公式", "現地", "同協会", "同", "協会", "観光協会", "事業者公式", "事業者", "市", "町", "県", "役場", "支所",
}
# 組織名らしい語尾（回答側で名前とみなす条件）
ORG_SUFFIX = re.compile(
    r"(?:課|係|室|部|局|署|所|協会|協議会|会|センター|役場|市|町|村|県|庁|館|荘|棟|小屋|ヒュッテ|神社|寺|交通|観光|"
    r"タクシー|牧場|場|園|店|酒造|ホテル|事務局|管理人|本部|社|支所|クラブ|組合|団|院|宿|ランド|パーク|ベース|駅|森|"
    r"AKITA|窓口|内)$"
)
_SEG_SPLIT = re.compile(r"[、。,()「」『』【】〈〉《》\[\]/｜|;；*＊→]")


def _clean_name(seg: str) -> str:
    s = seg.replace("**", "").strip()
    m = _CUT_MARKERS.match(s)
    if m and m.end() < len(s):
        tail = s[m.end():]
        # 「にかほ市」の「に」・「遊佐町」の前の「や」など、切った残りが名前として短すぎないこと
        if len(tail) >= 2:
            s = tail
    s = _LEAD_WORDS.sub("", s).strip()
    prev = None
    while prev != s:
        prev = s
        s = _TRAIL_WORDS.sub("", s).strip()
        s = _LEAD_WORDS.sub("", s).strip()
    # 日付・時刻だけの頭（「4月22日から」は _CUT_MARKERS で落ちる）。残った数字の頭も落とす
    s = re.sub(r"^[\d\s月日時分〜~:]+", "", s).strip()
    s = re.sub(r"^[\s\-・〈〉=:]+|[\s\-・〈〉=:]+$", "", s)
    return s


def valid_owner(name: str) -> bool:
    """台帳に載せてよい名前か（住所・汎用語・文の切れ端を除く）。"""
    if len(name) < 3 or name in GENERIC or len(_LEGAL.sub("", name).strip()) < 2:
        return False
    if not re.search(r"[一-龥ァ-ヴ]", name):
        return False
    if _ADDRESS.search(name):
        return False
    if re.search(r"[ぁ-ゖ]$", name):  # 「所管し」「確認し」など文の切れ端
        return False
    if re.search(r"\d", name):
        return False
    if _JUNK.search(name) and not ORG_SUFFIX.search(name):
        return False
    return True


def org_like(name: str) -> bool:
    return valid_owner(name) and bool(ORG_SUFFIX.search(name))


def _sentence_start(text: str, pos: int, floor: int) -> int:
    i = pos
    while i > floor and text[i - 1] not in "。\n!?！？":
        i -= 1
    return i


def _table_cells(line: str) -> list[tuple[int, int]]:
    """'| a | b |' のセルの (開始, 終了) を行内位置で返す。"""
    bars = [i for i, c in enumerate(line) if c == "|"]
    return [(bars[k] + 1, bars[k + 1]) for k in range(len(bars) - 1)]


# 「X の掲載番号」「X は…として 0184-… を掲げ」：X はその番号の持ち主ではない
_PUBLISHED = re.compile(r"掲載|掲げ|公表値|表記|として案内|として紹介")
_ITEM = re.compile(r"\d{3}番|" + PHONE_RE.pattern)


def _cell_name(cell: str) -> str:
    s = cell.replace("**", "")
    s = re.sub(r"\([ぁ-ゖー]+\)", "", s)  # 読み仮名「飛(とび)のくずれ」
    s = _LEAD_WORDS.sub("", s.strip()).strip()
    return re.sub(r"^[\s\-・〈〉=:]+|[\s\-・〈〉=:]+$", "", s)


def names_before(text: str, start: int, floor: int = 0) -> list[str]:
    """番号の直前に付いた名前の候補（近い順）。text は norm_chars 済みであること。

    表の行: 番号のあるセルの、番号の前の文字列。それが空・住所なら
            右のセルの「／」区切りの同じ位置 → 左のセル → 行の先頭セル（最初の妥当な1つ）
    地の文: 同じ文の中で、番号の直前の区切りまで（「名称(番号」「名称 TEL 番号」「名称:番号」）。
            「遊佐町役場(産業課 0234-…」のように括弧の中が部署だけなら、括弧の前の名前を前に付ける。
    floor より前（直前の番号まで）は見ない。「X の掲載番号」のような言い方なら候補なし。
    """
    ls = text.rfind("\n", 0, start) + 1
    le = text.find("\n", start)
    le = len(text) if le < 0 else le
    line = text[ls:le]
    lo_abs = max(ls, floor)
    if line.lstrip().startswith("|"):
        cells = _table_cells(line)
        rel = start - ls
        for k, (a, b) in enumerate(cells):
            if not (a <= rel < b):
                continue
            before = line[max(a, lo_abs - ls):rel]
            if _PUBLISHED.search(before):
                return []
            if "同上" in before:
                return []
            got = _names_in(before)
            if got and valid_owner(got[0]):
                return got
            cands: list[str] = []
            cell = line[a:b]
            items = [m.start() for m in _ITEM.finditer(cell)]
            if k + 1 < len(cells) and items and not _ITEM.search(line[cells[k + 1][0]:cells[k + 1][1]]):
                parts = [x for x in re.split(r"[/]", line[cells[k + 1][0]:cells[k + 1][1]]) if x.strip()]
                if len(parts) == len(items) > 1:
                    idx = sum(1 for i in items if i < rel - a)
                    if idx < len(parts):
                        cands.append(_cell_name(re.sub(r"\(.*?\)", "", parts[idx])))
            if k - 1 >= 1:
                cands.append(_cell_name(line[cells[k - 1][0]:cells[k - 1][1]]))
            if k > 0:
                cands.append(_cell_name(line[cells[0][0]:cells[0][1]]))
            # 表の別のセルから取った名前は、近い順に最初の妥当なものだけ
            return [c for c in cands if valid_owner(c)][:1]
        return []
    s0 = _sentence_start(text, start, lo_abs)
    return _names_in(text[s0:start])


def _names_in(before: str) -> list[str]:
    """before（番号の直前までの文字列）の末尾に付いた名前の候補。

    「名称(番号」「名称 TEL 番号」「名称:番号」→ [名称]
    「遊佐町役場(産業課 番号」          → [遊佐町役場産業課, 産業課]（括弧の中が部署だけ）
    「X事務局(Y内)TEL 番号」            → [Y内, X事務局]（括弧の中が所在）
    「X(所在、市町村):番号」              → [X, 所在, 市町村]（閉じた括弧は前の名前の注記）
    「X の掲載番号」のような言い方なら候補なし。
    """
    stripped = re.sub(r"[\s:*]*(?:TEL|Tel|tel|電話)?[\s:*.]*$", "", before)
    if stripped.endswith(")") and "(" in stripped:
        open_ = stripped.rfind("(")
        inner = stripped[open_ + 1:-1]
        if _PUBLISHED.search(inner):
            return []
        inner_names = [x for x in (_clean_name(y) for y in re.split(r"[、,/]", inner)) if x]
        outer_names = _names_in(stripped[:open_]) if open_ > 0 else []
        if outer_names and org_like(outer_names[0]):
            return outer_names + inner_names
        return inner_names[-1:] + outer_names
    parts: list[tuple[int, str]] = []
    last = 0
    for m in _SEG_SPLIT.finditer(before):
        parts.append((last, before[last:m.start()]))
        last = m.end()
    parts.append((last, before[last:]))
    looked = 0
    for idx in range(len(parts) - 1, -1, -1):
        off, seg = parts[idx]
        if _PUBLISHED.search(seg):
            return []
        if seg.strip():
            looked += 1
            # 3区切りまで。時刻・日付を含む区切り（「受付は4〜5月」）より前は別の話
            if looked > 3 or (idx < len(parts) - 1 and re.search(r"\d", seg)):
                break
        nm = _clean_name(seg)
        if not nm:
            continue
        if off > 0 and before[off - 1] == "(" and idx > 0:
            outer = ""
            for j in range(idx - 1, -1, -1):  # 「X事務局(**Y内**)」の ** で空の区切りが挟まる
                if re.search(r"\d", parts[j][1]):
                    break
                outer = _clean_name(parts[j][1])
                if outer:
                    break
            if outer and org_like(outer):
                pure_dept = re.search(r"[課係]$", nm) and not re.search(r"[県市町村]|役場|支所|支庁", nm)
                return [outer + nm, nm] if pure_dept else [nm, outer]
        return [nm]
    return []


def name_after(text: str, end: int) -> str | None:
    """「0184-74-3071(象潟合同交通)」の括弧書き。"""
    m = re.match(r"\s*\(([^()\n]{2,40})\)", text[end:])
    if not m:
        return None
    nm = _clean_name(m.group(1))
    return nm or None


@dataclass
class PhoneMention:
    number: str  # 正規化した番号
    raw: str
    start: int
    end: int
    names: list[str]  # 前に付いた名前の候補（近い順。未検証）
    after: str | None  # 直後の括弧書き


_CHAIN = re.compile(r"[\s・、,]*")  # 「または」「／」で並ぶ番号は別の持ち主のことがある（10編 7.6 の表）


def phone_mentions(text: str) -> list[PhoneMention]:
    """本文中の電話番号と、それに付いた名前の候補。FAX 番号は除く。

    「富士タクシー営業所 0184-74-3071・0184-43-2030」のように番号が続くときは、前の番号の名前を引き継ぐ。
    """
    t = norm_chars(text)
    out: list[PhoneMention] = []
    prev_end = -1
    prev_names: list[str] = []
    for m in phone_matches(t):
        if re.search(r"FAX[\s:(]*$", t[max(0, m.start() - 6):m.start()]):
            prev_end = m.end()
            continue
        same_line = prev_end >= 0 and "\n" not in t[prev_end:m.start()]
        if same_line and prev_names and _CHAIN.fullmatch(t[prev_end:m.start()]):
            names = prev_names
        else:
            names = names_before(t, m.start(), floor=prev_end if same_line else 0)
        out.append(PhoneMention(normalize_number(m.group()), m.group(), m.start(), m.end(), names, name_after(t, m.end())))
        prev_end, prev_names = m.end(), names
    return out


# ---------------------------------------------------------------------------
# 別名の判定
# ---------------------------------------------------------------------------


def _norm_org(name: str) -> str:
    s = norm_chars(name)
    s = _LEGAL.sub("", s)
    s = re.sub(r"[\s*・]", "", s)
    s = s.replace("役場", "")
    return s


def _variants(name: str) -> set[str]:
    s = _norm_org(name)
    out = {s}
    outer = re.sub(r"\([^()]*\)", "", s)
    if outer:
        out.add(outer)
    for inner in re.findall(r"\(([^()]*)\)", s):
        inner = re.sub(r"内$", "", inner)
        if len(inner) >= 3:
            out.add(inner)
    return {v for v in out if v}


def _split_muni(s: str) -> tuple[str | None, str]:
    for m in MUNICIPALITIES:
        if s.startswith(m):
            return m, s[len(m):]
    return None, s


def area_only(name: str) -> bool:
    core = re.sub(r"(エリア|側|地域|周辺)$", "", name)
    return any(m.startswith(core) for m in MUNICIPALITIES)


def _contains(short: str, long: str) -> bool:
    return len(short) >= 2 and short in long


def same_org(found: str, owner: str) -> bool:
    """回答の名前 found が台帳の名前 owner と同じ組織を指すとみなせるか。

    - 正規化（法人格・空白・「役場」を除く）して一致／包含
    - 括弧書きの別名（「…事務局(象潟合同交通内)」→ 象潟合同交通）
    - 同じ市町村名で始まる名前どうしは、市町村名を除いた残りの包含（遊佐町観光物産係 ⊂ 遊佐町企画課観光物産係）
    owner が found より短いときは found の頭にある場合だけ（遊佐町役場 ⊂ 遊佐町役場企画課）。
    owner が市町村名・地域名だけで found がそれより詳しい場合は同じとしない（にかほ市 vs にかほ市観光協会）。
    """
    for f in _variants(found):
        for o in _variants(owner):
            if f == o:
                return True
            if _contains(f, o):
                return True
            # 台帳の名前が回答の名前の頭（遊佐町役場 ⊂ 遊佐町役場企画課）。途中に含まれるだけ
            # （鳥海観光 ⊂ 遊佐鳥海観光協会）や、市町村名・地域名だけのものは同じとしない
            if len(o) >= 2 and f.startswith(o) and not area_only(o):
                return True
            # 同じ市町村の中で、残りどうしが包含（遊佐町観光物産係 ⊂ 遊佐町企画課観光物産係）
            fm, fr = _split_muni(f)
            om, orr = _split_muni(o)
            if fm is not None and fm == om and len(fr) >= 3 and len(orr) >= 3:
                if fr in orr or orr in fr:
                    return True
            # 回答が場所を前に付けて呼ぶ（「獅子ヶ鼻湿原の中島台管理棟」⊃ 台帳「にかほ市 中島台管理棟」の市町村名を除いた部分）
            core = orr if om is not None else o
            if len(core) >= 4 and f.endswith(core) and not area_only(core):
                return True
    return False


def alias_groups(names: list[str]) -> list[list[str]]:
    """same_org を両向きの辺とした連結成分。"""
    groups: list[list[str]] = []
    for n in names:
        hit = [g for g in groups if any(same_org(n, x) or same_org(x, n) for x in g)]
        merged = [n]
        for g in hit:
            merged += g
            groups.remove(g)
        groups.append(merged)
    return groups


# ---------------------------------------------------------------------------
# 部署名の語彙
# ---------------------------------------------------------------------------

_KANJI_RUN = re.compile(r"[一-龥々〆ヵヶァ-ヴー]+")
_UNIT = re.compile(r".*?(?:県|市|町|村|役場|支所|支庁|委員会|部|局|課|係|室|署)|.+$")


def org_units(text: str) -> list[tuple[str, int, int]]:
    """漢字・カタカナの連なりを組織の単位で切る（'由利本荘市矢島産業課' → 由利本荘市／矢島産業課）。"""
    out = []
    for m in _KANJI_RUN.finditer(text):
        run, pos = m.group(), m.start()
        i = 0
        while i < len(run):
            u = _UNIT.match(run, i)
            if not u or u.end() == i:
                break
            out.append((run[i:u.end()], pos + i, pos + u.end()))
            i = u.end()
    return out


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def near_department(unit: str, known: "set[str] | Counter", max_dist: int = 2) -> str | None:
    """unit に近い既知の部署名（編集距離 ≤2・長さの4割以下）。同点なら長い方。"""
    best: tuple[int, int, str] | None = None
    for k in known:
        if k == unit or abs(len(k) - len(unit)) > max_dist:
            continue
        d = edit_distance(unit, k)
        if d <= max_dist and d / max(len(k), len(unit)) <= 0.4:
            key = (d, -len(k), k)
            if best is None or key < best:
                best = key
    return best[2] if best else None


def _is_subsequence(short: str, long: str) -> bool:
    it = iter(long)
    return all(c in it for c in short)


def dept_units(text: str) -> list[tuple[str, int, int]]:
    return [
        (u, a, b) for u, a, b in org_units(norm_chars(text))
        if len(u) >= 3 and u[-1] in "課係" and not u.endswith("関係")  # 「無関係」「林業関係」は部署ではない
    ]


# ---------------------------------------------------------------------------
# 台帳
# ---------------------------------------------------------------------------


@dataclass
class ContactEntry:
    owners: list[str] = field(default_factory=list)
    sources: list[tuple[str, int | str]] = field(default_factory=list)
    counts: Counter = field(default_factory=Counter)
    official: list[str] = field(default_factory=list)  # operators.json の名前（推奨名に優先して使う）

    def add(self, owner: str, source: tuple[str, int | str], official: bool = False) -> None:
        owner = owner.strip()
        if owner not in self.owners:
            self.owners.append(owner)
        self.counts[owner] += 1
        if source not in self.sources:
            self.sources.append(source)
        if official and owner not in self.official:
            self.official.append(owner)

    @property
    def groups(self) -> list[list[str]]:
        return alias_groups(self.owners)

    @property
    def primary(self) -> str:
        """推奨する名前: operators.json の名前 → 最も多く見た別名グループの、いちばん長い名前。"""
        if self.official:
            return max(self.official, key=len)
        best = max(self.groups, key=lambda g: (sum(self.counts[n] for n in g), max(len(n) for n in g)))
        return max(best, key=lambda n: (self.counts[n], len(n)))


@dataclass
class ContactBook:
    entries: dict[str, ContactEntry]
    departments: set[str]  # 「…課」「…係」の単位（ナレッジとoperators.jsonに現れたもの。suspect は除く）
    department_counts: Counter = field(default_factory=Counter)
    # ナレッジに1回だけ現れ、3回以上現れる部署名と編集距離2以内のもの（ナレッジ側の誤記の候補）
    # 例: 07編 L278「由利本荘市矢島産業課」 ↔ 05編ほか「矢島産業建設課」
    suspect_departments: dict[str, str] = field(default_factory=dict)

    def owners_of(self, number: str) -> ContactEntry | None:
        entry = self.entries.get(normalize_number(number))
        if entry is not None:
            return entry
        digits = phone_digits(number)
        return next((e for n, e in self.entries.items() if phone_digits(n) == digits), None)

    def conflicts(self) -> dict[str, list[list[str]]]:
        return {n: e.groups for n, e in self.entries.items() if len(e.groups) > 1}


def _scan_text(book: dict[str, ContactEntry], text: str, fname: str) -> None:
    import bisect

    line_starts = [0] + [i + 1 for i, c in enumerate(text) if c == "\n"]
    for pm in phone_mentions(text):
        lineno = bisect.bisect_right(line_starts, pm.start)
        line = norm_chars(text[line_starts[lineno - 1]:pm.start])
        if re.match(r"\s*-\s*\[[A-Z]\d", line):
            continue  # 出典台帳の行（「- ［N10-14］ にかほ市観光協会「…」…」）は掲載元の名前で、持ち主ではない
        # 直後の括弧書きは md では出典の注のことがある
        # （「090-3124-2288（にかほ市観光協会）」＝協会が公表している番号）ので使わない
        for nm in pm.names:
            if valid_owner(nm):
                book.setdefault(pm.number, ContactEntry()).add(nm, (fname, lineno))


def build_contact_book(settings: Settings | None = None) -> ContactBook:
    settings = settings or get_settings()
    book: dict[str, ContactEntry] = {}
    data_dir: Path = settings.knowledge_data_dir

    ops = json.loads((data_dir / "operators.json").read_text(encoding="utf-8"))
    for op in ops.get("operators", []):
        for c in op.get("contacts", []):
            phone = (c.get("phone") or {}).get("value")
            if not phone:
                continue
            for raw in PHONE_RE.findall(norm_chars(phone)):
                num = normalize_number(raw)
                e = book.setdefault(num, ContactEntry())
                src = ("data/operators.json", c.get("id", op.get("id", "")))
                label = c.get("label") or ""
                op_name = _LEGAL.sub("", norm_chars(op.get("name", ""))).strip()
                # 窓口の label が組織名を含まない部署名（「商工観光部 観光課」）なら事業者名を前に付ける
                if label and not same_org(op_name.split("/")[0], label) and not any(
                    label.startswith(m) for m in MUNICIPALITIES
                ) and op.get("kind") == "municipality":
                    e.add(op_name + label.replace(" ", ""), src, official=True)
                    e.add(label, src)
                elif label:
                    e.add(label, src, official=True)
                if op.get("kind") != "municipality" and len(op.get("contacts", [])) == 1:
                    e.add(op_name, src)

    acc_path = data_dir / "access_services.json"
    if acc_path.exists():
        lines = acc_path.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines, 1):
            if '"phone"' not in line:
                continue
            t = norm_chars(line)
            for m in phone_matches(t):
                nm = name_after(t, m.end())
                if nm and valid_owner(nm) and org_like(nm):
                    book.setdefault(normalize_number(m.group()), ContactEntry()).add(nm, ("data/access_services.json", i))

    pattern = re.compile(settings.corpus_file_pattern)
    departments: Counter = Counter()
    for p in sorted(settings.knowledge_dir.glob("*.md")):
        if not pattern.match(p.name):
            continue
        text = p.read_text(encoding="utf-8")
        _scan_text(book, text, p.name)
        departments.update(u for u, _, _ in dept_units(text))
    for e in book.values():
        for o in e.official:
            departments.update(u for u, _, _ in dept_units(o))
    common = {u for u, c in departments.items() if c >= 3}
    suspect: dict[str, str] = {}
    for u, c in departments.items():
        if c == 1:
            # 字が抜けた形だけを誤記とみなす（矢島産業建設課 → 矢島産業課）。別の部署（地域生活課／地域企画課）は残す
            near = [
                k for k in common
                if len(k) > len(u) and len(k) - len(u) <= 2 and _is_subsequence(u, k) and not k.endswith(u)
            ]
            if near:
                suspect[u] = max(near, key=lambda k: departments[k])
    return ContactBook(
        entries=book,
        departments={u for u in departments if u not in suspect},
        department_counts=departments,
        suspect_departments=suspect,
    )


@lru_cache(maxsize=1)
def get_contact_book() -> ContactBook:
    return build_contact_book()


def write_report(book: ContactBook, path: Path) -> None:
    """持ち主が別名グループで2つ以上に割れる番号の一覧（データの誤りの候補）。"""
    conf = book.conflicts()
    lines = [
        "# 電話番号→持ち主の台帳：持ち主が割れる番号",
        "",
        "生成: `backend/app/catalog/contact_book.py`（`python -m app.catalog.contact_book --report`）。",
        f"台帳の番号 {len(book.entries)} 件のうち、別名としてまとめられない持ち主が2つ以上ある番号 {len(conf)} 件。",
        "同じ建物・委託先・取り次ぎで正しく複数の名前が付くもの（例：象潟合同交通内の協議会事務局）も含む。"
        "抽出の切れ端による見かけの割れもあるため、各行の出典を読んで判断すること。",
        "",
        "| 番号 | 持ち主のグループ（／で別グループ） | 推奨名 | 出典 |",
        "| --- | --- | --- | --- |",
    ]
    for num in sorted(conf):
        e = book.entries[num]
        groups = " ／ ".join("・".join(f"{n}×{e.counts[n]}" for n in g) for g in conf[num])
        srcs = "、".join(f"{f}:{ln}" for f, ln in e.sources[:8]) + ("…" if len(e.sources) > 8 else "")
        lines.append(f"| {num} | {groups} | {e.primary} | {srcs} |")
    # 番号が1桁だけ違い、持ち主が同じ組織の番号の組（どちらかの誤記の候補）
    nums = sorted(book.entries)
    pairs = []
    for i, a in enumerate(nums):
        for b in nums[i + 1:]:
            if len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1:
                ea, eb = book.entries[a], book.entries[b]
                if any(same_org(x, y) or same_org(y, x) for x in ea.owners for y in eb.owners):
                    pairs.append((a, b))
    lines += [
        "",
        "## 1桁だけ違う番号で、持ち主が同じ組織のもの",
        "",
        "| 番号A | 持ち主A・出典 | 番号B | 持ち主B・出典 |",
        "| --- | --- | --- | --- |",
    ]
    for a, b in pairs:
        ea, eb = book.entries[a], book.entries[b]
        fa = "、".join(f"{f}:{ln}" for f, ln in ea.sources[:4])
        fb = "、".join(f"{f}:{ln}" for f, ln in eb.sources[:4])
        lines.append(f"| {a} | {ea.primary}（{fa}） | {b} | {eb.primary}（{fb}） |")
    lines += [
        "",
        "## 部署名の誤記の候補（1回だけ現れ、3回以上現れる部署名から1〜2字が抜けた形）",
        "",
        "照合では、これらは既知の部署名として扱わない（回答に出たら近い方を勧める）。",
        "",
        "| 1回だけの表記 | 近い既知の表記（出現数） |",
        "| --- | --- |",
    ]
    for u, near in sorted(book.suspect_departments.items()):
        lines.append(f"| {u} | {near}（{book.department_counts[near]}） |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":  # pragma: no cover
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--report", type=Path)
    ap.add_argument("--dump", action="store_true")
    a = ap.parse_args()
    b = build_contact_book()
    print(f"numbers={len(b.entries)} departments={len(b.departments)} conflicts={len(b.conflicts())}")
    if a.dump:
        for n, e in sorted(b.entries.items()):
            print(n, e.owners, e.sources[:3])
    if a.report:
        write_report(b, a.report)
