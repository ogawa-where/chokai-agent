"""ナレッジの語の処理（問いの語の抽出・検索結果の語の被覆・grep の並べ替え・資料の節の読み込み）。

検索ツール（usecases/tools.py）と、答えの裏取り（chat_turn/recheck_lookup.py）・珍しい語の補い（rare_terms.py）が使う。
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass

from app.catalog.knowledge_store import corpus_files, parse_sections
from app.core.settings import Settings
from app.schemas.knowledge import SearchHit
from app.usecases.text import nfkc

logger = logging.getLogger(__name__)


def chunk_id(hit: SearchHit) -> str:
    """チャンクの同一性キー（既出判定用）。catalog 層は id を持たないのでここで導出する。"""
    raw = f"{hit.doc}|{'>'.join(hit.heading_path)}|{hit.chunk_text}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


# 漢字の連続（「ヶ」「ノ」をはさむ地名を含む）とカタカナの連続
_TERM = re.compile(r"[一-龯々〆]+(?:[ヶヵケノ][一-龯々〆]+)*|[ァ-ヺー]{2,}")
# 問いの言い回しで、本文に無くてもよい語（これを「取りこぼし」とみなさない）
TERM_STOP = {
    "施設",
    "場所",
    "有無",
    "方法",
    "情報",
    "設置",
    "周辺",
    "近く",
    "利用",
    "可能",
    "状況",
    "内容",
    "一覧",
    "理由",
    "必要",
    "確認",
    "詳細",
    "案内",
    "様子",
    "特徴",
    "時期",
    "季節",
    "子供",
    "子連",
    "家族",
    "最新",
}


def focus_terms(query: str) -> list[str]:
    """クエリの名詞らしい語（2字以上の漢字・カタカナの連続。言い回しの語は除く）。"""
    out: list[str] = []
    for t in _TERM.findall(nfkc(query)):
        if len(t) >= 2 and t not in TERM_STOP and t not in out:
            out.append(t)
    return out


def _has_line_with_all(text: str, terms: list[str]) -> bool:
    return any(all(t in line for t in terms) for line in nfkc(text).splitlines())


def known_names() -> frozenset[str]:
    """場所・施設の名前（answer_check の名前の組。aliases.json と site_geo.json の場所名）。"""
    global _NAMES
    if _NAMES is None:
        try:
            from app.catalog.activity_store import get_planning_data
            from app.usecases.answer_check import fact_name_groups

            _NAMES = frozenset(n for g in fact_name_groups(get_planning_data()) for n in g)
        except Exception:  # 名前が読めなければ繰り上げをしない
            logger.exception("場所・施設の名前を読めなかった（検索の繰り上げをしない）")
            _NAMES = frozenset()
    return _NAMES


_NAMES: frozenset[str] | None = None


def _subject(terms: list[str]) -> str | None:
    """クエリの主題＝場所・施設の名前の語（「獅子ヶ鼻湿原」「祓川山荘」）。無ければ None。"""
    names = known_names()
    for t in terms:
        if t in names or any(len(n) >= 3 and n in t for n in names):
            return t
    return None


def _uncovered_pairs(hits: list[SearchHit], queries: list[str]) -> list[list[str]]:
    """クエリの主題（場所・施設の名前）とほかの語の組のうち、上位のどの行にもそろって現れない組。

    主題が場所・施設の名前でないクエリ（「鳥海山の噴火の回数」）は対象にしない。
    """
    out: list[list[str]] = []
    for q in queries:
        terms = focus_terms(q)
        subject = _subject(terms)
        if subject is None:
            continue
        for t in terms:
            if t == subject:
                continue
            pair = [subject, t]
            if pair not in out and not any(_has_line_with_all(h.chunk_text, pair) for h in hits):
                out.append(pair)
    return out


def needs_coverage(hits: list[SearchHit], queries: list[str]) -> bool:
    """主題とほかの語が、どのヒットの行にもそろって現れない組があるか。"""
    return bool(_uncovered_pairs(hits, queries))


def promote_covering_hit(hits: list[SearchHit], k: int, queries: list[str]) -> list[SearchHit]:
    """上位 k 件の**どの行にも**「主題＋ほかの語」がそろって現れないとき、k+1 位以下でそろう行を
    持つヒットを1件だけ k 位に入れる（k 件のまま。文脈の量は変えない）。

    例: 「獅子ヶ鼻湿原のトイレ」の唯一の記述は言い回しによって5〜8位になり、
    5位に入らない回は 08編の表（トイレ・駐車場の列にトイレの記載が無い）だけを見て
    「確認できませんでした」と答えていた。語が2つ以上のクエリだけを対象にする。
    """
    if len(hits) <= k:
        return hits
    top, rest = hits[:k], hits[k:]
    for pair in _uncovered_pairs(top, queries):
        for h in rest:
            if _has_line_with_all(h.chunk_text, pair):
                logger.info("search_knowledge: 語のそろう行を持つヒットを繰り上げた terms=%s doc=%s", pair, h.doc)
                return [*top[:-1], h]
    return top


# 出典・未確認の一覧の節（grep の行としては根拠になりにくい。並べ替えで後ろへ）
LISTING_HEADINGS = ("出典", "参考文献", "参考資料", "未確認・要検証事項", "変更履歴")


def bigrams(text: str) -> set[str]:
    out: set[str] = set()
    for run in _TERM.findall(nfkc(text)):
        out |= {run[i : i + 2] for i in range(len(run) - 1)}
    return out


def rank_grep_matches(matches: list, pattern: str, question: str) -> list:
    """grep の一致行を、利用者の問いの語（pattern 以外の漢字・カタカナの2字組）を多く含む順に並べる。

    同点は元の順（編・行の順）。出典・未確認の一覧の節の行は後ろへ。問いに pattern 以外の語が
    無ければ元の順のまま（出典の節だけ後ろへ）。
    """
    terms = bigrams(question) - bigrams(pattern)

    def key(im):
        i, m = im
        listing = bool(m.heading_path) and m.heading_path[0].strip() in LISTING_HEADINGS
        line = nfkc(m.line)
        return (listing, -sum(1 for t in terms if t in line), i)

    return [m for _, m in sorted(enumerate(matches), key=key)]


# 設備・きまりの話題の言い換え（どれかが問い・「無い」と述べた文にあれば、組の語すべてで探す）。
# 「円」は1字で広すぎるので、話題を見つけるのには使わず、場所の決まった問いの行の照合だけに使う
TOPIC_SYNONYMS: tuple[tuple[str, ...], ...] = (
    ("喫煙", "禁煙", "タバコ", "たばこ", "煙草"),
    ("料金", "ガイド料", "円"),
    ("トイレ", "便所"),
    ("駐車場", "駐車"),
    ("犬", "ペット"),
    ("飲み水", "飲料水", "水道"),
)
WIDE_TERMS = {"円"}


@dataclass(frozen=True)
class CorpusSection:
    doc: str
    heading_path: tuple[str, ...]
    title: str  # 編の題（# の行）
    lines: tuple[str, ...]
    text: str  # NFKC にした節の本文


def _corpus_sections_cached(key: tuple[tuple[str, float], ...]) -> tuple[CorpusSection, ...]:
    from pathlib import Path

    out: list[CorpusSection] = []
    for path, _mtime in key:
        p = Path(path)
        try:
            first = next((l for l in p.read_text(encoding="utf-8").splitlines() if l.startswith("# ")), "")
            sections = parse_sections(p)
        # 読めない資料は飛ばして、読めるものだけで検索する
        except OSError:
            continue
        for sec in sections:
            hp = tuple(x for x in (sec.h2, sec.h3) if x)
            out.append(CorpusSection(sec.doc, hp, first[2:].strip(), tuple(sec.lines), nfkc("\n".join(sec.lines))))
    return tuple(out)


_corpus_cache: dict[tuple, tuple[CorpusSection, ...]] = {}


def corpus_sections(settings: Settings) -> tuple[CorpusSection, ...]:
    """ナレッジの節（###・## 単位。検索と同じ編の範囲）。ファイルの更新時刻が変われば読み直す。"""

    key = tuple((str(p), p.stat().st_mtime) for p in corpus_files(settings))
    if key not in _corpus_cache:
        _corpus_cache.clear()
        _corpus_cache[key] = _corpus_sections_cached(key)
    return _corpus_cache[key]


def around(text: str, terms: list[str], width: int = 280) -> str:
    """長い行は、最初に出る話題の語のまわり width 字だけにする。"""
    if len(text) <= width:
        return text
    pos = min((text.find(t) for t in terms if t in text), default=0)
    start = max(0, min(pos - width // 3, len(text) - width))
    return ("…" if start else "") + text[start : start + width] + ("…" if start + width < len(text) else "")
