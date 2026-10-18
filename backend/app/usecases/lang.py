"""答えの言語（利用者の決定: 質問と同じ言語で答える。eval/stage2/fail64_analysis.md S062・S063）。

最新の発話が主に日本語でなければ（英語など）、LLM はその言語で答え、コードが本文に足す文
（聞き返し・定型文・安全の注意の見出し・確認先の書き方）は英語版を使う。
（撤回 2026-10-18）以前は「プランのターンは v1 では日本語のまま」としていた。今はプランのカード・コードが書く
プランの説明文・注記は利用者の言語（`users.lang`。`i18n.py`）に従う。この判定が決めるのは、LLM の答えの言語と、
通常のターンでコードが答えに足す文の言語（設計書 2026-10-17 §7.1。21編 §21.6）。

判定は文字の種類の数だけ（LLM・辞書を使わない）:
  - かな・漢字が無く、ほかの文字（ラテン文字・ハングルなど）がある → 日本語でない
  - かな・漢字があっても、ほかの文字がその2倍以上ある（"Is there parking at 獅子ヶ鼻湿原?"）→ 日本語でない
  - それ以外（「WiFiはありますか」「鳥海山 駐車場」）→ 日本語
"""
from __future__ import annotations

import re
import unicodedata

JA = "ja"
EN = "en"  # 日本語以外（英語ほか）。コードが書く文は英語にする

_JA_CHAR = re.compile(r"[ぁ-ゖァ-ヺー一-龯々〆ヶヵ]")


def answer_language(text: str) -> str:
    """最新の発話の言語（JA か EN）。"""
    t = unicodedata.normalize("NFKC", text or "")
    ja = len(_JA_CHAR.findall(t))
    other = sum(1 for c in t if c.isalpha() and not _JA_CHAR.match(c))
    if other == 0:
        return JA
    if ja == 0 or other >= 2 * ja:
        return EN
    return JA


# 答えの本文の出典（「15_獅子ヶ鼻湿原フィールドガイド.md > 3. 現地の設備」）と「…」の引用は数えない
_CITATION = re.compile(r"`?\d{2}_[^\s`>()（）]*?\.md`?(?:\s*>\s*[^()（）\n;；/／,]+)*")
_QUOTE = re.compile(r"「[^」]*」|『[^』]*』")


def text_language(text: str) -> str:
    """答えの本文の言語（出典の編名・見出しと「…」の引用を除いて数える）。"""
    return answer_language(_QUOTE.sub(" ", _CITATION.sub(" ", text or "")))


def is_japanese(text: str) -> bool:
    return answer_language(text) == JA


# ---------------------------------------------------------------------------
# 日本語でない発話のターンにシステムプロンプトへ足す指示（固定のプロンプトには入れない）
# ---------------------------------------------------------------------------
_NAME_HEADING = "外国語での表記"
_names_cache: dict[tuple, tuple[str, list[tuple[str, str]]]] = {}


def english_names(settings=None) -> tuple[str, list[tuple[str, str]]]:
    """ナレッジの「外国語での表記」の表（15編 12章）。戻り値は（出典の「編 > 見出し」, [(日本語, 英語)]）。"""
    from app.core.settings import get_settings
    from app.crud.knowledge_store import corpus_files, parse_sections

    s = settings or get_settings()
    files = corpus_files(s)
    key = tuple((str(p), p.stat().st_mtime) for p in files)
    if key in _names_cache:
        return _names_cache[key]
    source, pairs = "", []
    for p in files:
        for sec in parse_sections(p):
            if not any(_NAME_HEADING in h for h in sec.heading_path):
                continue
            source = " > ".join([sec.doc, *sec.heading_path])
            for line in sec.lines:
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) < 2 or not cells[0] or set(cells[0]) <= {"-", " "} or cells[0] == "日本語":
                    continue
                en = re.sub(r"\*\*", "", cells[1])
                en = re.sub(r"[（(][^）)]*[）)]", "", en).strip()
                if en and re.search(r"[A-Za-z]", en):
                    pairs.append((cells[0], en))
            break
        if pairs:
            break
    _names_cache.clear()
    _names_cache[key] = (source, pairs)
    return source, pairs


def language_block(settings=None) -> str:
    """日本語でない発話のターンの指示（答えの言語・検索の言語・地名の英語表記）。"""
    try:
        source, pairs = english_names(settings)
    except Exception:  # noqa: BLE001 - 表が読めなくても言語の指示は出す
        source, pairs = "", []
    names = "; ".join(f"{ja} = {en}" for ja, en in pairs)
    out = (
        "## Answer language\n"
        "The user wrote in a language other than Japanese. Write the whole answer in the user's language "
        "(English if unsure), following the same rules. Write search queries in Japanese (the knowledge is "
        "in Japanese). Keep citations as「編名 > 見出し」copied from the tool results. "
        "If something is not in the knowledge, say so in the user's language."
    )
    if names:
        out += f"\nEnglish place names ({source}): {names}. For other places, use the romanized name " \
               "with the Japanese name in parentheses once."
    return out
