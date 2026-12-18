"""文字列まわりの小さな共通関数（NFKC 正規化・語単位の切り詰め・返答の同一判定キー）。

app 内の他のモジュールを import しない（標準ライブラリだけの）下位モジュール。plan_day と planning/* の間の循環を避けるため、ここに置く。
"""
import re
import unicodedata


def nfkc(s: str | None) -> str:
    """NFKC に正規化する。None・空は空文字にする。"""
    return unicodedata.normalize("NFKC", s or "")


def repeats_tail(key: str, old: str, min_len: int = 12) -> bool:
    """key（空白を除いた1文）が、前に出た文 old の読点以降の言い回しをそのまま繰り返しただけか。

    「…については、手元の資料では確認できませんでした。」のあとの「手元の資料では確認できませんでした。」のように、
    前の文の末尾の節（直前が読点）に限る。文の途中の一部（「7月と8月は営業しています。」に対する「8月は営業しています。」）は
    別の事実を言っているので繰り返しとみなさない。
    """
    return len(key) >= min_len and old.endswith(key) and len(old) > len(key) and old[-len(key) - 1] in "、，,"


def clip_words(text: str, limit: int) -> str:
    """limit 字で切る。空白で分かち書きする言語（英語）は語の途中で切らない（"with th" にしない）。"""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if " " in text.strip():
        head = cut.rsplit(" ", 1)[0]
        cut = head if head.strip() else cut
    return cut.rstrip(" ,;:")


def reply_key(text):
    """返答の「同じ文か」を見るためのキー。記号・空白・大文字小文字・全半角の差を落とす。"""
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', text).casefold())


_LEADING_WORDS = re.compile(r"(?:If|Please|Choose|Pick|Tell|Let)\b")


def follow_on(lang: str, question: str) -> str:
    """答えのあとに、待っている問いを続ける前置き（「Next, 」「続けて、」）を付ける。英語で問いが文頭の語（If…・Please…）で始まるときは、前置きの続きの小文字にする。"""
    if lang != "en":
        return "続けて、" + question
    first = question[:1]
    return "Next, " + (first.lower() + question[1:] if first.isupper() and _LEADING_WORDS.match(question) else question)
