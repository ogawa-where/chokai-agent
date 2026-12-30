"""出典（編・見出し）が、このターンのツール結果に接地しているかの照合と修正。"""

from __future__ import annotations

import json
import re
from functools import lru_cache

from app.usecases.answer_check.common import tidy
from app.usecases.lang import EN, text_language
from app.usecases.prompts.system import KNOWLEDGE_INDEX
from app.usecases.text import nfkc

# 出典の接地（本文が挙げた編・見出しが、このターンのツール結果に実際にあるか）。
# 10編の表の行に「料金・定員の正本は `05_歴史文化観光.md`」とあり、モデルが「ナレッジ（正本は
# 05_歴史文化観光.md …）では」と書き写した例がある。05編はこのターンの検索で一度も返っていない
# （＝出典として接地していない）。システムプロンプトの絶対規則1（書けるのはツール結果の doc と
# heading_path のコピーだけ）をプロンプトでは守り切れないので、流したあとにコードで直す。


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
    return all(any(seg == p or p.startswith(seg) or (len(p) >= 2 and seg.startswith(p)) for p in parts) for seg in segs)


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
        if span is not None and not _heading_grounded(text[span[0] : span[1]], retrieved[doc]):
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
        inner = text[p0 + 1 : p1 - 1]
        listing = re.match(rf"\s*(?:(?:\*\*)?{_SOURCE_WORD}(?:\*\*)?\s*[:：]?\s*)?`?\d{{2}}_", inner) is not None
        inner_others = [d for d, x, _ in doc_mentions(text[p0:p1]) if x + p0 != s and d in retrieved]
        if listing and inner_others:  # 出典の括弧に接地した編がほかにある → この項目だけ外す
            pre = re.search(r"[／;；、,，]\s*$", text[p0 + 1 : s])
            post = re.match(r"\s*[／;；、,，]\s*", text[item_end : p1 - 1])
            if post:
                return text[:s] + text[item_end + post.end() :]
            if pre:
                return text[: p0 + 1 + pre.start()] + text[item_end:]
            return text[:s] + text[item_end:]
        return text[:p0] + text[p1:]
    line_start = text.rfind("\n", 0, s) + 1
    line_end = text.find("\n", item_end)
    line_end = len(text) if line_end < 0 else line_end
    rest = text[line_start:s] + text[item_end:line_end]
    if _SOURCE_LINE.match(re.sub(r"[／;；、,，\s]+$", "", rest)) or re.fullmatch(
        r"\s*(?:[-・*]\s*)?[／;；、,，]?\s*", rest
    ):
        # 「出典: 05_….md > …」だけの行 → 行ごと
        return text[:line_start] + text[min(len(text), line_end + 1) :]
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
