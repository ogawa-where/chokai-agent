"""珍しい語の取りこぼしの補い（検索結果に、問いの珍しい語を含む節を足す。usecases/tools.py が使う）。"""

from __future__ import annotations

import logging
import re

from app.catalog.knowledge_store import block_ranges
from app.core.settings import Settings
from app.schemas.knowledge import SearchHit
from app.usecases.answers.knowledge_terms import (
    LISTING_HEADINGS,
    TERM_STOP,
    TOPIC_SYNONYMS,
    WIDE_TERMS,
    around,
    chunk_id,
    corpus_sections,
    known_names,
)
from app.usecases.text import nfkc

logger = logging.getLogger(__name__)


# 珍しい語の取りこぼしの補い。
# 表の1行（「喫煙｜森の中は禁煙」）のような短い記述は意味ベクトルが弱く、問いに語があっても
# 上位に出ない。問い・クエリの内容語のうち、ナレッジの少数の編（search_rare_term_max_docs 以下）
# にしか出ない語は、その語を含む節を1件、結果に入れる。

_KANJI_OR_KATA = re.compile(r"[一-龯々〆ァ-ヺ]")
_KANJI_RUN = re.compile(r"[一-龯々〆]")
_KATA_RUN = re.compile(r"[ァ-ヺー]")
_HIRA_CHAR = re.compile(r"[ぁ-ゖ]")
_RARE_EDGE = set("のはがをにへとでもやかよねさ")
_RARE_FOLLOW = set("のはがをにへとでもや")
_VERB_END = re.compile(r"[一-龯々〆][ぁ-ゖ]*[るうくすつむぶぬいた]$")  # 動詞・形容詞（「訪れる」「近い」）
_RARE_INNER = re.compile(r"[のはがをにでへ]")  # 語の中の助詞（「森の中」は句で、語ではない）
# 数＋助数詞（「一人」「2名」）は料金・定員の表に散らばる言い回しで、問いの主題ではない
_COUNTER = re.compile(r"^[一二三四五六七八九十〇0-9]+[人名回日時分歳泊台枚本]?$|^[一二三四五六七八九十]+[人名]$")
_RARE_STOP = TERM_STOP | {
    "ナレッジ",
    "検索",
    "質問",
    "注意",
    "教え",
    "大丈夫",
    "禁止",
    "可能",
    "以外",
    "気温",
    "今年",
    "来年",
    "去年",
    "昨年",
    "今回",
    "今日",
    "明日",
    "今度",
    "利用時間",
    "注意事項",
}
# 問いの言い回しの語（「注意点」「安全上」「〜的」）。ナレッジに少ないが主題ではない
_RARE_PHRASING = re.compile(r"(?:点|上|的|性|面|方|際|頃|ごろ|以上|以下|以内|程度|全般|関係|関連)$")
RARE_MAX_TERMS = 2
RARE_WINDOW = 600


def _same_script(a: str, b: str) -> bool:
    return bool((_KANJI_RUN.match(a) and _KANJI_RUN.match(b)) or (_KATA_RUN.match(a) and _KATA_RUN.match(b)))


def _word_cut(t: str, i: int, j: int) -> bool:
    """t[i:j] が語の切れ目で切れているか（漢字・カタカナの続きの途中で切らない。助詞で始まり・終わらない）。"""
    term = t[i:j]
    if term[0] in _RARE_EDGE or term[-1] in _RARE_EDGE:
        return False
    if i > 0 and _same_script(t[i - 1], t[i]):
        return False
    if j < len(t) and _same_script(t[j - 1], t[j]):
        return False
    if _HIRA_CHAR.match(term[-1]) and j < len(t) and _HIRA_CHAR.match(t[j]) and t[j] not in _RARE_FOLLOW:
        return False  # 活用の途中（「吸って」の「吸っ」）
    if (
        _HIRA_CHAR.match(term[0])
        and i > 0
        and (_KANJI_RUN.match(t[i - 1]) or (_HIRA_CHAR.match(t[i - 1]) and t[i - 1] not in _RARE_FOLLOW))
    ):
        return False  # 送り仮名・活用の途中から始まる（「訪れる場合」の「れる場合」）
    if _KANJI_RUN.match(term[-1]) and j < len(t) and _HIRA_CHAR.match(t[j]) and t[j] not in _RARE_FOLLOW:
        return False  # 送り仮名の前で切れている（「訪れる」の「訪」）
    return True


_doc_text_cache: dict[int, dict[str, str]] = {}


def _doc_texts(settings: Settings) -> dict[str, str]:
    """編ごとの本文（NFKC。検索と同じ編の範囲）。corpus_sections のキャッシュに合わせて作り直す。"""
    secs = corpus_sections(settings)
    hit = _doc_text_cache.get(id(secs))
    if hit is None:
        docs: dict[str, list[str]] = {}
        for sec in secs:
            docs.setdefault(sec.doc, []).append(sec.text)
        hit = {d: "\n".join(ts) for d, ts in docs.items()}
        _doc_text_cache.clear()
        _doc_text_cache[id(secs)] = hit
    return hit


def doc_frequency(term: str, settings: Settings) -> int:
    """term を含む編の数。"""
    t = nfkc(term)
    return sum(1 for text in _doc_texts(settings).values() if t in text)


def rare_terms(
    texts: list[str], settings: Settings, max_docs: int | None = None, limit: int = RARE_MAX_TERMS
) -> list[str]:
    """問い・クエリの内容語のうち、ナレッジの 1〜max_docs 編にしか出ない語（長い語を先に。重ならない）。

    語の候補は2〜10字の部分文字列（漢字かカタカナを含み、語の切れ目で切れているもの）。
    ナレッジに無い語（「タバコ」）は、言い換えの組（TOPIC_SYNONYMS）の別の語で見る（「喫煙」）。
    """
    max_docs = settings.search_rare_term_max_docs if max_docs is None else max_docs
    if max_docs <= 0:
        return []
    out: list[str] = []
    for raw in texts:
        t = nfkc(raw)
        taken = [False] * len(t)
        for length in range(min(10, len(t)), 1, -1):
            for i in range(len(t) - length + 1):
                if any(taken[i : i + length]):
                    continue
                term = t[i : i + length]
                if (
                    not _KANJI_OR_KATA.search(term)
                    or not re.fullmatch(r"[一-龯々〆ァ-ヺーぁ-ゖ]+", term)
                    or _RARE_INNER.search(term[1:-1])
                    or _VERB_END.search(term)
                    or term in _RARE_STOP
                    or _COUNTER.match(term)
                    or _RARE_PHRASING.search(term)
                    or not _word_cut(t, i, i + length)
                ):
                    continue
                df = doc_frequency(term, settings)
                cands = (
                    [term]
                    if df
                    else [w for g in TOPIC_SYNONYMS if term in g for w in g if w != term and w not in WIDE_TERMS]
                )
                found = False
                for c in cands:
                    n = df if c == term else doc_frequency(c, settings)
                    if 1 <= n <= max_docs:
                        if c not in out:
                            out.append(c)
                        found = True
                        break
                if df or found:
                    # 語として本文にある（珍しくなくても）→ その中の短い語は見ない
                    for k in range(i, i + length):
                        taken[k] = True
                if len(out) >= limit:
                    return out
    return out


def _place_terms_of(texts: list[str]) -> list[str]:
    names = known_names()
    joined = nfkc("\n".join(texts))
    return sorted({n for n in names if len(n) >= 3 and n in joined}, key=len, reverse=True)


def rare_term_hit(term: str, settings: Settings, place_terms: list[str]) -> SearchHit | None:
    """term を含む節の、その語のまわり（表なら見出し行＋その行）を1件。問いの場所に触れた節を優先する。"""

    best: tuple[tuple[int, int, int], SearchHit] | None = None
    for n, sec in enumerate(corpus_sections(settings)):
        if term not in sec.text:
            continue
        listing = bool(sec.heading_path) and (
            sec.heading_path[0].strip() in LISTING_HEADINGS or any("未確認" in h for h in sec.heading_path)
        )
        head = sec.doc + nfkc(sec.title) + nfkc("".join(sec.heading_path))
        # 場所の順位: 0＝編の題・見出しがその場所（15編）、1＝節の本文が場所に触れる、2＝触れない
        place = (
            0
            if not place_terms or any(p in head for p in place_terms)
            else (1 if any(p in sec.text for p in place_terms) else 2)
        )
        lines = list(sec.lines)
        norm = [nfkc(l) for l in lines]
        idx = next((k for k, l in enumerate(norm) if term in l and not l.startswith("#")), None)
        if idx is None:
            continue
        start, end = next(((s, e) for s, e in block_ranges(lines) if s <= idx < e), (idx, idx + 1))
        if lines[start].lstrip().startswith("|"):
            head = lines[start : min(start + 2, idx)]
            body = [*head, lines[idx]]
        elif re.match(r"\s*(?:[-*・]|\d+[.)])\s", lines[idx]):
            body = [lines[idx]]  # 箇条書きはその項目だけ
        else:
            body = lines[start:end]
        text = "\n".join(body).strip()
        if len(text) > RARE_WINDOW:
            text = around(text, [term], RARE_WINDOW)
        key = (place, 1 if listing else 0, n)
        hit = SearchHit(
            doc=sec.doc,
            heading_path=list(sec.heading_path),
            chunk_text=text,
            section_context="",
            truncated=False,
            score=0.0,
        )
        if best is None or key < best[0]:
            best = (key, hit)
    return best[1] if best else None


def add_rare_term_hits(
    hits: list[SearchHit],
    k: int,
    queries: list[str],
    question: str,
    settings: Settings,
    seen_ids: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[SearchHit], list[str]]:
    """上位 k 件のどれにも珍しい語が無いとき、その語を含む節を末尾に入れる（k 件を超えない）。

    戻り値は（ヒット, 足した語）。足したヒットの score は差し替えた末尾のヒットの値（無ければ 0）。
    """
    texts = [q for q in [question, *queries] if q]
    try:
        terms = rare_terms(texts, settings)
    except Exception:  # ナレッジが読めなければ補わない
        logger.exception("search_knowledge: 珍しい語を調べられなかった")
        return hits, []
    if not terms:
        return hits, []
    places = _place_terms_of(texts)
    out = list(hits)
    added: list[str] = []
    for term in terms:
        if any(term in nfkc(h.chunk_text) or term in nfkc(h.section_context or "") for h in out):
            continue
        extra = rare_term_hit(term, settings, places)
        if extra is None or chunk_id(extra) in seen_ids:  # このターンですでに返した節は足さない
            continue
        if len(out) >= k:
            # 末尾から差し替える（前に足した珍しい語のヒットは末尾に並んでいるので残す）
            pos = len(out) - 1 - len(added)
            if pos < 1:  # 1位は差し替えない
                break
            extra = extra.model_copy(update={"score": out[pos].score})
            out.pop(pos)
            out.append(extra)
        else:
            extra = extra.model_copy(update={"score": out[-1].score if out else 0.0})
            out.append(extra)
        added.append(term)
        logger.info(
            "search_knowledge: 珍しい語の節を足した term=%s doc=%s %s", term, extra.doc, " > ".join(extra.heading_path)
        )
    return out, added
