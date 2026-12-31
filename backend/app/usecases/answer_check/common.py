"""答えの照合で共有する正規表現と、文の分割・整えの補助。"""

from __future__ import annotations

import re

from app.usecases.lang import EN, text_language
from app.usecases.text import nfkc, repeats_tail

URL_PATTERN = re.compile(r"https?://[^\s)）」』>\]、。]+")


ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


# 共通: 電話番号・人数・施設名の照合（プランのターンと通常のターンの両方）


PHONE_NUMBER = re.compile(r"(?<!\d)\d{2,4}-\d{2,4}-\d{3,4}(?!\d)")


def phone_norm(s: str) -> str:
    """数字の間のハイフンの揺れ（ー・－・‐）をそろえる。"""
    s = nfkc(s)
    return re.sub(r"(?<=\d)[‐‑‒–—―−ー－](?=\d)", "-", s)


CITATION_HINT = re.compile(r"出典|\.md|\d{1,2}編")


_SENTENCE_SPLIT = re.compile(r"(?<=[。！？\n])")


# 英語の文の区切り（日本語でない答え。lang.py）。略語の「Mt.」「No.」「e.g.」「i.e.」では切らない
_EN_SENTENCE_SPLIT = re.compile(
    r"(?<=[。！？\n])|(?<=[.!?])(?<!\bMt\.)(?<!\bNo\.)(?<!e\.g\.)(?<!i\.e\.)(?<!\d\.)(?=\s)"
)


def split_sentences(text: str) -> list[str]:
    """文に分ける（区切り文字は前の文に残す。連結すると元に戻る）。eval と同じ区切り。

    日本語でない本文（英語の答え）は「. 」「? 」でも切る（落とす単位を1文にする）。
    """

    splitter = _EN_SENTENCE_SPLIT if text_language(text) == EN else _SENTENCE_SPLIT
    return [s for s in splitter.split(text) if s]


def tidy(text: str) -> str:
    """文を落としたあとの空行・空白だけの行を詰める。"""
    text = re.sub(r"\n[ \t　]+(?=\n)", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


NUM_TOKEN = re.compile(r"\d+(?:[.:：]\d+)*")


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
